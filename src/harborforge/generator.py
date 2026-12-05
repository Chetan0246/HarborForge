"""LLM-guided task generation inside isolated git worktrees."""

from __future__ import annotations

import ast
import json
import re
import shutil
import subprocess
import uuid
from dataclasses import dataclass
from pathlib import Path
from typing import Any

from . import cartographer, packager, reference_features
from .llm_client import LLMClient, OpenCodeLLMClient
from .packager import package_task

ARCHITECT_SYSTEM = """You design feature-development tasks for Click.
Return exactly one JSON object. The task must add one simple, self-contained
public behavior or API, never repair an existing bug. Prefer one small class or
function rather than a large framework. It must be deterministic, offline, and
must not require credentials. Avoid ideas visible in the supplied recent
upstream history. instruction_md is the only file seen by the evaluated agent:
describe behavior, constraints, errors, and examples without revealing patches,
hidden tests, or an implementation recipe.
Required keys: slug, title, instruction_md, target_files, acceptance_criteria.
slug: lowercase kebab-case. target_files: repository-relative Python paths.
acceptance_criteria: 3-8 concrete behavioral strings."""

BUILDER_SYSTEM = """You implement a Click feature and its independent tests.
Return exactly one JSON object with keys patch_diff and tests_code.
patch_diff must be a valid git unified diff against the supplied clean checkout.
Only modify src/click files. Do not modify tests, task files, or dependencies.
Keep the implementation focused: normally under 120 added source lines and 10-12
non-parametrized test functions. Avoid huge parameter matrices. tests_code is a
complete pytest module with 8-15 focused tests. Use public Click APIs and
CliRunner where useful. Include happy paths, edge cases, validation errors, and
interaction with existing APIs. Tests must be offline and must not read
credentials. Return no prose outside JSON."""

REPAIR_SYSTEM = """You repair a Click Harbor task after evidence shows the nop,
oracle, mutation, test, or patch-application gate is wrong. Return one JSON
object with any of these keys: patch_diff, tests_code, instruction_md. Change
only the failing artifact. patch_diff remains a git unified diff against the
same clean base commit and may only modify src/click files. Every modified file
must include diff --git, ---, and +++ headers, and every hunk must include a
valid @@ header. tests_code must remain a complete pytest module with 8-15
tests. Preserve behavior that already passed. Return no prose."""

PATCH_REPAIR_MESSAGE = (
    "The patch failed to apply. Return a complete, syntactically valid unified "
    "diff with diff --git, ---, +++, and @@ headers for every file and hunk."
)

ALLOWED_EXTRA_SOURCES = {"src/click/__init__.py"}

P2P_PREFIXES = {
    "param_types": ("tests/test_types/", "tests/test_arguments.py", "tests/test_options.py"),
    "command_routing": (
        "tests/test_commands.py",
        "tests/test_context.py",
        "tests/test_chain.py",
        "tests/test_command_decorators.py",
    ),
    "option_parsing": (
        "tests/test_options.py",
        "tests/test_parser.py",
        "tests/test_defaults.py",
        "tests/test_arguments.py",
    ),
    "help_formatting": (
        "tests/test_formatting.py",
        "tests/test_termui.py",
        "tests/test_info_dict.py",
    ),
    "shell_completion": ("tests/test_shell_completion.py",),
}


def compact_p2p(slot: str, nodes: list[str]) -> list[str]:
    """Keep existing Click tests that exercise the affected subsystem."""
    prefixes = P2P_PREFIXES[slot]
    selected = [node for node in nodes if node.startswith(prefixes)]
    if len(selected) < 50:
        raise RuntimeError(f"compact P2P pool for {slot} is too small: {len(selected)}")
    return selected


@dataclass(frozen=True)
class ArchitectSpec:
    slug: str
    title: str
    instruction_md: str
    target_files: list[str]
    acceptance_criteria: list[str]


@dataclass(frozen=True)
class BuilderResult:
    patch_diff: str
    tests_code: str


@dataclass(frozen=True)
class GeneratedTask:
    task_dir: Path
    spec: ArchitectSpec
    fail_to_pass: list[str]
    pass_to_pass: list[str]


class Worktree:
    def __init__(self, repo: Path, base_commit: str) -> None:
        self.repo = repo
        self.base_commit = base_commit
        self.path = (Path(".cache/worktrees") / f"{base_commit[:8]}-{uuid.uuid4().hex[:10]}").resolve()

    def __enter__(self) -> Path:
        self.path.parent.mkdir(parents=True, exist_ok=True)
        _run(["git", "worktree", "add", "--detach", str(self.path.resolve()), self.base_commit], cwd=self.repo)
        return self.path

    def __exit__(self, *_exc: object) -> None:
        _run(["git", "worktree", "remove", "--force", str(self.path.resolve())], cwd=self.repo, check=False)
        if self.path.exists():
            shutil.rmtree(self.path, ignore_errors=True)


def _run(argv: list[str], *, cwd: Path, check: bool = True, env: dict[str, str] | None = None) -> subprocess.CompletedProcess[str]:
    result = subprocess.run(
        argv,
        cwd=cwd,
        env=env,
        text=True,
        stdout=subprocess.PIPE,
        stderr=subprocess.STDOUT,
        check=False,
    )
    if check and result.returncode != 0:
        tail = "\n".join(result.stdout.splitlines()[-80:])
        raise RuntimeError(f"command failed ({result.returncode}): {' '.join(argv)}\n{tail}")
    return result


def _validate_slug(value: Any) -> str:
    if not isinstance(value, str) or not re.fullmatch(r"[a-z0-9]+(?:-[a-z0-9]+)*", value):
        raise ValueError("architect returned an invalid slug")
    return value


def _architect_spec(payload: dict[str, Any], slot: str) -> ArchitectSpec:
    required = {"slug", "title", "instruction_md", "target_files", "acceptance_criteria"}
    if not required <= set(payload):
        raise ValueError(f"architect response missing keys: {sorted(required - set(payload))}")
    targets = payload["target_files"]
    criteria = payload["acceptance_criteria"]
    if not isinstance(targets, list) or not targets or not all(isinstance(item, str) for item in targets):
        raise ValueError("target_files must be a non-empty string array")
    if not isinstance(criteria, list) or not 3 <= len(criteria) <= 8:
        raise ValueError("acceptance_criteria must contain 3-8 items")
    allowed = set(cartographer.SLOTS[slot]["sources"]) | ALLOWED_EXTRA_SOURCES
    if not set(targets) <= allowed:
        raise ValueError(f"target files outside {slot}: {targets}")
    if "patch.diff" in payload["instruction_md"] or "hidden test" in payload["instruction_md"].lower():
        raise ValueError("instruction leaks task packaging")
    return ArchitectSpec(
        slug=_validate_slug(payload["slug"]),
        title=str(payload["title"]),
        instruction_md=str(payload["instruction_md"]),
        target_files=targets,
        acceptance_criteria=[str(item) for item in criteria],
    )


def _builder_result(payload: dict[str, Any]) -> BuilderResult:
    patch = payload.get("patch_diff")
    tests = payload.get("tests_code")
    if not isinstance(patch, str) or not patch.strip() or not isinstance(tests, str) or not tests.strip():
        raise ValueError("builder response requires patch_diff and tests_code")
    count = sum(isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef)) and node.name.startswith("test_") for node in ast.parse(tests).body)
    if not 8 <= count <= 15:
        raise ValueError(f"builder must provide 8-15 top-level tests, got {count}")
    return BuilderResult(patch_diff=patch, tests_code=tests)


def _slot_context(survey: dict[str, Any], slot: str) -> str:
    value = survey["slots"][slot]
    return json.dumps(
        {
            "slot": slot,
            "sources": value["sources"],
            "symbols": value["symbols"],
            "relevant_tests": value["relevant_tests"],
            "recent_commits": value["recent_commits"],
        },
        indent=2,
    )


def _source_context(repo: Path, targets: list[str], limit: int = 140_000) -> str:
    chunks: list[str] = []
    used = 0
    for relative in targets:
        text = (repo / relative).read_text()
        if used + len(text) > limit:
            text = text[: max(0, limit - used)]
        chunks.append(f"### {relative}\n```python\n{text}\n```")
        used += len(text)
        if used >= limit:
            break
    return "\n\n".join(chunks)


def _test_filename(slug: str) -> str:
    return f"test_feature_{slug.replace('-', '_')}.py"


def _apply_patch(worktree: Path, patch: str) -> None:
    patch_path = Path("/tmp") / f"harborforge-{uuid.uuid4().hex}.diff"
    patch_path.write_text(patch.rstrip() + "\n")
    try:
        _run(["git", "apply", "--check", str(patch_path)], cwd=worktree)
        _run(["git", "apply", str(patch_path)], cwd=worktree)
    finally:
        patch_path.unlink(missing_ok=True)


def _run_feature_tests(worktree: Path, slug: str, tests_code: str) -> tuple[bool, str, list[str]]:
    test_path = worktree / "tests" / _test_filename(slug)
    test_path.write_text(tests_code.rstrip() + "\n")
    env = {"PYTHONPATH": str(worktree / "src"), "PATH": "/usr/local/bin:/usr/bin:/bin"}
    python = Path(".cache/click_venv/bin/python").absolute()
    result = _run(
        [str(python), "-m", "pytest", "-q", "--tb=short", f"tests/{test_path.name}"],
        cwd=worktree,
        check=False,
        env={**env, "HOME": str(Path.home())},
    )
    nodes = _collect_feature_nodes(worktree, slug, env)
    return result.returncode == 0, result.stdout, nodes


def _collect_feature_nodes(worktree: Path, slug: str, env: dict[str, str]) -> list[str]:
    python = Path(".cache/click_venv/bin/python").absolute()
    result = _run(
        [str(python), "-m", "pytest", "--collect-only", "-q", f"tests/{_test_filename(slug)}"],
        cwd=worktree,
        check=False,
        env={**env, "HOME": str(Path.home())},
    )
    if result.returncode != 0:
        raise RuntimeError(f"feature tests do not collect:\n{result.stdout[-4000:]}")
    nodes = [line.strip() for line in result.stdout.splitlines() if "::" in line and not line.startswith("<")]
    if not nodes:
        raise RuntimeError("feature test collection returned no nodes")
    return nodes


def _diff(worktree: Path) -> str:
    _run(["git", "add", "-A", "--", "src/click"], cwd=worktree)
    result = _run(["git", "diff", "--cached", "--binary", "--no-color", "HEAD", "--", "src/click"], cwd=worktree)
    patch = result.stdout.rstrip() + "\n"
    if not patch.strip():
        raise RuntimeError("builder produced an empty source diff")
    changed = [line for line in patch.splitlines() if line.startswith("+++ b/")]
    if any(not path.startswith("+++ b/src/click/") for path in changed):
        raise RuntimeError("solution patch touches files outside src/click")
    return patch


def _offline_spec(slot: str) -> ArchitectSpec:
    if slot != "param_types":
        return reference_features.spec_for(slot)
    instruction = """# Add a reusable duration parameter type

Click should provide a built-in parameter type for command-line durations.

Add a public `DurationType` class and a shared `DURATION` instance, both exported
from the top-level `click` package. A duration is returned as a
`datetime.timedelta`.

The textual format is one or more non-negative numeric segments followed by a
unit. Supported units, case-insensitively, are:

- milliseconds: `ms`, `millisecond`, `milliseconds`
- seconds: `s`, `sec`, `secs`, `second`, `seconds`
- minutes: `m`, `min`, `mins`, `minute`, `minutes`
- hours: `h`, `hr`, `hrs`, `hour`, `hours`
- days: `d`, `day`, `days`
- weeks: `w`, `wk`, `wks`, `week`, `weeks`

Segments may be adjacent or separated by whitespace, may appear in any order,
and may use fractional values. A single leading `+` or `-` applies to the whole
duration. For example, `1h30m`, `2 days 3hrs`, `1.5h`, and `-30m` are valid.
`0s` is valid.

`DurationType.convert` must pass through existing `timedelta` values and return
`None` when called with `None`. Empty strings, bare numbers without a unit,
unknown units, non-finite values, and values that overflow `timedelta` must raise
`click.BadParameter`.

The type's `name` is `duration`, its help metavar is `[DURATION]`, and its
`to_info_dict()` reports `param_type` `DurationType` and `name` `duration`. The type
must work with `click.option`, `click.argument`, prompts, and existing commands.
"""
    return ArchitectSpec(
        slug="duration-parameter-type",
        title="Add a reusable duration parameter type",
        instruction_md=instruction,
        target_files=["src/click/types.py", "src/click/__init__.py"],
        acceptance_criteria=[
            "DurationType and DURATION are importable from click and click.types",
            "Compound, fractional, signed, case-insensitive, and whitespace-separated durations parse to timedelta",
            "timedelta values pass through and None remains None",
            "Malformed, unitless, unknown-unit, non-finite, and overflowing values raise BadParameter",
            "DURATION works with options, arguments, and help metavar rendering",
        ],
    )


DURATION_CLASS = '''class DurationType(ParamType[timedelta]):
    """Convert human-readable duration strings into :class:`datetime.timedelta`.

    A duration consists of one or more numeric segments with units. Supported
    units are milliseconds, seconds, minutes, hours, days, and weeks. Segments
    may be combined, fractional, whitespace-separated, and in any order.
    """

    name = "duration"
    _UNITS: t.ClassVar[dict[str, float]] = {
        "ms": 0.001,
        "millisecond": 0.001,
        "milliseconds": 0.001,
        "s": 1.0,
        "sec": 1.0,
        "secs": 1.0,
        "second": 1.0,
        "seconds": 1.0,
        "m": 60.0,
        "min": 60.0,
        "mins": 60.0,
        "minute": 60.0,
        "minutes": 60.0,
        "h": 3600.0,
        "hr": 3600.0,
        "hrs": 3600.0,
        "hour": 3600.0,
        "hours": 3600.0,
        "d": 86400.0,
        "day": 86400.0,
        "days": 86400.0,
        "w": 604800.0,
        "wk": 604800.0,
        "wks": 604800.0,
        "week": 604800.0,
        "weeks": 604800.0,
    }
    _SEGMENT = re.compile(r"\\s*(?P<number>\\d+(?:\\.\\d+)?)\\s*(?P<unit>[A-Za-z]+)")

    def get_metavar(self, param: Parameter, ctx: Context) -> str:
        return "[DURATION]"

    def convert(
        self, value: t.Any, param: Parameter | None, ctx: Context | None
    ) -> timedelta:
        if isinstance(value, timedelta):
            return value
        if isinstance(value, bool) or not isinstance(value, str):
            self.fail(f"{value!r} is not a valid duration.", param, ctx)

        text = value.strip()
        if not text:
            self.fail("A duration cannot be empty.", param, ctx)

        sign = 1.0
        if text[0] in "+-":
            if text[0] == "-":
                sign = -1.0
            text = text[1:].lstrip()
        if not text:
            self.fail(f"{value!r} is not a valid duration.", param, ctx)

        total = 0.0
        position = 0
        segments = 0
        while position < len(text):
            match = self._SEGMENT.match(text, position)
            if match is None:
                self.fail(f"{value!r} is not a valid duration.", param, ctx)
            unit = match.group("unit").lower()
            if unit not in self._UNITS:
                self.fail(
                    f"{value!r} uses an unknown duration unit {unit!r}; "
                    "use ms, s, m, h, d, or w.",
                    param,
                    ctx,
                )
            total += float(match.group("number")) * self._UNITS[unit]
            position = match.end()
            segments += 1

        if segments == 0:
            self.fail(f"{value!r} is not a valid duration.", param, ctx)
        try:
            return timedelta(seconds=sign * total)
        except OverflowError:
            self.fail(f"{value!r} is outside the supported duration range.", param, ctx)

    def __repr__(self) -> str:
        return "DurationType"


DURATION: DurationType = DurationType()


'''

DURATION_TESTS = '''from datetime import timedelta

import pytest

import click
from click.types import DURATION
from click.types import DurationType


def test_compound_duration() -> None:
    assert DURATION.convert("1h30m", None, None) == timedelta(hours=1, minutes=30)


def test_long_alias_units_and_spacing() -> None:
    value = DURATION.convert("2 days 3hrs 4min 5 seconds 250 milliseconds", None, None)
    assert value == timedelta(days=2, hours=3, minutes=4, seconds=5, milliseconds=250)


def test_fractional_and_reordered_segments() -> None:
    assert DURATION.convert("30m 1.5h", None, None) == timedelta(minutes=120)


def test_negative_and_leading_plus() -> None:
    assert DURATION.convert("-30m", None, None) == timedelta(minutes=-30)
    assert DURATION.convert("+ 1h", None, None) == timedelta(hours=1)


def test_zero_and_case_insensitive() -> None:
    assert DURATION.convert("0S", None, None) == timedelta(0)
    assert DURATION.convert("1DAY", None, None) == timedelta(days=1)


def test_supported_alias_units() -> None:
    assert DURATION.convert("1wk 2hr 3sec 4ms", None, None) == timedelta(
        weeks=1, hours=2, seconds=3, milliseconds=4
    )


def test_timedelta_passthrough_and_none() -> None:
    original = timedelta(days=3)
    assert DURATION.convert(original, None, None) is original
    assert DURATION(None) is None


@pytest.mark.parametrize("value", ["", "30", "1h junk", "1h-30m", "nan h"])
def test_invalid_durations_raise_bad_parameter(value: str) -> None:
    with pytest.raises(click.BadParameter):
        DURATION.convert(value, None, None)


def test_unknown_unit_is_explained() -> None:
    with pytest.raises(click.BadParameter, match="unknown duration unit"):
        DURATION.convert("10fortnights", None, None)


def test_non_string_input_is_rejected() -> None:
    with pytest.raises(click.BadParameter):
        DURATION.convert(10, None, None)


def test_overflow_is_rejected() -> None:
    with pytest.raises(click.BadParameter):
        DURATION.convert("9" * 100 + "d", None, None)


def test_option_integration_and_metavar() -> None:
    @click.command()
    @click.option("--wait", type=click.DURATION)
    def cli(wait: timedelta) -> None:
        click.echo(f"{wait.total_seconds():.0f}")

    runner = click.testing.CliRunner()
    assert runner.invoke(cli, ["--wait", "1h30m"]).output == "5400\\n"
    assert "[DURATION]" in runner.invoke(cli, ["--help"]).output


def test_argument_integration() -> None:
    @click.command()
    @click.argument("interval", type=click.DURATION)
    def cli(interval: timedelta) -> None:
        click.echo(interval)

    result = click.testing.CliRunner().invoke(cli, ["2d"])
    assert result.exit_code == 0
    assert result.output.strip() == "2 days, 0:00:00"


def test_public_exports_and_info_dict() -> None:
    assert click.DurationType is DurationType
    assert click.DURATION is DURATION
    assert DURATION.to_info_dict() == {"param_type": "DurationType", "name": "duration"}
'''


def _offline_builder(worktree: Path, spec: ArchitectSpec) -> BuilderResult:
    if spec.slug != "duration-parameter-type":
        for slot in cartographer.SLOTS:
            if slot == "param_types":
                continue
            candidate = reference_features.spec_for(slot)
            if candidate.slug == spec.slug:
                tests_code, _slug = reference_features.build(slot, worktree)
                return BuilderResult(patch_diff="", tests_code=tests_code)
        raise RuntimeError("unknown offline task")
    types_path = worktree / "src" / "click" / "types.py"
    text = types_path.read_text()
    text = text.replace("import enum\nimport os\n", "import enum\nimport os\nimport re\n", 1)
    text = text.replace("from datetime import datetime\n", "from datetime import datetime\nfrom datetime import timedelta\n", 1)
    marker = "class _NumberParamTypeBase(\n"
    if marker not in text or "class DurationType" in text:
        raise RuntimeError("could not locate types.py insertion point")
    text = text.replace(marker, DURATION_CLASS + marker, 1)
    types_path.write_text(text)

    init_path = worktree / "src" / "click" / "__init__.py"
    init = init_path.read_text()
    marker = "from .types import DateTime as DateTime\n"
    insert = (
        "from .types import DURATION as DURATION\n"
        "from .types import DateTime as DateTime\n"
        "from .types import DurationType as DurationType\n"
    )
    if marker not in init or "DurationType" in init:
        raise RuntimeError("could not locate click/__init__.py insertion point")
    init_path.write_text(init.replace(marker, insert, 1))
    return BuilderResult(patch_diff="", tests_code=DURATION_TESTS)


def _reset_source(worktree: Path) -> None:
    _run(["git", "reset", "--hard", "HEAD"], cwd=worktree)
    _run(["git", "clean", "-fd", "--", "src/click"], cwd=worktree)


def _repair_builder(
    worktree: Path,
    spec: ArchitectSpec,
    current: BuilderResult,
    failure: str,
    client: LLMClient | OpenCodeLLMClient,
) -> BuilderResult:
    payload = {
        "feature": {
            "slug": spec.slug,
            "title": spec.title,
            "instruction_md": spec.instruction_md,
            "target_files": spec.target_files,
        },
        "patch_diff": current.patch_diff,
        "tests_code": current.tests_code,
        "failure": failure[-20_000:],
    }
    repaired = client.complete_json(
        system=REPAIR_SYSTEM,
        user=json.dumps(payload, indent=2),
        stage="repair",
    ).data
    merged = {
        "patch_diff": repaired.get("patch_diff", current.patch_diff),
        "tests_code": repaired.get("tests_code", current.tests_code),
    }
    return _builder_result(merged)


def _install_builder(worktree: Path, builder: BuilderResult) -> None:
    _reset_source(worktree)
    _apply_patch(worktree, builder.patch_diff)


def generate_task(
    *,
    slot: str,
    output_root: Path,
    survey_path: Path = Path(".cache/cartography.json"),
    repo: Path = cartographer.CACHE_REPO,
    client: LLMClient | None = None,
    offline: bool = False,
    overwrite: bool = False,
) -> GeneratedTask:
    if slot not in cartographer.SLOTS:
        raise ValueError(f"unknown slot: {slot}")
    survey = json.loads(survey_path.read_text())
    pass_to_pass = compact_p2p(slot, survey["pass_to_pass"])
    if not pass_to_pass:
        raise RuntimeError("cartography has no pass_to_pass regression pool")

    if offline:
        spec = _offline_spec(slot)
    else:
        if client is None:
            raise RuntimeError("LLM client is required unless offline=True")
        architect_prompt = (
            f"Subsystem slot: {slot}\n\nCartography:\n{_slot_context(survey, slot)}\n\n"
            "Design one feature and return the required JSON object."
        )
        architect = client.complete_json(system=ARCHITECT_SYSTEM, user=architect_prompt, stage="generate")
        spec = _architect_spec(architect.data, slot)

    with Worktree(repo, cartographer.BASE_COMMIT) as worktree:
        if offline:
            builder = _offline_builder(worktree, spec)
        else:
            assert client is not None
            builder_prompt = (
                f"Feature specification:\n{json.dumps(spec.__dict__, indent=2)}\n\n"
                f"Relevant symbols and upstream history:\n{_slot_context(survey, slot)}\n\n"
                f"Clean source context:\n{_source_context(worktree, spec.target_files)}\n\n"
                "Implement the feature and its tests. Return patch_diff and tests_code."
            )
            built = client.complete_json(system=BUILDER_SYSTEM, user=builder_prompt, stage="generate")
            result = _builder_result(built.data)
            builder = BuilderResult(patch_diff=result.patch_diff, tests_code=result.tests_code)
            for patch_attempt in range(3):
                try:
                    _install_builder(worktree, builder)
                    break
                except RuntimeError as exc:
                    if patch_attempt == 2:
                        raise RuntimeError(f"builder patch did not apply: {exc}") from exc
                    builder = _repair_builder(
                        worktree,
                        spec,
                        builder,
                        f"{PATCH_REPAIR_MESSAGE}\n\nApply error:\n{exc}",
                        client,
                    )

        for repair_attempt in range(3):
            ok, output, nodes = _run_feature_tests(worktree, spec.slug, builder.tests_code)
            if ok:
                break
            if offline or client is None or repair_attempt == 2:
                raise RuntimeError(
                    "generated feature tests failed in the reference worktree:\n"
                    f"{output[-8000:]}"
                )
            builder = _repair_builder(worktree, spec, builder, output, client)
            try:
                _install_builder(worktree, builder)
            except RuntimeError as exc:
                raise RuntimeError(f"repaired builder patch did not apply: {exc}") from exc
        patch = _diff(worktree)

    task_dir = output_root / spec.slug
    source_archive = packager.create_source_archive(repo)
    package_task(
        task_dir,
        slug=spec.slug,
        slot=slot,
        difficulty="medium",
        instruction_md=spec.instruction_md,
        patch_diff=patch,
        tests_code=builder.tests_code,
        fail_to_pass=nodes,
        pass_to_pass=pass_to_pass,
        tags=["click", slot, "feature-development"],
        overwrite=overwrite,
        source_archive=source_archive,
    )
    return GeneratedTask(
        task_dir=task_dir,
        spec=spec,
        fail_to_pass=nodes,
        pass_to_pass=pass_to_pass,
    )


def repair_task(
    *,
    task_dir: Path,
    slot: str,
    failure_summary: str,
    client: LLMClient,
    survey_path: Path = Path(".cache/cartography.json"),
    repo: Path = cartographer.CACHE_REPO,
) -> None:
    survey = json.loads(survey_path.read_text())
    instruction = (task_dir / "instruction.md").read_text()
    patch = (task_dir / "solution" / "patch.diff").read_text()
    feature_files = list((task_dir / "tests").glob("test_feature_*.py"))
    if len(feature_files) != 1:
        raise RuntimeError("cannot repair a task without exactly one feature test file")
    tests = feature_files[0].read_text()
    payload = {
        "slot": slot,
        "instruction_md": instruction,
        "patch_diff": patch,
        "tests_code": tests,
        "failure_summary": failure_summary[-20_000:],
    }
    repaired = client.complete_json(system=REPAIR_SYSTEM, user=json.dumps(payload, indent=2), stage="repair").data
    new_patch = repaired.get("patch_diff", patch)
    new_tests = repaired.get("tests_code", tests)
    new_instruction = repaired.get("instruction_md", instruction)
    result = _builder_result({"patch_diff": new_patch, "tests_code": new_tests})
    with Worktree(repo, cartographer.BASE_COMMIT) as worktree:
        _apply_patch(worktree, result.patch_diff)
        ok, output, nodes = _run_feature_tests(worktree, task_dir.name, result.tests_code)
        if not ok:
            raise RuntimeError(f"repair tests failed in reference worktree:\n{output[-5000:]}")
        final_patch = _diff(worktree)
    package_task(
        task_dir,
        slug=task_dir.name,
        slot=slot,
        difficulty="medium",
        instruction_md=new_instruction,
        patch_diff=final_patch,
        tests_code=result.tests_code,
        fail_to_pass=nodes,
        pass_to_pass=compact_p2p(slot, survey["pass_to_pass"]),
        tags=["click", slot, "feature-development"],
        overwrite=True,
        source_archive=packager.create_source_archive(repo),
    )
