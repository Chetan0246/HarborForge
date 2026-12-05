"""Static, nop, oracle, mutant, and repair-gated task validation."""

from __future__ import annotations

import ast
import json
import shutil
import subprocess
import uuid
from concurrent.futures import ThreadPoolExecutor
from dataclasses import asdict, dataclass, field
from pathlib import Path
from typing import Callable

from . import cartographer, packager
from .generator import Worktree, _apply_patch
from .ledger import Ledger
from .mutator import Mutant, build_mutants

HARBOR = "harbor"


@dataclass
class AttemptReport:
    kind: str
    ok: bool
    reward: float | None
    exit_code: int | None
    job_dir: str | None
    log_path: str
    argv: list[str] = field(default_factory=list)
    p2p_ok: bool = False
    f2p_collection_ok: bool = False
    error: str | None = None


@dataclass
class ValidationReport:
    task_dir: Path
    slot: str
    ok: bool
    repairs: int
    attempts: list[AttemptReport] = field(default_factory=list)
    mutants: list[dict[str, object]] = field(default_factory=list)
    failure_summary: str = ""

    def as_dict(self) -> dict[str, object]:
        return {
            "task_dir": str(self.task_dir),
            "slot": self.slot,
            "ok": self.ok,
            "repairs": self.repairs,
            "attempts": [asdict(attempt) for attempt in self.attempts],
            "mutants": self.mutants,
            "failure_summary": self.failure_summary,
        }


def _harbor_version() -> str:
    result = subprocess.run([HARBOR, "--version"], text=True, capture_output=True, check=False)
    return (result.stdout or result.stderr).strip() or "unknown"


def static_validate(task_dir: Path, *, repo: Path = cartographer.CACHE_REPO) -> list[str]:
    errors: list[str] = []
    try:
        packager.validate_task_dir(task_dir)
    except Exception as exc:  # noqa: BLE001 - collected into repair feedback
        errors.append(f"package: {exc}")
    instruction = (task_dir / "instruction.md").read_text().lower()
    for forbidden in ("patch.diff", "hidden test", "solve.sh", "reference implementation"):
        if forbidden in instruction:
            errors.append(f"instruction contains forbidden phrase: {forbidden}")
    feature_files = list((task_dir / "tests").glob("test_feature_*.py"))
    if len(feature_files) == 1:
        tree = ast.parse(feature_files[0].read_text())
        count = sum(
            isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef)) and node.name.startswith("test_")
            for node in tree.body
        )
        if not 8 <= count <= 15:
            errors.append(f"feature test module has {count} tests, expected 8-15")
    else:
        errors.append("expected exactly one feature test module")

    lint = subprocess.run(
        [
            HARBOR,
            "lint",
            "--json",
            "--select",
            "invalid-task-config",
            "--select",
            "unknown-config-field",
            "--select",
            "invalid-task-files",
            str(task_dir),
        ],
        text=True,
        capture_output=True,
        check=False,
    )
    lint_log = Path(".logs") / f"lint-{task_dir.name}.json"
    lint_log.parent.mkdir(parents=True, exist_ok=True)
    lint_log.write_text(lint.stdout + lint.stderr)
    if lint.returncode != 0:
        errors.append(f"harbor lint failed ({lint.returncode}); see {lint_log}")

    try:
        patch = (task_dir / "solution" / "patch.diff").read_text()
        with Worktree(repo, cartographer.BASE_COMMIT) as worktree:
            _apply_patch(worktree, patch)
    except Exception as exc:  # noqa: BLE001
        errors.append(f"solution patch does not apply cleanly: {exc}")
    return errors


def _job_directory(out_base: Path) -> Path:
    jobs = [path for path in out_base.iterdir() if path.is_dir() and not path.name.startswith(".")] if out_base.exists() else []
    if len(jobs) != 1:
        raise RuntimeError(f"expected one Harbor job directory in {out_base}, found {len(jobs)}")
    return jobs[0]


def _trial_directory(job_dir: Path) -> Path:
    trials = [
        path
        for path in job_dir.iterdir()
        if path.is_dir() and not path.name.startswith(".") and (path / "result.json").exists()
    ]
    if len(trials) != 1:
        raise RuntimeError(f"expected one completed trial in {job_dir}, found {len(trials)}")
    return trials[0]


def run_harbor(
    task_dir: Path,
    *,
    mode: str,
    out_root: Path,
    agent: str | None = None,
    label: str | None = None,
) -> AttemptReport:
    """Run the exact Harbor nop/oracle/mutant verification command."""
    label = label or mode
    agent = agent or mode
    out_base = out_root / label
    if out_base.exists():
        shutil.rmtree(out_base)
    out_base.parent.mkdir(parents=True, exist_ok=True)
    argv = [
        HARBOR,
        "run",
        "-p",
        str(task_dir.resolve()),
        "-a",
        agent,
        "-k",
        "1",
        "-o",
        str(out_base.resolve()),
        "--no-delete",
        "-y",
    ]
    log_path = Path(".logs") / f"harbor-{task_dir.name}-{label}-{uuid.uuid4().hex[:8]}.log"
    log_path.parent.mkdir(parents=True, exist_ok=True)
    result = subprocess.run(argv, text=True, stdout=subprocess.PIPE, stderr=subprocess.STDOUT, check=False, timeout=1800)
    log_path.write_text(result.stdout)
    report = AttemptReport(
        kind=mode,
        ok=False,
        reward=None,
        exit_code=result.returncode,
        job_dir=None,
        log_path=str(log_path),
        argv=argv,
    )
    try:
        job_dir = _job_directory(out_base)
        trial_dir = _trial_directory(job_dir)
        report.job_dir = str(job_dir)
        payload = json.loads((trial_dir / "result.json").read_text())
        verifier = payload.get("verifier_result") or {}
        reward = (verifier.get("rewards") or {}).get("reward")
        if not isinstance(reward, (int, float)):
            raise RuntimeError("trial result has no numeric reward")
        report.reward = float(reward)
        reward_file = trial_dir / "verifier" / "reward.txt"
        if reward_file.exists():
            file_reward = float(reward_file.read_text().strip())
            if abs(file_reward - report.reward) > 1e-9:
                raise RuntimeError(f"reward mismatch: result={report.reward}, file={file_reward}")
        grade_path = trial_dir / "verifier" / "grade.json"
        if grade_path.exists():
            grade = json.loads(grade_path.read_text())
            report.p2p_ok = bool(grade.get("p2p_ok"))
            report.f2p_collection_ok = bool(grade.get("f2p_collection_ok"))
        report.ok = True
    except Exception as exc:  # noqa: BLE001
        report.error = str(exc)
    return report


def _record_attempt(
    ledger: Ledger | None,
    *,
    run_id: str | None,
    task_id: str | None,
    attempt: AttemptReport,
    attempt_no: int,
) -> None:
    if ledger is None or run_id is None or task_id is None:
        return
    argv = attempt.argv
    attempt_id = ledger.start_validation(
        run_id=run_id,
        task_id=task_id,
        kind=attempt.kind,
        attempt_no=attempt_no,
        argv=argv,
        job_dir=attempt.job_dir or "",
        log_path=attempt.log_path,
    )
    ledger.finish_validation(
        attempt_id,
        status="completed" if attempt.ok else "error",
        reward=attempt.reward,
        exit_code=attempt.exit_code,
        error=attempt.error,
    )


def _run_gate_set(
    task_dir: Path,
    mutants: list[Mutant],
    round_root: Path,
) -> tuple[AttemptReport, AttemptReport, list[AttemptReport]]:
    def run_one(mutant: Mutant) -> AttemptReport:
        return run_harbor(
            mutant.task_dir,
            mode="mutant",
            out_root=round_root,
            agent="oracle",
            label=mutant.name,
        )

    with ThreadPoolExecutor(max_workers=5) as pool:
        nop_future = pool.submit(run_harbor, task_dir, mode="nop", out_root=round_root)
        oracle_future = pool.submit(run_harbor, task_dir, mode="oracle", out_root=round_root)
        mutant_futures = [pool.submit(run_one, mutant) for mutant in mutants]
        nop = nop_future.result()
        oracle = oracle_future.result()
        mutant_results = [future.result() for future in mutant_futures]
    return nop, oracle, mutant_results


def _failure_summary(report: AttemptReport) -> str:
    return (
        f"{report.kind}: ok={report.ok} reward={report.reward} "
        f"exit={report.exit_code} p2p={report.p2p_ok} "
        f"f2p_collection={report.f2p_collection_ok} error={report.error}; "
        f"log={report.log_path}"
    )


def _invoke_repair(
    callback: Callable[[str], None] | None,
    summary: str,
    report: ValidationReport,
) -> bool:
    if callback is None:
        return False
    try:
        callback(summary)
        return True
    except Exception as exc:  # noqa: BLE001 - failed repairs stay in the ledger
        report.failure_summary = f"{summary} | repair failed: {exc}"
        return False


def validate_task(
    task_dir: Path,
    *,
    slot: str,
    repo: Path = cartographer.CACHE_REPO,
    out_root: Path = Path("artifacts/validation"),
    mutate: bool = True,
    max_repairs: int = 2,
    repair_callback: Callable[[str], None] | None = None,
    ledger: Ledger | None = None,
    run_id: str | None = None,
    task_id: str | None = None,
) -> ValidationReport:
    task_dir = task_dir.resolve()
    report = ValidationReport(task_dir=task_dir, slot=slot, ok=False, repairs=0)
    attempt_numbers = {"nop": 0, "oracle": 0, "mutant": 0}

    for repair_round in range(max_repairs + 1):
        static_errors = static_validate(task_dir, repo=repo)
        if static_errors:
            report.failure_summary = "static validation: " + " | ".join(static_errors)
            if repair_callback is None or repair_round >= max_repairs:
                return report
            if not _invoke_repair(repair_callback, report.failure_summary, report):
                return report
            report.repairs += 1
            continue

        round_root = out_root / task_dir.name / f"repair-{repair_round}"
        mutants: list[Mutant] = []
        if mutate:
            try:
                mutants = build_mutants(task_dir, out_root / task_dir.name / "mutants", repo=repo, count=3)
            except Exception as exc:  # noqa: BLE001
                report.failure_summary = f"mutator: {exc}"
                if repair_callback is None or repair_round >= max_repairs:
                    return report
                if not _invoke_repair(repair_callback, report.failure_summary, report):
                    return report
                report.repairs += 1
                continue

        nop, oracle, mutant_results = _run_gate_set(task_dir, mutants, round_root)
        report.attempts.extend([nop, oracle])
        attempt_numbers["nop"] += 1
        _record_attempt(
            ledger,
            run_id=run_id,
            task_id=task_id,
            attempt=nop,
            attempt_no=attempt_numbers["nop"],
        )

        attempt_numbers["oracle"] += 1
        _record_attempt(
            ledger,
            run_id=run_id,
            task_id=task_id,
            attempt=oracle,
            attempt_no=attempt_numbers["oracle"],
        )

        nop_ok = nop.ok and nop.reward == 0.0 and nop.p2p_ok
        oracle_ok = (
            oracle.ok
            and oracle.reward == 1.0
            and oracle.p2p_ok
            and oracle.f2p_collection_ok
        )
        if not nop_ok or not oracle_ok:
            report.failure_summary = " | ".join(
                summary
                for summary, passed in ((_failure_summary(nop), nop_ok), (_failure_summary(oracle), oracle_ok))
                if not passed
            )
            if repair_callback is None or repair_round >= max_repairs:
                return report
            if not _invoke_repair(repair_callback, report.failure_summary, report):
                return report
            report.repairs += 1
            continue

        if not mutate:
            report.ok = True
            report.failure_summary = ""
            return report

        mutant_records: list[dict[str, object]] = []
        mutant_ok = True

        for mutant, result in zip(mutants, mutant_results):
            attempt_numbers["mutant"] += 1
            attempt_id: str | None = None
            if ledger is not None and run_id is not None and task_id is not None:
                attempt_id = ledger.start_validation(
                    run_id=run_id,
                    task_id=task_id,
                    kind="mutant",
                    attempt_no=attempt_numbers["mutant"],
                    argv=[HARBOR, "run", "-p", str(mutant.task_dir), "-a", "oracle", "-k", "1"],
                    job_dir=result.job_dir or "",
                    log_path=result.log_path,
                )
                ledger.finish_validation(
                    attempt_id,
                    status="completed" if result.ok else "error",
                    reward=result.reward,
                    exit_code=result.exit_code,
                    error=result.error,
                )
            killed = bool(
                result.ok
                and result.reward is not None
                and result.reward < 1.0
                and result.p2p_ok
                and result.f2p_collection_ok
            )
            record = {
                "name": mutant.name,
                "reward": result.reward,
                "killed": killed,
                "exit_code": result.exit_code,
                "error": result.error,
                "log_path": result.log_path,
            }
            mutant_records.append(record)
            if ledger is not None and task_id is not None and attempt_id is not None:
                ledger.record_mutation(
                    task_id=task_id,
                    validation_attempt_id=attempt_id,
                    name=mutant.name,
                    patch_path=str(mutant.patch_path),
                    patch_sha256=mutant.patch_sha256,
                    killed=killed,
                )
            if not killed:
                mutant_ok = False

        report.mutants = mutant_records
        if mutant_ok and len(mutants) == 3:
            report.ok = True
            report.failure_summary = ""
            return report
        report.failure_summary = "mutation kill rate below 100%: " + json.dumps(mutant_records, sort_keys=True)
        if repair_callback is None or repair_round >= max_repairs:
            return report
        if not _invoke_repair(repair_callback, report.failure_summary, report):
            return report
        report.repairs += 1

    return report


def start_validation_run(
    ledger: Ledger,
    *,
    target_count: int,
    config: dict[str, object],
    baseline_log_path: str | None,
) -> str:
    return ledger.start_run(
        repo=cartographer.REPO_URL,
        base_commit=cartographer.BASE_COMMIT,
        harbor_version=_harbor_version(),
        target_count=target_count,
        config=config,
        baseline_status="passed" if baseline_log_path else "pending",
        baseline_log_path=baseline_log_path,
    )
