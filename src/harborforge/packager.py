"""Emit and statically validate Harbor task packages."""

from __future__ import annotations

import gzip
import hashlib
import json
import os
import re
import shutil
import subprocess
import tomllib
from pathlib import Path
from typing import Any

BASE_COMMIT = "cf19179e8e2fd54c601378cec9e0d21bb12b6fb1"
TEMPLATES = Path(__file__).with_name("templates")
EXPECTED_ROOT_KEYS = {"version", "metadata", "verifier", "agent", "environment"}
SOURCE_ARCHIVE = Path(".cache/click-8.5.1.tar.gz")
WHEELHOUSE = Path(".cache/wheelhouse")


def create_source_archive(repo: Path, destination: Path = SOURCE_ARCHIVE) -> Path:
    """Create a deterministic source archive from the pinned commit."""
    result = subprocess.run(
        ["git", "-C", str(repo), "archive", "--format=tar", BASE_COMMIT],
        stdout=subprocess.PIPE,
        stderr=subprocess.PIPE,
        check=False,
    )
    if result.returncode != 0:
        raise RuntimeError(f"git archive failed: {result.stderr.decode(errors='replace')}")
    destination.parent.mkdir(parents=True, exist_ok=True)
    destination.write_bytes(gzip.compress(result.stdout, mtime=0))
    return destination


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
    source_archive: Path | None = None,
    wheelhouse: Path | None = None,
) -> Path:
    if not re.fullmatch(r"[a-z0-9]+(?:-[a-z0-9]+)*", slug):
        raise ValueError(f"invalid task slug: {slug!r}")
    patch_diff = patch_diff.rstrip() + "\n"
    changed_paths = re.findall(r"^\+\+\+ b/(.+)$", patch_diff, re.MULTILINE)
    if not changed_paths or any(not path.startswith("src/click/") for path in changed_paths):
        raise ValueError("solution patch must be non-empty and only modify src/click")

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
    archive = source_archive or SOURCE_ARCHIVE
    if not archive.exists():
        raise FileNotFoundError(f"source archive is missing: {archive}")
    shutil.copyfile(archive, temp / "environment" / "click-8.5.1.tar.gz")
    wheels = wheelhouse or WHEELHOUSE
    if not wheels.is_dir() or not any(wheels.iterdir()):
        raise FileNotFoundError(f"wheelhouse is missing or empty: {wheels}")
    shutil.copytree(wheels, temp / "environment" / "wheelhouse")
    git_wrapper = temp / "environment" / "git"
    git_wrapper.write_text((TEMPLATES / "git_apply.py").read_text())
    git_wrapper.chmod(0o755)
    less_shim = temp / "environment" / "less"
    less_shim.write_text((TEMPLATES / "less").read_text())
    less_shim.chmod(0o755)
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
        "environment/click-8.5.1.tar.gz",
        "environment/git",
        "environment/less",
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
    wheelhouse = task_dir / "environment" / "wheelhouse"
    if not wheelhouse.is_dir() or not any(wheelhouse.iterdir()):
        raise ValueError("environment/wheelhouse is missing or empty")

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
