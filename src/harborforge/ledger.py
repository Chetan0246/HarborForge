"""SQLite ledger and validation report exporters."""

from __future__ import annotations

import json
import sqlite3
import uuid
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

SCHEMA = """
PRAGMA journal_mode=WAL;
PRAGMA foreign_keys=ON;

CREATE TABLE IF NOT EXISTS runs (
    id TEXT PRIMARY KEY,
    repo TEXT NOT NULL,
    base_commit TEXT NOT NULL CHECK (length(base_commit) = 40),
    harbor_version TEXT NOT NULL,
    target_count INTEGER NOT NULL CHECK (target_count > 0),
    status TEXT NOT NULL CHECK (status IN ('running', 'succeeded', 'failed')),
    baseline_status TEXT NOT NULL DEFAULT 'pending'
        CHECK (baseline_status IN ('pending', 'passed', 'failed')),
    baseline_log_path TEXT,
    config_json TEXT NOT NULL DEFAULT '{}' CHECK (json_valid(config_json)),
    started_at TEXT NOT NULL,
    finished_at TEXT,
    error TEXT
);

CREATE TABLE IF NOT EXISTS tasks (
    id TEXT PRIMARY KEY,
    run_id TEXT NOT NULL REFERENCES runs(id) ON DELETE CASCADE,
    slug TEXT NOT NULL,
    subsystem TEXT NOT NULL,
    difficulty TEXT NOT NULL,
    status TEXT NOT NULL CHECK (status IN ('generated', 'validated', 'rejected')),
    task_dir TEXT NOT NULL,
    spec_json TEXT NOT NULL CHECK (json_valid(spec_json)),
    package_sha256 TEXT NOT NULL,
    created_at TEXT NOT NULL,
    updated_at TEXT NOT NULL,
    UNIQUE (run_id, slug),
    UNIQUE (run_id, subsystem)
);

CREATE TABLE IF NOT EXISTS validation_attempts (
    id TEXT PRIMARY KEY,
    run_id TEXT NOT NULL REFERENCES runs(id) ON DELETE CASCADE,
    task_id TEXT NOT NULL REFERENCES tasks(id) ON DELETE CASCADE,
    kind TEXT NOT NULL CHECK (kind IN ('nop', 'oracle', 'mutant')),
    attempt_no INTEGER NOT NULL CHECK (attempt_no > 0),
    status TEXT NOT NULL CHECK (status IN ('running', 'completed', 'error')),
    argv_json TEXT NOT NULL CHECK (json_valid(argv_json)),
    job_dir TEXT NOT NULL,
    log_path TEXT NOT NULL,
    exit_code INTEGER,
    reward REAL CHECK (reward BETWEEN 0.0 AND 1.0),
    started_at TEXT NOT NULL,
    finished_at TEXT,
    error TEXT,
    UNIQUE (task_id, kind, attempt_no)
);

CREATE TABLE IF NOT EXISTS mutation_results (
    id TEXT PRIMARY KEY,
    task_id TEXT NOT NULL REFERENCES tasks(id) ON DELETE CASCADE,
    validation_attempt_id TEXT NOT NULL UNIQUE
        REFERENCES validation_attempts(id) ON DELETE CASCADE,
    name TEXT NOT NULL,
    patch_path TEXT NOT NULL,
    patch_sha256 TEXT NOT NULL,
    killed INTEGER NOT NULL CHECK (killed IN (0, 1)),
    created_at TEXT NOT NULL,
    UNIQUE (task_id, name)
);

CREATE TABLE IF NOT EXISTS baseline_checks (
    id TEXT PRIMARY KEY,
    run_id TEXT NOT NULL REFERENCES runs(id) ON DELETE CASCADE,
    task_id TEXT NOT NULL REFERENCES tasks(id) ON DELETE CASCADE,
    status TEXT NOT NULL CHECK (status IN ('completed', 'error')),
    returncode INTEGER,
    passed INTEGER NOT NULL DEFAULT 0,
    failed INTEGER NOT NULL DEFAULT 0,
    skipped INTEGER NOT NULL DEFAULT 0,
    xfailed INTEGER NOT NULL DEFAULT 0,
    total INTEGER NOT NULL DEFAULT 0,
    log_path TEXT NOT NULL,
    started_at TEXT NOT NULL,
    finished_at TEXT NOT NULL,
    error TEXT
);

CREATE TABLE IF NOT EXISTS llm_calls (
    id TEXT PRIMARY KEY,
    run_id TEXT NOT NULL REFERENCES runs(id) ON DELETE CASCADE,
    task_id TEXT REFERENCES tasks(id) ON DELETE SET NULL,
    stage TEXT NOT NULL CHECK (stage IN ('survey', 'generate', 'repair', 'mutate')),
    provider TEXT NOT NULL,
    model TEXT NOT NULL,
    response_id TEXT,
    status TEXT NOT NULL CHECK (status IN ('succeeded', 'error')),
    request_sha256 TEXT NOT NULL,
    prompt_tokens INTEGER CHECK (prompt_tokens >= 0),
    completion_tokens INTEGER CHECK (completion_tokens >= 0),
    cached_tokens INTEGER CHECK (cached_tokens >= 0),
    total_tokens INTEGER CHECK (total_tokens >= 0),
    cost_usd REAL CHECK (cost_usd >= 0),
    latency_ms INTEGER NOT NULL CHECK (latency_ms >= 0),
    usage_json TEXT CHECK (json_valid(usage_json)),
    error TEXT,
    created_at TEXT NOT NULL
);

CREATE INDEX IF NOT EXISTS idx_tasks_run ON tasks(run_id);
CREATE INDEX IF NOT EXISTS idx_validation_task
    ON validation_attempts(task_id, kind, attempt_no);
CREATE INDEX IF NOT EXISTS idx_llm_run ON llm_calls(run_id, created_at);
"""


def utcnow() -> str:
    return datetime.now(timezone.utc).isoformat()


class Ledger:
    def __init__(self, path: Path = Path("factory_ledger.db")) -> None:
        self.path = path
        self.path.parent.mkdir(parents=True, exist_ok=True)
        self.conn = sqlite3.connect(self.path)
        self.conn.row_factory = sqlite3.Row
        self.conn.executescript(SCHEMA)
        self.conn.commit()

    def close(self) -> None:
        self.conn.close()

    def __enter__(self) -> "Ledger":
        return self

    def __exit__(self, *_exc: object) -> None:
        self.close()

    def start_run(
        self,
        *,
        repo: str,
        base_commit: str,
        harbor_version: str,
        target_count: int,
        config: dict[str, Any],
        baseline_status: str = "passed",
        baseline_log_path: str | None = None,
    ) -> str:
        run_id = str(uuid.uuid4())
        self.conn.execute(
            """
            INSERT INTO runs
                (id, repo, base_commit, harbor_version, target_count, status,
                 baseline_status, baseline_log_path, config_json, started_at)
            VALUES (?, ?, ?, ?, ?, 'running', ?, ?, ?, ?)
            """,
            (
                run_id,
                repo,
                base_commit,
                harbor_version,
                target_count,
                baseline_status,
                baseline_log_path,
                json.dumps(config, sort_keys=True),
                utcnow(),
            ),
        )
        self.conn.commit()
        return run_id

    def finish_run(self, run_id: str, *, status: str, error: str | None = None) -> None:
        self.conn.execute(
            "UPDATE runs SET status = ?, finished_at = ?, error = ? WHERE id = ?",
            (status, utcnow(), error, run_id),
        )
        self.conn.commit()

    def upsert_task(
        self,
        *,
        run_id: str,
        slug: str,
        subsystem: str,
        difficulty: str,
        task_dir: str,
        spec: dict[str, Any],
        package_sha256: str,
        status: str = "generated",
        task_id: str | None = None,
    ) -> str:
        task_id = task_id or str(uuid.uuid4())
        now = utcnow()
        existing = self.conn.execute(
            "SELECT id FROM tasks WHERE run_id = ? AND slug = ?", (run_id, slug)
        ).fetchone()
        if existing is None:
            self.conn.execute(
                """
                INSERT INTO tasks
                    (id, run_id, slug, subsystem, difficulty, status, task_dir,
                     spec_json, package_sha256, created_at, updated_at)
                VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                """,
                (
                    task_id,
                    run_id,
                    slug,
                    subsystem,
                    difficulty,
                    status,
                    task_dir,
                    json.dumps(spec, sort_keys=True),
                    package_sha256,
                    now,
                    now,
                ),
            )
        else:
            task_id = existing["id"]
            self.conn.execute(
                """
                UPDATE tasks SET status = ?, task_dir = ?, package_sha256 = ?,
                    spec_json = ?, updated_at = ? WHERE id = ?
                """,
                (status, task_dir, package_sha256, json.dumps(spec, sort_keys=True), now, task_id),
            )
        self.conn.commit()
        return task_id

    def set_task_status(self, task_id: str, status: str, *, task_dir: str | None = None) -> None:
        if task_dir is None:
            self.conn.execute(
                "UPDATE tasks SET status = ?, updated_at = ? WHERE id = ?",
                (status, utcnow(), task_id),
            )
        else:
            self.conn.execute(
                "UPDATE tasks SET status = ?, task_dir = ?, updated_at = ? WHERE id = ?",
                (status, task_dir, utcnow(), task_id),
            )
        self.conn.commit()

    def start_validation(
        self,
        *,
        run_id: str,
        task_id: str,
        kind: str,
        attempt_no: int,
        argv: list[str],
        job_dir: str,
        log_path: str,
    ) -> str:
        attempt_id = str(uuid.uuid4())
        self.conn.execute(
            """
            INSERT INTO validation_attempts
                (id, run_id, task_id, kind, attempt_no, status, argv_json,
                 job_dir, log_path, started_at)
            VALUES (?, ?, ?, ?, ?, 'running', ?, ?, ?, ?)
            """,
            (
                attempt_id,
                run_id,
                task_id,
                kind,
                attempt_no,
                json.dumps(argv),
                job_dir,
                log_path,
                utcnow(),
            ),
        )
        self.conn.commit()
        return attempt_id

    def finish_validation(
        self,
        attempt_id: str,
        *,
        status: str,
        reward: float | None,
        exit_code: int | None,
        error: str | None = None,
    ) -> None:
        self.conn.execute(
            """
            UPDATE validation_attempts
            SET status = ?, reward = ?, exit_code = ?, error = ?, finished_at = ?
            WHERE id = ?
            """,
            (status, reward, exit_code, error, utcnow(), attempt_id),
        )
        self.conn.commit()

    def record_mutation(
        self,
        *,
        task_id: str,
        validation_attempt_id: str,
        name: str,
        patch_path: str,
        patch_sha256: str,
        killed: bool,
    ) -> None:
        self.conn.execute(
            """
            INSERT INTO mutation_results
                (id, task_id, validation_attempt_id, name, patch_path,
                 patch_sha256, killed, created_at)
            VALUES (?, ?, ?, ?, ?, ?, ?, ?)
            ON CONFLICT(task_id, name) DO UPDATE SET
                validation_attempt_id = excluded.validation_attempt_id,
                patch_path = excluded.patch_path,
                patch_sha256 = excluded.patch_sha256,
                killed = excluded.killed
            """,
            (
                str(uuid.uuid4()),
                task_id,
                validation_attempt_id,
                name,
                patch_path,
                patch_sha256,
                int(killed),
                utcnow(),
            ),
        )
        self.conn.commit()

    def next_attempt_numbers(self, task_id: str) -> dict[str, int]:
        values = {"nop": 0, "oracle": 0, "mutant": 0}
        for row in self.conn.execute(
            "SELECT kind, MAX(attempt_no) AS n FROM validation_attempts WHERE task_id = ? GROUP BY kind",
            (task_id,),
        ):
            if row["kind"] in values:
                values[row["kind"]] = int(row["n"] or 0)
        return values

    def record_baseline_check(
        self,
        *,
        run_id: str,
        task_id: str,
        result: dict[str, object],
    ) -> None:
        self.conn.execute(
            """
            INSERT INTO baseline_checks
                (id, run_id, task_id, status, returncode, passed, failed,
                 skipped, xfailed, total, log_path, started_at, finished_at, error)
            VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
            """,
            (
                str(uuid.uuid4()),
                run_id,
                task_id,
                result.get("status", "completed"),
                result.get("returncode"),
                int(result.get("passed", 0)),
                int(result.get("failed", 0)),
                int(result.get("skipped", 0)),
                int(result.get("xfailed", 0)),
                int(result.get("total", 0)),
                str(result.get("log_path", "")),
                str(result.get("started_at", utcnow())),
                str(result.get("finished_at", utcnow())),
                result.get("error"),
            ),
        )
        self.conn.commit()

    def record_llm_call(
        self,
        *,
        run_id: str,
        task_id: str | None,
        request_sha256: str,
        data: dict[str, Any],
    ) -> None:
        self.conn.execute(
            """
            INSERT INTO llm_calls
                (id, run_id, task_id, stage, provider, model, response_id, status,
                 request_sha256, prompt_tokens, completion_tokens, cached_tokens,
                 total_tokens, cost_usd, latency_ms, usage_json, error, created_at)
            VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
            """,
            (
                str(uuid.uuid4()),
                run_id,
                task_id,
                data["stage"],
                data["provider"],
                data["model"],
                data.get("response_id"),
                data["status"],
                request_sha256,
                data.get("prompt_tokens"),
                data.get("completion_tokens"),
                data.get("cached_tokens"),
                data.get("total_tokens"),
                data.get("cost_usd"),
                data.get("latency_ms", 0),
                data.get("usage_json"),
                data.get("error"),
                utcnow(),
            ),
        )
        self.conn.commit()

    def export(self, docs_dir: Path = Path("docs")) -> dict[str, Any]:
        docs_dir.mkdir(parents=True, exist_ok=True)
        runs = [dict(row) for row in self.conn.execute("SELECT * FROM runs ORDER BY started_at")]
        task_rows = [dict(row) for row in self.conn.execute("SELECT * FROM tasks ORDER BY created_at")]
        attempts = [
            dict(row)
            for row in self.conn.execute("SELECT * FROM validation_attempts ORDER BY started_at")
        ]
        mutations = [
            dict(row)
            for row in self.conn.execute("SELECT * FROM mutation_results ORDER BY created_at")
        ]
        baselines = [
            dict(row)
            for row in self.conn.execute("SELECT * FROM baseline_checks ORDER BY finished_at")
        ]
        usage = self.conn.execute(
            "SELECT COALESCE(SUM(prompt_tokens), 0) AS prompt, "
            "COALESCE(SUM(completion_tokens), 0) AS completion, "
            "COALESCE(SUM(total_tokens), 0) AS total, "
            "COALESCE(SUM(cost_usd), 0) AS cost, "
            "COALESCE(SUM(latency_ms), 0) AS latency, "
            "COUNT(*) AS calls FROM llm_calls"
        ).fetchone()
        by_model = [
            dict(row)
            for row in self.conn.execute(
                "SELECT model, COUNT(*) AS calls, "
                "COALESCE(SUM(prompt_tokens), 0) AS prompt_tokens, "
                "COALESCE(SUM(completion_tokens), 0) AS completion_tokens, "
                "COALESCE(SUM(total_tokens), 0) AS total_tokens, "
                "COALESCE(SUM(cost_usd), 0) AS cost_usd, "
                "COALESCE(SUM(latency_ms), 0) AS latency_ms "
                "FROM llm_calls GROUP BY model ORDER BY model"
            )
        ]
        metrics = {
            "runs": len(runs),
            "tasks": len(task_rows),
            "unique_tasks": len({row["slug"] for row in task_rows}),
            "validated_tasks": 0,
            "validation_attempts": len(attempts),
            "mutants": len(mutations),
            "mutants_killed": sum(row["killed"] for row in mutations),
            "baseline_checks": len(baselines),
            "llm_calls": usage["calls"],
            "tokens": {
                "prompt": usage["prompt"],
                "completion": usage["completion"],
                "total": usage["total"],
            },
            "cost_usd": usage["cost"],
            "latency_ms": usage["latency"],
            "llm_by_model": by_model,
            "runs_detail": runs,
            "tasks_detail": task_rows,
            "mutations_detail": mutations,
            "baseline_checks_detail": baselines,
        }

        latest_by_subsystem: dict[str, dict[str, Any]] = {}
        for task in task_rows:
            previous = latest_by_subsystem.get(task["subsystem"])
            if previous is None or task["created_at"] > previous["created_at"]:
                latest_by_subsystem[task["subsystem"]] = task
        latest_tasks = sorted(latest_by_subsystem.values(), key=lambda row: row["subsystem"])
        metrics["validated_tasks"] = sum(row["status"] == "validated" for row in latest_tasks)
        metrics["latest_tasks_detail"] = latest_tasks
        latest_task_ids = {row["id"] for row in latest_tasks}
        latest_mutations = [row for row in mutations if row["task_id"] in latest_task_ids]
        metrics["latest_mutants"] = len(latest_mutations)
        metrics["latest_mutants_killed"] = sum(row["killed"] for row in latest_mutations)

        (docs_dir / "metrics.json").write_text(json.dumps(metrics, indent=2, sort_keys=True) + "\n")

        lines = [
            "# HarborForge validation",
            "",
            f"- Runs: {metrics['runs']}",
            f"- Unique tasks: {metrics['unique_tasks']}",
            f"- Validated tasks: {metrics['validated_tasks']}",
            f"- Latest mutants killed: {metrics['latest_mutants_killed']}/{metrics['latest_mutants']}",
            f"- LLM tokens: {metrics['tokens']['total']}",
            f"- LLM latency: {metrics['latency_ms']} ms",
            f"- Estimated LLM cost (USD): {metrics['cost_usd']}",
            "",
            "## Latest task matrix",
            "",
            "| Task | Subsystem | Status | Nop | Oracle | Mutants killed | Full baseline |",
            "|---|---|---|---|---|---|---|",
        ]
        for task in latest_tasks:
            task_attempts = [row for row in attempts if row["task_id"] == task["id"]]
            nop = next((row["reward"] for row in task_attempts if row["kind"] == "nop" and row["status"] == "completed"), None)
            oracle = next((row["reward"] for row in task_attempts if row["kind"] == "oracle" and row["status"] == "completed"), None)
            task_mutants = [row for row in mutations if row["task_id"] == task["id"]]
            killed = sum(row["killed"] for row in task_mutants)
            task_baselines = [row for row in baselines if row["task_id"] == task["id"]]
            baseline = task_baselines[-1] if task_baselines else None
            baseline_text = (
                f"{baseline['passed']} passed / {baseline['failed']} failed"
                if baseline is not None
                else "not recorded"
            )
            lines.append(
                f"| {task['slug']} | {task['subsystem']} | {task['status']} | "
                f"{nop} | {oracle} | {killed}/{len(task_mutants)} | {baseline_text} |"
            )

        lines.extend(
            [
                "",
                "## Validation history",
                "",
                "| Created | Task | Run | Status | Attempts / failure log |",
                "|---|---|---|---|---|",
            ]
        )
        for task in task_rows:
            task_attempts = [row for row in attempts if row["task_id"] == task["id"]]
            if task_attempts:
                summary = "<br>".join(
                    f"{row['kind']}: {row['status']} reward={row['reward']} "
                    f"exit={row['exit_code']} log={row['log_path']}"
                    for row in task_attempts
                )
            else:
                summary = "no Harbor attempts"
            lines.append(
                f"| {task['created_at']} | {task['slug']} | {task['run_id']} | "
                f"{task['status']} | {summary} |"
            )
        (docs_dir / "VALIDATION.md").write_text("\n".join(lines) + "\n")
        return metrics
