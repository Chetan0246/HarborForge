from __future__ import annotations

import importlib.util
from pathlib import Path

import pytest


def _module():
    path = Path(__file__).parents[1] / "src" / "harborforge" / "templates" / "git_apply.py"
    spec = importlib.util.spec_from_file_location("git_apply_template", path)
    module = importlib.util.module_from_spec(spec)
    assert spec.loader is not None
    spec.loader.exec_module(module)
    return module


def test_git_wrapper_applies_add_and_modify(tmp_path: Path, monkeypatch) -> None:
    monkeypatch.chdir(tmp_path)
    target = tmp_path / "src" / "click" / "types.py"
    target.parent.mkdir(parents=True)
    target.write_text("before\n")
    patch = tmp_path / "patch.diff"
    patch.write_text(
        "diff --git a/src/click/types.py b/src/click/types.py\n"
        "--- a/src/click/types.py\n"
        "+++ b/src/click/types.py\n"
        "@@ -1 +1,2 @@\n"
        "-before\n"
        "+after\n"
        "+added\n"
    )
    module = _module()
    assert module.main(["git", "apply", str(patch)]) == 0
    assert target.read_text() == "after\nadded\n"


def test_git_wrapper_rejects_mismatch(tmp_path: Path, monkeypatch) -> None:
    monkeypatch.chdir(tmp_path)
    target = tmp_path / "src" / "click" / "types.py"
    target.parent.mkdir(parents=True)
    target.write_text("unexpected\n")
    patch = tmp_path / "patch.diff"
    patch.write_text(
        "diff --git a/src/click/types.py b/src/click/types.py\n"
        "--- a/src/click/types.py\n"
        "+++ b/src/click/types.py\n"
        "@@ -1 +1 @@\n"
        "-before\n"
        "+after\n"
    )
    module = _module()
    with pytest.raises(ValueError, match="mismatch"):
        module.main(["git", "apply", str(patch)])
