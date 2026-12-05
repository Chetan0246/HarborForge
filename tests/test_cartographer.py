from __future__ import annotations

import subprocess
from pathlib import Path

from harborforge import cartographer


def _git(repo: Path, *args: str) -> None:
    subprocess.run(
        ["git", *args],
        cwd=repo,
        check=True,
        stdout=subprocess.DEVNULL,
        stderr=subprocess.DEVNULL,
    )


def _fixture_repo(tmp_path: Path) -> Path:
    for name in ("types.py", "core.py", "parser.py", "decorators.py", "formatting.py", "termui.py", "shell_completion.py"):
        path = tmp_path / "src" / "click" / name
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(
            'def convert(value: str, *, strict: bool = False) -> int:\n'
            '    """Convert a value."""\n'
            '    return int(value)\n\n'
            'class PublicType:\n'
            '    """A public type."""\n'
            '    def parse(self, value: str) -> str:\n'
            '        return value\n'
        )
    tests = tmp_path / "tests"
    tests.mkdir()
    (tests / "test_types.py").write_text("def test_convert():\n    assert True\n")
    (tests / "test_commands.py").write_text("def test_command():\n    assert True\n")
    _git(tmp_path, "init")
    _git(tmp_path, "config", "user.email", "factory@example.com")
    _git(tmp_path, "config", "user.name", "Factory")
    _git(tmp_path, "add", ".")
    _git(tmp_path, "commit", "-m", "fixture")
    return tmp_path


def test_slots_are_the_required_five_subsystems() -> None:
    assert list(cartographer.SLOTS) == [
        "param_types",
        "command_routing",
        "option_parsing",
        "help_formatting",
        "shell_completion",
    ]


def test_ast_index_extracts_signatures_docstrings_and_tests(tmp_path: Path) -> None:
    repo = _fixture_repo(tmp_path)
    survey = cartographer.build_survey(repo, ["tests/test_types.py::test_convert"])

    slot = survey["slots"]["param_types"]
    names = {symbol["name"] for symbol in slot["symbols"]}
    assert {"convert", "PublicType", "PublicType.parse"} <= names
    assert "def convert(value: str, *, strict: bool=False) -> int" in {
        symbol["signature"] for symbol in slot["symbols"] if symbol["name"] == "convert"
    }
    assert "Convert a value." in {symbol["docstring"] for symbol in slot["symbols"]}
    assert "tests/test_types.py" in slot["relevant_tests"]
    assert slot["recent_commits"][0].endswith(" fixture")
    assert survey["pass_to_pass"] == ["tests/test_types.py::test_convert"]


def test_collect_pytest_nodes_filters_summary_lines(tmp_path: Path, monkeypatch) -> None:
    calls: list[list[str]] = []

    def fake_run(argv, *, cwd=None, check=True):
        calls.append(argv)
        return subprocess.CompletedProcess(argv, 0, "tests/test_a.py::test_one\ntests/test_a.py::test_two\n1 passed\n")

    monkeypatch.setattr(cartographer, "_run", fake_run)
    nodes = cartographer.collect_pytest_nodes(Path("/python"), tmp_path)
    assert nodes == ["tests/test_a.py::test_one", "tests/test_a.py::test_two"]
    assert calls[0][1:4] == ["-m", "pytest", "--collect-only"]
