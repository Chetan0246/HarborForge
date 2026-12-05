from __future__ import annotations

import json
import tomllib
from pathlib import Path

import pytest

from harborforge import packager


def _package(tmp_path: Path) -> Path:
    archive = tmp_path / "click.tar.gz"
    archive.write_bytes(b"fixture")
    wheels = tmp_path / "wheels"
    wheels.mkdir()
    (wheels / "fixture.whl").write_bytes(b"fixture")
    return packager.package_task(
        tmp_path / "task",
        slug="sample-task",
        slot="param_types",
        difficulty="medium",
        instruction_md="# Add behavior\n\nReturn 42.",
        patch_diff="diff --git a/src/click/types.py b/src/click/types.py\n--- a/src/click/types.py\n+++ b/src/click/types.py\n+pass\n",
        tests_code="def test_one():\n    assert True\n",
        fail_to_pass=["tests/test_feature_sample_task.py::test_one"],
        pass_to_pass=["tests/test_types/test_ParamType.py::test_name"],
        tags=["click", "param_types"],
        source_archive=archive,
        wheelhouse=wheels,
    )


def test_package_writes_complete_layout_and_exact_config(tmp_path: Path) -> None:
    task = _package(tmp_path)
    assert (task / "solution" / "solve.sh").stat().st_mode & 0o111
    assert (task / "tests" / "test.sh").stat().st_mode & 0o111
    assert (task / "environment" / "click-8.5.1.tar.gz").read_bytes() == b"fixture"
    raw = tomllib.loads((task / "task.toml").read_text())
    assert raw["version"] == "1.0"
    assert raw["metadata"]["base_commit"] == packager.BASE_COMMIT
    assert raw["verifier"]["timeout_sec"] == 300.0
    assert raw["agent"]["timeout_sec"] == 600.0
    assert raw["environment"]["memory_mb"] == 2048
    assert json.loads((task / "tests" / "fail_to_pass.json").read_text())
    assert packager.package_hash(task).startswith(packager.package_hash(task)[:8])


def test_unknown_root_key_is_rejected(tmp_path: Path) -> None:
    task = _package(tmp_path)
    config = task / "task.toml"
    config.write_text(config.read_text().replace('version = "1.0"', 'version = "1.0"\nbogus = true'))
    with pytest.raises(ValueError, match="unknown task.toml root keys"):
        packager.validate_task_dir(task)


def test_patch_must_not_touch_tests(tmp_path: Path) -> None:
    archive = tmp_path / "click.tar.gz"
    archive.write_bytes(b"fixture")
    wheels = tmp_path / "wheels"
    wheels.mkdir()
    (wheels / "fixture.whl").write_bytes(b"fixture")
    with pytest.raises(ValueError, match="only modify src/click"):
        packager.package_task(
            tmp_path / "bad",
            slug="bad-task",
            slot="param_types",
            difficulty="medium",
            instruction_md="x",
            patch_diff="diff --git a/tests/test_x.py b/tests/test_x.py\n+pass\n",
            tests_code="def test_one(): pass\n",
            fail_to_pass=["x::test_one"],
            pass_to_pass=["x::test_two"],
            tags=["click"],
            source_archive=archive,
            wheelhouse=wheels,
        )
