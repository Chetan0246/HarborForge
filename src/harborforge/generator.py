"""LLM-guided task generation inside isolated git worktrees."""

from __future__ import annotations

import ast
import json
import re
import shutil
import subprocess
import time
import uuid
from dataclasses import dataclass
from pathlib import Path
from typing import Any

from . import cartographer, packager, sandbox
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

def compact_p2p(slot: str, nodes: list[str]) -> list[str]:
    """Use the complete upstream regression pool for every task."""
    del slot
    return list(nodes)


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


def _run(
    argv: list[str],
    *,
    cwd: Path,
    check: bool = True,
    env: dict[str, str] | None = None,
    timeout: int = 180,
) -> subprocess.CompletedProcess[str]:
    result = subprocess.run(
        argv,
        cwd=cwd,
        env=env,
        text=True,
        stdout=subprocess.PIPE,
        stderr=subprocess.STDOUT,
        check=False,
        timeout=timeout,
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
    targets = [item for item in targets if item in allowed]
    if not targets:
        raise ValueError(f"no target files inside {slot}")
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
    python = Path(".cache/click_venv/bin/python").absolute()
    result = sandbox.run_pytest(
        worktree,
        python,
        ["-q", "--tb=short", f"tests/{test_path.name}"],
    )
    nodes = _collect_feature_nodes(worktree, slug)
    return result.returncode == 0, result.stdout, nodes


def _collect_feature_nodes(worktree: Path, slug: str) -> list[str]:
    python = Path(".cache/click_venv/bin/python").absolute()
    result = sandbox.run_pytest(
        worktree,
        python,
        ["--collect-only", "-q", f"tests/{_test_filename(slug)}"],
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


_FIXTURE_MODULE = None


def _reference_fixture():
    """Load deterministic references only for explicit offline fixture runs."""
    global _FIXTURE_MODULE
    if _FIXTURE_MODULE is None:
        import importlib.util

        path = Path(__file__).resolve().parents[2] / "tests" / "fixtures" / "reference_features.py"
        spec = importlib.util.spec_from_file_location("harborforge_reference_fixture", path)
        if spec is None or spec.loader is None:
            raise RuntimeError(f"cannot load offline fixture: {path}")
        module = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(module)
        _FIXTURE_MODULE = module
    return _FIXTURE_MODULE


def _offline_spec(slot: str) -> ArchitectSpec:
    return _reference_fixture().spec_for(slot)


def _offline_builder(worktree: Path, spec: ArchitectSpec) -> BuilderResult:
    fixture = _reference_fixture()
    for slot in cartographer.SLOTS:
        if fixture.spec_for(slot).slug == spec.slug:
            tests_code, _slug = fixture.build(slot, worktree)
            return BuilderResult(patch_diff="", tests_code=tests_code)
    raise RuntimeError("unknown offline fixture task")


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


def _check_deadline(deadline: float | None) -> None:
    if deadline is not None and time.monotonic() > deadline:
        raise TimeoutError("per-task generation deadline exceeded")


def generate_task(
    *,
    slot: str,
    output_root: Path,
    survey_path: Path = Path(".cache/cartography.json"),
    repo: Path = cartographer.CACHE_REPO,
    client: LLMClient | None = None,
    offline: bool = False,
    overwrite: bool = False,
    deadline: float | None = None,
) -> GeneratedTask:
    if slot not in cartographer.SLOTS:
        raise ValueError(f"unknown slot: {slot}")
    survey = json.loads(survey_path.read_text())
    pass_to_pass = compact_p2p(slot, survey["pass_to_pass"])
    if not pass_to_pass:
        raise RuntimeError("cartography has no pass_to_pass regression pool")

    _check_deadline(deadline)
    if offline:
        spec = _offline_spec(slot)
    else:
        if client is None:
            raise RuntimeError("LLM client is required unless offline=True")
        architect_prompt = (
            f"Subsystem slot: {slot}\n\nCartography:\n{_slot_context(survey, slot)}\n\n"
            "Design one feature and return the required JSON object."
        )
        _check_deadline(deadline)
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
            _check_deadline(deadline)
            built = client.complete_json(system=BUILDER_SYSTEM, user=builder_prompt, stage="generate")
            result = _builder_result(built.data)
            builder = BuilderResult(patch_diff=result.patch_diff, tests_code=result.tests_code)
            for patch_attempt in range(4):
                try:
                    _install_builder(worktree, builder)
                    break
                except RuntimeError as exc:
                    if patch_attempt == 3:
                        raise RuntimeError(f"builder patch did not apply: {exc}") from exc
                    _check_deadline(deadline)
                    builder = _repair_builder(
                        worktree,
                        spec,
                        builder,
                        f"{PATCH_REPAIR_MESSAGE}\n\nApply error:\n{exc}",
                        client,
                    )

        for repair_attempt in range(4):
            ok, output, nodes = _run_feature_tests(worktree, spec.slug, builder.tests_code)
            if ok:
                break
            if offline or client is None or repair_attempt == 3:
                raise RuntimeError(
                    "generated feature tests failed in the reference worktree:\n"
                    f"{output[-8000:]}"
                )
            _check_deadline(deadline)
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
    deadline: float | None = None,
) -> None:
    survey = json.loads(survey_path.read_text())
    instruction = (task_dir / "instruction.md").read_text()
    patch = (task_dir / "solution" / "patch.diff").read_text()
    feature_files = list((task_dir / "tests").glob("test_feature_*.py"))
    if len(feature_files) != 1:
        raise RuntimeError("cannot repair a task without exactly one feature test file")
    tests = feature_files[0].read_text()
    current_patch = patch
    current_tests = tests
    current_instruction = instruction
    failure = failure_summary
    nodes: list[str] = []
    final_patch = ""
    succeeded = False
    for attempt in range(4):
        payload = {
            "slot": slot,
            "instruction_md": current_instruction,
            "patch_diff": current_patch,
            "tests_code": current_tests,
            "failure_summary": failure[-20_000:],
        }
        _check_deadline(deadline)
        repaired = client.complete_json(
            system=REPAIR_SYSTEM, user=json.dumps(payload, indent=2), stage="repair"
        ).data
        current_patch = repaired.get("patch_diff", current_patch)
        current_tests = repaired.get("tests_code", current_tests)
        current_instruction = repaired.get("instruction_md", current_instruction)
        try:
            result = _builder_result(
                {"patch_diff": current_patch, "tests_code": current_tests}
            )
            with Worktree(repo, cartographer.BASE_COMMIT) as worktree:
                _apply_patch(worktree, result.patch_diff)
                ok, output, nodes = _run_feature_tests(
                    worktree, task_dir.name, result.tests_code
                )
                if not ok:
                    raise RuntimeError(
                        f"repair tests failed in reference worktree:\n{output[-5000:]}"
                    )
                final_patch = _diff(worktree)
            current_patch = result.patch_diff
            current_tests = result.tests_code
            succeeded = True
            break
        except Exception as exc:  # noqa: BLE001 - retry only the failing artifact
            failure = f"{failure}\n\nRepair attempt {attempt + 1} failed: {exc}"
    if not succeeded:
        raise RuntimeError(f"repair did not converge after 4 attempts: {failure[-8000:]}")
    package_task(
        task_dir,
        slug=task_dir.name,
        slot=slot,
        difficulty="medium",
        instruction_md=current_instruction,
        patch_diff=final_patch,
        tests_code=current_tests,
        fail_to_pass=nodes,
        pass_to_pass=compact_p2p(slot, survey["pass_to_pass"]),
        tags=["click", slot, "feature-development"],
        overwrite=True,
        source_archive=packager.create_source_archive(repo),
    )
