#!/usr/bin/env python3
"""Structural, leakage, security, and validation-matrix audit."""

from __future__ import annotations

import ast
import json
import re
import sqlite3
import sys
import tomllib
from pathlib import Path

BASE_COMMIT = "cf19179e8e2fd54c601378cec9e0d21bb12b6fb1"
EXPECTED_SUBSYSTEMS = {
    "param_types",
    "command_routing",
    "option_parsing",
    "help_formatting",
    "shell_completion",
}
UPSTREAM_TOKENS = {
    "duration-param-type": ["class Duration(ParamType"],
    "group-subcommand-aliases": ["def add_alias("],
    "helpformatter-bullet-list": ["def write_bullet_list("],
    "key-value-option": ["def key_value_option("],
    "completion-class-registry-snapshot": ["def get_completion_classes("],
    "duration-parameter-type": ["class DurationType", "DURATION: DurationType"],
    "case-insensitive-command-routing": ["Ambiguous command {name!r}; matches:"],
    "mutually-exclusive-option-groups": ["def option_group("],
    "plain-text-table-formatting": ["def format_table("],
    "ranked-shell-completions": ["def rank_completions(", "self.priority"],
}
LEAK_RE = re.compile(r"patch\.diff|solve\.sh|hidden test|line\s+\d+|:\d+\b|\bL\d+\b", re.I)
SECURITY_RE = re.compile(
    r"https?://|urllib|requests|httpx|socket|openai|api[_-]?key|"
    r"password\s*=|token\s*=|secret\s*=|eval\(|exec\(|os\.system|"
    r"subprocess|shell=True|/etc/passwd|rm\s+-rf",
    re.I,
)


def _rel(path: Path) -> str:
    try:
        return path.relative_to(Path.cwd()).as_posix()
    except ValueError:
        return str(path)


def audit_task(task_dir: Path, click_source: str) -> dict[str, object]:
    errors: list[str] = []
    required = [
        "task.toml",
        "instruction.md",
        "environment/Dockerfile",
        "environment/click-8.5.1.tar.gz",
        "environment/git",
        "environment/less",
        "solution/patch.diff",
        "solution/solve.sh",
        "tests/test.sh",
        "tests/grade.py",
        "tests/fail_to_pass.json",
        "tests/pass_to_pass.json",
    ]
    for relative in required:
        if not (task_dir / relative).is_file():
            errors.append(f"missing {relative}")
    wheelhouse = task_dir / "environment" / "wheelhouse"
    if not wheelhouse.is_dir() or not any(wheelhouse.glob("*.whl")):
        errors.append("missing bundled wheels")

    config = tomllib.loads((task_dir / "task.toml").read_text())
    try:
        from harbor.models.task.config import TaskConfig

        TaskConfig.model_validate(config)
    except Exception as exc:  # noqa: BLE001
        errors.append(f"Harbor TaskConfig invalid: {exc}")
    commit = config.get("metadata", {}).get("base_commit", "")
    if commit != BASE_COMMIT or len(commit) != 40:
        errors.append(f"base_commit mismatch: {commit!r}")
    if config.get("metadata", {}).get("repo") != "pallets/click":
        errors.append("metadata.repo is not pallets/click")
    if config.get("metadata", {}).get("category") != "feature-development":
        errors.append("category is not feature-development")
    subsystem = config.get("metadata", {}).get("subsystem")

    for relative in ("solution/solve.sh", "tests/test.sh"):
        path = task_dir / relative
        if path.exists() and not path.stat().st_mode & 0o111:
            errors.append(f"{relative} is not executable")

    instruction = (task_dir / "instruction.md").read_text()
    leaks = sorted(set(LEAK_RE.findall(instruction)))
    if leaks:
        errors.append(f"instruction leakage: {leaks}")

    dockerfile = (task_dir / "environment" / "Dockerfile").read_text()
    if "FROM python:3.12-slim" not in dockerfile:
        errors.append("Dockerfile does not use python:3.12-slim")
    if "COPY click-8.5.1.tar.gz" not in dockerfile or "COPY wheelhouse" not in dockerfile:
        errors.append("Dockerfile is not self-contained")
    if re.search(r"\b(curl|wget|apt-get|git clone)\b", dockerfile):
        errors.append("Dockerfile requires network tooling")

    manifests = {}
    for name in ("fail_to_pass.json", "pass_to_pass.json"):
        try:
            value = json.loads((task_dir / "tests" / name).read_text())
        except Exception as exc:  # noqa: BLE001
            errors.append(f"{name} invalid: {exc}")
            value = []
        if not isinstance(value, list) or not value or not all(isinstance(item, str) for item in value):
            errors.append(f"{name} is not a non-empty string array")
        manifests[name] = len(value) if isinstance(value, list) else 0

    feature_files = list((task_dir / "tests").glob("test_feature_*.py"))
    feature_test_count = 0
    if len(feature_files) != 1:
        errors.append("expected exactly one feature test module")
    else:
        tree = ast.parse(feature_files[0].read_text())
        feature_test_count = sum(
            isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef)) and node.name.startswith("test_")
            for node in tree.body
        )
        if not 8 <= feature_test_count <= 15:
            errors.append(f"feature test count is {feature_test_count}, expected 8-15")

    patch = (task_dir / "solution" / "patch.diff").read_text()
    changed = re.findall(r"^\+\+\+ b/(.+)$", patch, re.MULTILINE)
    if not changed or any(not path.startswith("src/click/") for path in changed):
        errors.append("solution patch escapes src/click")
    if "tests/" in "\n".join(changed):
        errors.append("solution patch modifies tests")

    security_hits: list[str] = []
    for relative in ("solution", "tests"):
        for path in sorted((task_dir / relative).rglob("*")):
            if not path.is_file() or path.suffix not in {".py", ".sh", ".diff"}:
                continue
            for line_number, line in enumerate(path.read_text(errors="replace").splitlines(), 1):
                if SECURITY_RE.search(line):
                    security_hits.append(f"{_rel(path)}:{line_number}: {line.strip()[:160]}")
    if security_hits:
        errors.append(f"security scan hits: {len(security_hits)}")

    upstream_hits = [token for token in UPSTREAM_TOKENS.get(task_dir.name, []) if token in click_source]
    if upstream_hits:
        errors.append(f"feature already present upstream: {upstream_hits}")
    if task_dir.name not in UPSTREAM_TOKENS:
        errors.append("no upstream-collision rule for task slug")

    return {
        "task": task_dir.name,
        "subsystem": subsystem,
        "ok": not errors,
        "errors": errors,
        "base_commit": commit,
        "feature_tests": feature_test_count,
        "fail_to_pass": manifests.get("fail_to_pass.json", 0),
        "pass_to_pass": manifests.get("pass_to_pass.json", 0),
        "changed_files": changed,
        "security_hits": security_hits,
        "instruction_leaks": leaks,
        "upstream_collisions": upstream_hits,
    }


def audit_ledger(expected_slugs: set[str] | None = None) -> dict[str, object]:
    path = Path("factory_ledger.db")
    if not path.exists():
        return {"ok": False, "error": "factory_ledger.db missing", "tasks": []}
    conn = sqlite3.connect(path)
    conn.row_factory = sqlite3.Row
    latest: dict[str, sqlite3.Row] = {}
    for row in conn.execute("SELECT * FROM tasks ORDER BY created_at"):
        if expected_slugs is None or row["slug"] in expected_slugs:
            latest[row["slug"]] = row
    output = []
    ok = len(latest) == (len(expected_slugs) if expected_slugs is not None else 5)
    for slug, task in sorted(latest.items(), key=lambda pair: pair[1]["subsystem"]):
        attempts = list(conn.execute("SELECT * FROM validation_attempts WHERE task_id = ?", (task["id"],)))
        mutations = list(conn.execute("SELECT * FROM mutation_results WHERE task_id = ?", (task["id"],)))
        nop = next((row["reward"] for row in attempts if row["kind"] == "nop" and row["status"] == "completed"), None)
        oracle = next((row["reward"] for row in attempts if row["kind"] == "oracle" and row["status"] == "completed"), None)
        killed = sum(row["killed"] for row in mutations)
        task_ok = (
            task["status"] == "validated"
            and nop == 0.0
            and oracle == 1.0
            and len(mutations) == 3
            and killed == 3
        )
        ok = ok and task_ok
        output.append(
            {
                "task": slug,
                "subsystem": task["subsystem"],
                "status": task["status"],
                "nop": nop,
                "oracle": oracle,
                "mutants": len(mutations),
                "killed": killed,
                "ok": task_ok,
            }
        )
    failures = []
    for row in conn.execute("SELECT slug, status, run_id FROM tasks WHERE status != 'validated'"):
        failures.append(dict(row))
    usage = conn.execute(
        "SELECT COUNT(*) AS calls, COALESCE(SUM(prompt_tokens),0) AS prompt_tokens, "
        "COALESCE(SUM(completion_tokens),0) AS completion_tokens, "
        "COALESCE(SUM(total_tokens),0) AS total_tokens, "
        "COALESCE(SUM(cost_usd),0) AS cost_usd, "
        "COALESCE(SUM(latency_ms),0) AS latency_ms FROM llm_calls"
    ).fetchone()
    conn.close()
    return {
        "ok": ok,
        "tasks": output,
        "historical_failures": failures,
        "llm": dict(usage),
    }


def main() -> int:
    task_dirs = sorted(
        path for path in Path("output_tasks").iterdir() if path.is_dir() and (path / "task.toml").exists()
    )
    click_source = "\n".join(
        path.read_text() for path in sorted(Path(".cache/click_repo/src/click").glob("*.py"))
    )
    task_reports = [audit_task(path, click_source) for path in task_dirs]
    subsystems = [report["subsystem"] for report in task_reports]
    structural_ok = (
        len(task_dirs) == 5
        and len(set(subsystems)) == 5
        and set(subsystems) == EXPECTED_SUBSYSTEMS
        and all(report["ok"] for report in task_reports)
    )
    ledger = audit_ledger({path.name for path in task_dirs})

    result = {
        "ok": bool(structural_ok and ledger["ok"]),
        "task_count": len(task_dirs),
        "unique_subsystems": sorted(set(subsystems)),
        "structural_ok": structural_ok,
        "tasks": task_reports,
        "validation": ledger,
    }
    Path("docs").mkdir(exist_ok=True)
    Path("docs/AUDIT.md").write_text(render_markdown(result))
    print(json.dumps(result, indent=2, sort_keys=True))
    return 0 if result["ok"] else 1


def render_markdown(result: dict[str, object]) -> str:
    lines = [
        "# HarborForge rubric audit",
        "",
        f"- Overall: **{'PASS' if result['ok'] else 'FAIL'}**",
        f"- Task packages: {result['task_count']}",
        f"- Subsystems: {', '.join(result['unique_subsystems'])}",
        "",
        "## Structural, leakage, and security",
        "",
        "| Task | Subsystem | Result | Tests | F2P | P2P | Issues |",
        "|---|---|---|---|---|---|---|",
    ]
    for task in result["tasks"]:
        issues = "; ".join(task["errors"]) if task["errors"] else "none"
        lines.append(
            f"| {task['task']} | {task['subsystem']} | {'PASS' if task['ok'] else 'FAIL'} | "
            f"{task['feature_tests']} | {task['fail_to_pass']} | {task['pass_to_pass']} | {issues} |"
        )
    lines.extend(
        [
            "",
            "## Validation matrix",
            "",
            "| Task | Status | Nop | Oracle | Mutants killed |",
            "|---|---|---|---|---|",
        ]
    )
    for task in result["validation"]["tasks"]:
        lines.append(
            f"| {task['task']} | {task['status']} | {task['nop']} | {task['oracle']} | "
            f"{task['killed']}/{task['mutants']} |"
        )
    failures = result["validation"].get("historical_failures", [])
    lines.extend(["", "## Historical failed/rejected attempts", ""])
    if failures:
        for failure in failures:
            lines.append(f"- `{failure['slug']}` in run `{failure['run_id']}`: {failure['status']}")
    else:
        lines.append("- None")
    llm = result["validation"].get("llm", {})
    lines.extend(
        [
            "",
            "## Live LLM telemetry",
            "",
            f"- Calls: {llm.get('calls', 0)}",
            f"- Prompt tokens: {llm.get('prompt_tokens', 0)}",
            f"- Completion tokens: {llm.get('completion_tokens', 0)}",
            f"- Total tokens: {llm.get('total_tokens', 0)}",
            f"- Cost USD: {llm.get('cost_usd', 0)}",
            f"- Latency ms: {llm.get('latency_ms', 0)}",
            "",
        ]
    )
    return "\n".join(lines)


if __name__ == "__main__":
    raise SystemExit(main())
