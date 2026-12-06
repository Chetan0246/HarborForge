"""Command-line entry point for HarborForge."""

from __future__ import annotations

import argparse
import json
import os
import shutil
import sys
import time
import tomllib
from pathlib import Path

from . import __version__, cartographer, generator, packager
from .ledger import Ledger
from .llm_client import LLMClient, OpenCodeLLMClient
from .mutator import build_mutants
from .validator import run_harbor, start_validation_run, validate_task

SLOT_ORDER = list(cartographer.SLOTS)


def _json(data: object) -> None:
    print(json.dumps(data, indent=2, sort_keys=True))


def _clients(
    ledger: Ledger,
    run_id: str,
    task_holder: dict[str, str | None],
    pending: list[dict[str, object]] | None = None,
) -> list[LLMClient | OpenCodeLLMClient]:
    def telemetry(data: dict[str, object]) -> None:
        if pending is not None:
            pending.append(data)
            return
        ledger.record_llm_call(
            run_id=run_id,
            task_id=task_holder.get("id"),
            request_sha256=str(data.get("request_sha256") or ""),
            data=data,
        )

    provider = os.environ.get("HARBORFORGE_PROVIDER")
    if not provider:
        provider = (
            "openai"
            if os.environ.get("OPENAI_BASE_URL") and os.environ.get("OPENAI_API_KEY")
            else "opencode"
        )
    provider = provider.lower()
    model = os.environ.get("HARBORFORGE_MODEL")
    if not model:
        model = "opencode-go/deepseek-v4.1-flash" if provider == "opencode" else "gpt-4o-mini"
    timeout = int(os.environ.get("HARBORFORGE_LLM_TIMEOUT", "600"))
    if provider == "opencode" or model.startswith("opencode-go/"):
        if shutil.which("opencode") is None:
            raise SystemExit("opencode CLI is required for the OpenCode provider")
        fallback = os.environ.get("HARBORFORGE_FALLBACK_MODEL", "opencode-go/glm-5.3")
        models = [model]
        if fallback and fallback != model:
            models.append(fallback)
        return [
            OpenCodeLLMClient(model=value, telemetry=telemetry, timeout=timeout, max_retries=2)
            for value in models
        ]
    return [LLMClient(telemetry=telemetry, timeout=timeout, max_retries=2)]


def _flush_pending(
    ledger: Ledger,
    run_id: str,
    task_id: str | None,
    pending: list[dict[str, object]],
) -> None:
    for data in pending:
        ledger.record_llm_call(
            run_id=run_id,
            task_id=task_id,
            request_sha256=str(data.get("request_sha256") or ""),
            data=data,
        )
    pending.clear()


def _promote(source: Path, destination: Path) -> None:
    destination.parent.mkdir(parents=True, exist_ok=True)
    temp = destination.parent / f".{destination.name}.tmp"
    backup = destination.parent / f".{destination.name}.old"
    if temp.exists():
        shutil.rmtree(temp)
    if backup.exists():
        shutil.rmtree(backup)
    shutil.copytree(source, temp)
    if destination.exists():
        os.replace(destination, backup)
    try:
        os.replace(temp, destination)
    except Exception:
        if backup.exists():
            os.replace(backup, destination)
        raise
    if backup.exists():
        shutil.rmtree(backup)


def _generate(args: argparse.Namespace) -> int:
    ledger = Ledger()
    slots = [args.slot] if args.slot else SLOT_ORDER[: args.count]
    if args.slot and args.count != 1:
        raise SystemExit("--slot can only be combined with --count 1")
    offline_fixture = bool(args.offline_fixture)
    run_id = start_validation_run(
        ledger,
        target_count=len(slots),
        config={
            "slots": slots,
            "offline_fixture": offline_fixture,
            "model": None if offline_fixture else os.environ.get("HARBORFORGE_MODEL", "opencode-go/deepseek-v4.1-flash"),
        },
        baseline_log_path=".logs/baseline-pytest.log" if Path(".logs/baseline-pytest.log").exists() else None,
    )
    task_holder: dict[str, str | None] = {"id": None}
    pending: list[dict[str, object]] = []
    clients = [None] if offline_fixture else _clients(ledger, run_id, task_holder, pending)
    if not offline_fixture and not clients:
        raise SystemExit("no live model configured; use --offline-fixture only for CI")
    results: list[dict[str, object]] = []
    overall = True
    task_timeout = int(os.environ.get("HARBORFORGE_TASK_TIMEOUT", "900"))
    try:
        for slot in slots:
            candidate_root = Path("artifacts/candidates")
            errors: list[str] = []
            accepted = False
            deadline = time.monotonic() + task_timeout
            for candidate_client in clients:
                pending.clear()
                client = candidate_client
                try:
                    generated = generator.generate_task(
                        slot=slot,
                        output_root=candidate_root,
                        client=client,
                        offline=offline_fixture,
                        overwrite=True,
                        deadline=None if offline_fixture else deadline,
                    )
                except Exception as exc:  # noqa: BLE001
                    _flush_pending(ledger, run_id, None, pending)
                    label = getattr(client, "model", "offline-fixture")
                    errors.append(f"{label}: {exc}")
                    continue
                task_id = ledger.upsert_task(
                    run_id=run_id,
                    slug=generated.task_dir.name,
                    subsystem=slot,
                    difficulty="medium",
                    task_dir=str(generated.task_dir),
                    spec={
                        "slug": generated.spec.slug,
                        "title": generated.spec.title,
                        "target_files": generated.spec.target_files,
                        "acceptance_criteria": generated.spec.acceptance_criteria,
                    },
                    package_sha256=packager.package_hash(generated.task_dir),
                )
                task_holder["id"] = task_id
                _flush_pending(ledger, run_id, task_id, pending)
                repair_callback = None
                if client is not None:
                    repair_callback = lambda summary, task_dir=generated.task_dir, slot=slot, client=client: generator.repair_task(
                        task_dir=task_dir,
                        slot=slot,
                        failure_summary=summary,
                        client=client,
                        deadline=deadline,
                    )
                report = validate_task(
                    generated.task_dir,
                    slot=slot,
                    out_root=Path("artifacts/validation").resolve(),
                    mutate=True,
                    max_repairs=3,
                    repair_callback=repair_callback,
                    ledger=ledger,
                    run_id=run_id,
                    task_id=task_id,
                )
                _flush_pending(ledger, run_id, task_id, pending)
                final_dir = Path(args.output) / generated.task_dir.name
                if report.ok:
                    _promote(generated.task_dir, final_dir)
                    ledger.set_task_status(task_id, "validated", task_dir=str(final_dir))
                    results.append({"slot": slot, "task": str(final_dir), **report.as_dict()})
                    accepted = True
                    break
                ledger.set_task_status(task_id, "rejected")
                errors.append(f"{getattr(client, 'model', 'offline-fixture')}: validation rejected")
                results.append({"slot": slot, "task": str(generated.task_dir), **report.as_dict()})
            if not accepted:
                overall = False
                if not results or results[-1].get("slot") != slot:
                    results.append({"slot": slot, "ok": False, "errors": errors})
        ledger.finish_run(run_id, status="succeeded" if overall else "failed")
    finally:
        ledger.close()
    _json({"ok": overall, "run_id": run_id, "results": results})
    return 0 if overall else 1


def _validate(args: argparse.Namespace) -> int:
    task_dir = Path(args.task_dir).resolve()
    from harborforge.packager import validate_task_dir

    validate_task_dir(task_dir)
    config = tomllib.loads((task_dir / "task.toml").read_text())
    slot = config["metadata"]["subsystem"]
    ledger = Ledger()
    run_id = start_validation_run(
        ledger,
        target_count=1,
        config={"slot": slot, "task": str(task_dir)},
        baseline_log_path=".logs/baseline-pytest.log" if Path(".logs/baseline-pytest.log").exists() else None,
    )
    task_id = ledger.upsert_task(
        run_id=run_id,
        slug=task_dir.name,
        subsystem=slot,
        difficulty=config["metadata"].get("difficulty", "medium"),
        task_dir=str(task_dir),
        spec={"slug": task_dir.name, "slot": slot},
        package_sha256=packager.package_hash(task_dir),
    )
    task_holder = {"id": task_id}
    clients = _clients(ledger, run_id, task_holder)
    client = clients[0] if clients else None
    repair_callback = None
    if client is not None:
        repair_callback = lambda summary: generator.repair_task(
            task_dir=task_dir,
            slot=slot,
            failure_summary=summary,
            client=client,
        )
    report = validate_task(
        task_dir,
        slot=slot,
        out_root=Path("artifacts/validation").resolve(),
        mutate=not args.no_mutate,
        max_repairs=3 if client is not None else 0,
        repair_callback=repair_callback,
        ledger=ledger,
        run_id=run_id,
        task_id=task_id,
    )
    ledger.set_task_status(task_id, "validated" if report.ok else "rejected", task_dir=str(task_dir))
    ledger.finish_run(run_id, status="succeeded" if report.ok else "failed")
    ledger.close()
    _json(report.as_dict())
    return 0 if report.ok else 1


def _mutate(args: argparse.Namespace) -> int:
    task_dir = Path(args.task_dir).resolve()
    config = tomllib.loads((task_dir / "task.toml").read_text())
    slot = config["metadata"]["subsystem"]
    ledger = Ledger()
    run_id = start_validation_run(
        ledger,
        target_count=1,
        config={"mode": "mutate-only", "task": str(task_dir)},
        baseline_log_path=None,
    )
    task_id = ledger.upsert_task(
        run_id=run_id,
        slug=task_dir.name,
        subsystem=slot,
        difficulty="medium",
        task_dir=str(task_dir),
        spec={"slug": task_dir.name, "mode": "mutate-only"},
        package_sha256=packager.package_hash(task_dir),
    )
    try:
        mutants = build_mutants(
            task_dir,
            Path("artifacts/mutants").resolve(),
            repo=cartographer.CACHE_REPO.resolve(),
            count=3,
        )
        records = []
        for index, mutant in enumerate(mutants, 1):
            result = run_harbor(
                mutant.task_dir,
                mode="mutant",
                out_root=Path("artifacts/validation").resolve() / task_dir.name / "mutate-only",
                agent="oracle",
                label=mutant.name,
            )
            killed = bool(
                result.ok
                and result.reward is not None
                and result.reward < 1.0
                and result.p2p_ok
                and result.f2p_collection_ok
            )
            attempt_id = ledger.start_validation(
                run_id=run_id,
                task_id=task_id,
                kind="mutant",
                attempt_no=index,
                argv=["harbor", "run", "-p", str(mutant.task_dir), "-a", "oracle", "-k", "1"],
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
            ledger.record_mutation(
                task_id=task_id,
                validation_attempt_id=attempt_id,
                name=mutant.name,
                patch_path=str(mutant.patch_path),
                patch_sha256=mutant.patch_sha256,
                killed=killed,
            )
            records.append({"name": mutant.name, "reward": result.reward, "killed": killed, "log_path": result.log_path})
        ok = len(records) == 3 and all(record["killed"] for record in records)
        ledger.set_task_status(task_id, "validated" if ok else "rejected", task_dir=str(task_dir))
        ledger.finish_run(run_id, status="succeeded" if ok else "failed")
        _json({"ok": ok, "killed": sum(bool(item["killed"]) for item in records), "total": len(records), "mutants": records})
        return 0 if ok else 1
    finally:
        ledger.close()


def _report(_args: argparse.Namespace) -> int:
    with Ledger() as ledger:
        metrics = ledger.export(Path("docs"))
    _json(metrics)
    return 0


def _survey(args: argparse.Namespace) -> int:
    repo = cartographer.ensure_checkout(Path(args.repo))
    nodes = json.loads(Path(".cache/pass_to_pass.json").read_text()) if Path(".cache/pass_to_pass.json").exists() else []
    survey = cartographer.build_survey(repo, nodes)
    Path(".cache/cartography.json").write_text(json.dumps(survey, indent=2) + "\n")
    _json({name: {"sources": slot["sources"], "symbols": len(slot["symbols"])} for name, slot in survey["slots"].items()})
    return 0


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(prog="harborforge")
    parser.add_argument("--version", action="version", version=__version__)
    sub = parser.add_subparsers(dest="command", required=True)

    generate = sub.add_parser("generate", help="generate and validate feature tasks")
    generate.add_argument("--count", type=int, default=5)
    generate.add_argument("--slot", choices=SLOT_ORDER)
    generate.add_argument("--output", default="output_tasks/")
    generate.add_argument("--offline-fixture", action="store_true", help="use deterministic CI fixtures instead of live LLM generation")
    generate.set_defaults(func=_generate)

    validate = sub.add_parser("validate", help="run static, nop, oracle, and mutant gates")
    validate.add_argument("task_dir")
    validate.add_argument("--no-mutate", action="store_true")
    validate.set_defaults(func=_validate)

    mutate = sub.add_parser("mutate", help="build and evaluate three AST mutants")
    mutate.add_argument("task_dir")
    mutate.set_defaults(func=_mutate)

    report = sub.add_parser("report", help="export docs/VALIDATION.md and docs/metrics.json")
    report.set_defaults(func=_report)

    survey = sub.add_parser("survey", help="refresh the AST cartography cache")
    survey.add_argument("--repo", default=str(cartographer.CACHE_REPO))
    survey.set_defaults(func=_survey)
    return parser


def main(argv: list[str] | None = None) -> int:
    parser = build_parser()
    args = parser.parse_args(argv)
    try:
        return int(args.func(args))
    except KeyboardInterrupt:
        return 130
    except Exception as exc:  # noqa: BLE001 - CLI reports structured failure
        print(json.dumps({"ok": False, "error": str(exc)}, indent=2), file=sys.stderr)
        return 1


if __name__ == "__main__":
    raise SystemExit(main())
