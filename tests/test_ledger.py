from __future__ import annotations

import json
from pathlib import Path

from harborforge.ledger import Ledger


def test_ledger_records_run_task_and_exports(tmp_path: Path) -> None:
    ledger = Ledger(tmp_path / "ledger.db")
    run_id = ledger.start_run(
        repo="https://github.com/pallets/click.git",
        base_commit="cf19179e8e2fd54c601378cec9e0d21bb12b6fb1",
        harbor_version="0.25.0",
        target_count=1,
        config={"model": "test"},
        baseline_status="passed",
        baseline_log_path=".logs/baseline.log",
    )
    task_id = ledger.upsert_task(
        run_id=run_id,
        slug="sample-task",
        subsystem="param_types",
        difficulty="medium",
        task_dir="output_tasks/sample-task",
        spec={"slug": "sample-task"},
        package_sha256="abc",
        status="validated",
    )
    attempt = ledger.start_validation(
        run_id=run_id,
        task_id=task_id,
        kind="oracle",
        attempt_no=1,
        argv=["harbor", "run"],
        job_dir="artifacts/oracle",
        log_path=".logs/oracle.log",
    )
    ledger.finish_validation(attempt, status="completed", reward=1.0, exit_code=0)
    ledger.finish_run(run_id, status="succeeded")
    metrics = ledger.export(tmp_path / "docs")
    ledger.close()

    assert metrics["runs"] == 1
    assert metrics["validated_tasks"] == 1
    assert metrics["validation_attempts"] == 1
    assert json.loads((tmp_path / "docs" / "metrics.json").read_text())["tasks"] == 1
    report = (tmp_path / "docs" / "VALIDATION.md").read_text()
    assert "sample-task" in report
    assert "1.0" in report
