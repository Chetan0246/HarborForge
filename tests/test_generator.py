from __future__ import annotations

import importlib.util
from pathlib import Path

from harborforge import generator


def _grade_module():
    path = Path(generator.__file__).with_name("templates") / "grade.py"
    spec = importlib.util.spec_from_file_location("harborforge_grade_template", path)
    module = importlib.util.module_from_spec(spec)
    assert spec.loader is not None
    spec.loader.exec_module(module)
    return module


def _junit(path: Path, cases: int, failures: int = 0) -> None:
    body = []
    for index in range(cases):
        failure = "<failure/>" if index < failures else ""
        body.append(f'<testcase classname="tests.test_x" name="test_{index}">{failure}</testcase>')
    path.write_text(f'<testsuites><testsuite tests="{cases}">{"".join(body)}</testsuite></testsuites>')


def test_grade_report_counts_failures_and_missing_cases(tmp_path: Path) -> None:
    module = _grade_module()
    report = tmp_path / "p2p.xml"
    _junit(report, 3, failures=1)
    result = module._report(report, 3, 1)
    assert result["ok"] is False
    assert result["passed"] == 2
    assert result["failed"] == 1
    assert module._report(tmp_path / "missing.xml", 3, 2)["collection_ok"] is False


def test_offline_builder_contract_has_supported_targets() -> None:
    spec = generator._offline_spec("param_types")
    assert spec.slug == "duration-parameter-type"
    assert set(spec.target_files) == {"src/click/types.py", "src/click/__init__.py"}
    result = generator._builder_result(
        {"patch_diff": "diff --git a/src/click/types.py b/src/click/types.py\n+x\n", "tests_code": generator.DURATION_TESTS}
    )
    assert result.tests_code == generator.DURATION_TESTS


def test_all_slots_have_distinct_offline_specs() -> None:
    specs = [generator._offline_spec(slot) for slot in (
        "param_types",
        "command_routing",
        "option_parsing",
        "help_formatting",
        "shell_completion",
    )]
    assert len({spec.slug for spec in specs}) == 5
    assert all(spec.target_files for spec in specs)
