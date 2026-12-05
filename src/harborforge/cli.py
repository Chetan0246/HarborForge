"""Command-line entry point for HarborForge."""

from __future__ import annotations

import argparse
import json
import os
import shutil
import sys
import tomllib
from pathlib import Path

from . import __version__, cartographer, generator, packager
from .ledger import Ledger
from .llm_client import LLMClient
from .mutator import build_mutants
from .validator import run_harbor, start_validation_run, validate_task

SLOT_ORDER = list(cartographer.SLOTS)


def _json(data: object) -> None:
    print(json.dumps(data, indent=2, sort_keys=True))


def _client(ledger: Ledger, run_id: str, task_holder: dict[str, str | None]) -> LLMClient | None:
    if not os.environ.get("HARBORFORGE_MODEL"):
        return None

    def telemetry(data: dict[str, object]) -> None:
        ledger.record_llm_call(
            run_id=run_id,
            task_id=task_holder.get("id"),
            request_sha256=str(data.get("request_sha256") or ""),
            data=data,
        )

    return LLMClient(telemetry=telemetry)


def _promote(source: Path, destination: Path) -> None:
    destination.parent.mkdir(parents=True, exist_ok=True)
    temp = destination.parent / f".{destination.name}.tmp"
    if temp.exists():
        shutil.rmtree(temp)
    shutil.copytree(source, temp)
    if destination.exists():
        shutil.rmtree(destination)
    os.replace(temp, destination)


def _generate(args: argparse.Namespace) -> int:
    ledger = Ledger()
    slots = [args.slot] if args.slot else SLOT_ORDER[: args.count]
    if args.slot and args.count != 1:
        raise SystemExit("--slot can only be combined with --count 1")
    run_id = start_validation_run(
        ledger,
        target_count=len(slots),
        config={
            "slots": slots,
            "offline": args.offline or not os.environ.get("HARBORFORGE_MODEL"),
            "model": os.environ.get("HARBORFORGE_MODEL"),
        },
        baseline_log_path=".logs/baseline-pytest.log" if Path(".logs/baseline-pytest.log").exists() else None,
    )
    task_holder: dict[str, str | None] = {"id": None}
    client = _client(ledger, run_id, task_holder)
    results: list[dict[str, object]] = []
    overall = True
    try:
        for slot in slots:
            offline = args.offline or client is None
            if offline and slot != "param_types":
                results.append({"slot": slot, "ok": False, "error": "offline builder only supports param_types"})
                overall = False
                continue
            candidate_root = Path("artifacts/candidates")
            try:
                generated = generator.generate_task(
                    slot=slot,
                    output_root=candidate_root,
                    client=client,
                    offline=offline,
                    overwrite=True,
                )
            except Exception as exc:  # noqa: BLE001
                results.append({"slot": slot, "ok": False, "error": str(exc)})
                overall = False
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
            repair_callback = None
            if client is not None:
                repair_callback = lambda summary, task_dir=generated.task_dir, slot=slot: generator.repair_task(
                    task_dir=task_dir,
                    slot=slot,
                    failure_summary=summary,
                    client=client,
                )
            report = validate_task(
                generated.task_dir,
                slot=slot,
                out_root=Path("artifacts/validation").resolve(),
                mutate=True,
                max_repairs=2,
                repair_callback=repair_callback,
                ledger=ledger,
                run_id=run_id,
                task_id=task_id,
            )
            final_dir = Path(args.output) / generated.task_dir.name
            if report.ok:
                _promote(generated.task_dir, final_dir)
                ledger.set_task_status(task_id, "validated", task_dir=str(final_dir))
            else:
                ledger.set_task_status(task_id, "rejected")
            results.append({"slot": slot, "task": str(final_dir if report.ok else generated.task_dir), **report.as_dict()})
            overall = overall and report.ok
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
    client = _client(ledger, run_id, task_holder)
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
        max_repairs=2 if client is not None else 0,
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
    generate.add_argument("--offline", action="store_true")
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
