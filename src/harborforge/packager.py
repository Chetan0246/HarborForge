"""Emit and statically validate Harbor task packages."""

from __future__ import annotations

import hashlib
import json
import os
import re
import shutil
import tomllib
from pathlib import Path
from typing import Any

BASE_COMMIT = "cf19179e8e2fd54c601378cec9e0d21bb12b6fb1"
TEMPLATES = Path(__file__).with_name("templates")
EXPECTED_ROOT_KEYS = {"version", "metadata", "verifier", "agent", "environment"}


def _toml_string(value: str) -> str:
    return json.dumps(value, ensure_ascii=False)


def _task_toml(slot: str, difficulty: str, tags: list[str]) -> str:
    tags_toml = ", ".join(_toml_string(tag) for tag in tags)
    return f"""version = "1.0"

[metadata]
repo = "pallets/click"
base_commit = "{BASE_COMMIT}"
license = "BSD-3-Clause"
subsystem = {_toml_string(slot)}
difficulty = {_toml_string(difficulty)}
category = "feature-development"
tags = [{tags_toml}]

[verifier]
timeout_sec = 300.0
network_mode = "no-network"

[agent]
timeout_sec = 600.0

[environment]
build_timeout_sec = 600.0
cpus = 2
memory_mb = 2048
storage_mb = 4096
"""


def package_task(
    task_dir: Path,
    *,
    slug: str,
    slot: str,
    difficulty: str,
    instruction_md: str,
    patch_diff: str,
    tests_code: str,
    fail_to_pass: list[str],
    pass_to_pass: list[str],
    tags: list[str],
    overwrite: bool = False,
) -> Path:
    if not re.fullmatch(r"[a-z0-9]+(?:-[a-z0-9]+)*", slug):
        raise ValueError(f"invalid task slug: {slug!r}")
    patch_diff = patch_diff.rstrip() + "\n"
    if "tests/" in patch_diff or not patch_diff.strip():
        raise ValueError("solution patch must be non-empty and must not modify tests")

    task_dir = task_dir.resolve()
    task_dir.parent.mkdir(parents=True, exist_ok=True)
    temp = task_dir.parent / f".{task_dir.name}.tmp"
    if temp.exists():
        shutil.rmtree(temp)
    (temp / "environment").mkdir(parents=True)
    (temp / "solution").mkdir()
    (temp / "tests").mkdir()

    (temp / "task.toml").write_text(_task_toml(slot, difficulty, tags))
    (temp / "instruction.md").write_text(instruction_md.rstrip() + "\n")
    (temp / "environment" / "Dockerfile").write_text((TEMPLATES / "environment.Dockerfile").read_text())
    (temp / "solution" / "patch.diff").write_text(patch_diff)
    (temp / "solution" / "solve.sh").write_text((TEMPLATES / "solve.sh").read_text())
    feature_name = f"test_feature_{slug.replace('-', '_')}.py"
    (temp / "tests" / feature_name).write_text(tests_code.rstrip() + "\n")
    (temp / "tests" / "fail_to_pass.json").write_text(json.dumps(fail_to_pass, indent=2) + "\n")
    (temp / "tests" / "pass_to_pass.json").write_text(json.dumps(pass_to_pass, indent=2) + "\n")
    (temp / "tests" / "grade.py").write_text((TEMPLATES / "grade.py").read_text())
    (temp / "tests" / "test.sh").write_text((TEMPLATES / "test.sh").read_text())
    for executable in (temp / "solution" / "solve.sh", temp / "tests" / "test.sh"):
        executable.chmod(0o755)

    validate_task_dir(temp)
    if task_dir.exists():
        if not overwrite:
            shutil.rmtree(temp)
            raise FileExistsError(task_dir)
        shutil.rmtree(task_dir)
    os.replace(temp, task_dir)
    return task_dir


def validate_task_dir(task_dir: Path) -> dict[str, Any]:
    task_dir = task_dir.resolve()
    required = [
        "task.toml",
        "instruction.md",
        "environment/Dockerfile",
        "solution/solve.sh",
        "solution/patch.diff",
        "tests/test.sh",
        "tests/grade.py",
        "tests/fail_to_pass.json",
        "tests/pass_to_pass.json",
    ]
    missing = [relative for relative in required if not (task_dir / relative).is_file()]
    features = list((task_dir / "tests").glob("test_feature_*.py"))
    if len(features) != 1:
        raise ValueError(f"expected one feature test file, found {len(features)}")
    if missing:
        raise ValueError(f"missing task files: {missing}")

    raw = tomllib.loads((task_dir / "task.toml").read_text())
    unknown = set(raw) - EXPECTED_ROOT_KEYS
    if unknown:
        raise ValueError(f"unknown task.toml root keys: {sorted(unknown)}")

    from harbor.models.task.config import TaskConfig

    config = TaskConfig.model_validate(raw)
    if config.schema_version != "1.0":
        raise ValueError(f"unexpected schema version: {config.schema_version}")
    metadata = config.metadata
    expected = {
        "repo": "pallets/click",
        "base_commit": BASE_COMMIT,
        "license": "BSD-3-Clause",
        "category": "feature-development",
    }
    for key, value in expected.items():
        if metadata.get(key) != value:
            raise ValueError(f"metadata.{key} must be {value!r}")
    if not (task_dir / "solution" / "solve.sh").stat().st_mode & 0o111:
        raise ValueError("solution/solve.sh is not executable")
    if not (task_dir / "tests" / "test.sh").stat().st_mode & 0o111:
        raise ValueError("tests/test.sh is not executable")
    for manifest in ("fail_to_pass.json", "pass_to_pass.json"):
        value = json.loads((task_dir / "tests" / manifest).read_text())
        if not isinstance(value, list) or not value or not all(isinstance(item, str) for item in value):
            raise ValueError(f"{manifest} must be a non-empty string array")
    return config.model_dump()


def package_hash(task_dir: Path) -> str:
    digest = hashlib.sha256()
    for path in sorted(path for path in task_dir.rglob("*") if path.is_file()):
        digest.update(path.relative_to(task_dir).as_posix().encode())
        digest.update(b"\0")
        digest.update(path.read_bytes())
        digest.update(b"\0")
    return digest.hexdigest()
