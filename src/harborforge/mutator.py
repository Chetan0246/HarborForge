"""AST-guided semantic mutants derived from a task's solution patch."""

from __future__ import annotations

import ast
import hashlib
import re
import shutil
from dataclasses import dataclass
from pathlib import Path

from . import cartographer, sandbox
from .generator import Worktree, _apply_patch, _run

COMPARE_FLIPS: dict[type[ast.cmpop], type[ast.cmpop]] = {
    ast.Eq: ast.NotEq,
    ast.NotEq: ast.Eq,
    ast.Lt: ast.GtE,
    ast.LtE: ast.Gt,
    ast.Gt: ast.LtE,
    ast.GtE: ast.Lt,
    ast.In: ast.NotIn,
    ast.NotIn: ast.In,
    ast.Is: ast.IsNot,
    ast.IsNot: ast.Is,
}


@dataclass(frozen=True)
class MutationCandidate:
    relative: str
    lineno: int
    col: int
    kind: str
    detail: str


@dataclass(frozen=True)
class Mutant:
    name: str
    task_dir: Path
    patch_path: Path
    patch_sha256: str


def _added_lines(patch: str) -> dict[str, set[int]]:
    added: dict[str, set[int]] = {}
    current: str | None = None
    new_line = 0
    in_hunk = False
    for line in patch.splitlines():
        if line.startswith("+++ b/"):
            current = line[6:]
            added.setdefault(current, set())
            in_hunk = False
            continue
        if line.startswith("diff --git "):
            current = None
            in_hunk = False
            continue
        match = re.match(r"^@@ -\d+(?:,\d+)? \+(\d+)(?:,\d+)? @@", line)
        if match:
            new_line = int(match.group(1))
            in_hunk = current is not None
            continue
        if not in_hunk or current is None:
            continue
        if line.startswith("+") and not line.startswith("+++"):
            added[current].add(new_line)
            new_line += 1
        elif line.startswith(" "):
            new_line += 1
    return {path: lines for path, lines in added.items() if path.endswith(".py") and lines}


def _is_new(node: ast.AST, added: set[int]) -> bool:
    start = getattr(node, "lineno", None)
    end = getattr(node, "end_lineno", start)
    if start is None:
        return False
    return any(line in added for line in range(start, int(end) + 1))


def _candidates_for(relative: str, source: str, added: set[int]) -> list[MutationCandidate]:
    tree = ast.parse(source, filename=relative)
    candidates: list[MutationCandidate] = []
    for node in ast.walk(tree):
        if not _is_new(node, added):
            continue
        if isinstance(node, ast.Compare) and node.ops and type(node.ops[0]) in COMPARE_FLIPS:
            candidates.append(
                MutationCandidate(
                    relative,
                    node.lineno,
                    node.col_offset,
                    "compare",
                    type(node.ops[0]).__name__,
                )
            )
        elif isinstance(node, ast.BoolOp):
            candidates.append(
                MutationCandidate(
                    relative,
                    node.lineno,
                    node.col_offset,
                    "boolop",
                    type(node.op).__name__,
                )
            )
        elif isinstance(node, (ast.If, ast.While)):
            candidates.append(
                MutationCandidate(
                    relative,
                    node.lineno,
                    node.col_offset,
                    "branch",
                    type(node).__name__,
                )
            )
        elif isinstance(node, ast.Return) and node.value is not None:
            candidates.append(
                MutationCandidate(
                    relative,
                    node.lineno,
                    node.col_offset,
                    "return",
                    "value",
                )
            )
        elif isinstance(node, ast.Constant) and isinstance(node.value, (str, int, float)) and not isinstance(node.value, bool):
            if (isinstance(node.value, str) and node.value) or not isinstance(node.value, str):
                candidates.append(
                    MutationCandidate(
                        relative,
                        node.lineno,
                        node.col_offset,
                        "constant",
                        type(node.value).__name__,
                    )
                )
    return candidates


def _select(candidates: list[MutationCandidate], count: int) -> list[MutationCandidate]:
    priority = {"compare": 0, "boolop": 1, "branch": 2, "return": 3, "constant": 4}
    selected: list[MutationCandidate] = []
    seen: set[tuple[str, int]] = set()
    for candidate in sorted(
        candidates,
        key=lambda value: (
            priority[value.kind],
            value.relative,
            value.lineno,
            value.col,
            value.kind,
        ),
    ):
        key = (candidate.relative, candidate.lineno, candidate.col, candidate.kind)
        if key in seen:
            continue
        selected.append(candidate)
        seen.add(key)
        if len(selected) >= count:
            break
    return selected


class _Mutator(ast.NodeTransformer):
    def __init__(self, target: MutationCandidate) -> None:
        self.target = target
        self.applied = False

    def _matches(self, node: ast.AST) -> bool:
        return (
            node.lineno == self.target.lineno
            and node.col_offset == self.target.col
            and not self.applied
        )

    def visit_Compare(self, node: ast.Compare) -> ast.AST:
        if self.target.kind == "compare" and self._matches(node):
            node.ops[0] = COMPARE_FLIPS[type(node.ops[0])]()
            self.applied = True
        return self.generic_visit(node)

    def visit_BoolOp(self, node: ast.BoolOp) -> ast.AST:
        if self.target.kind == "boolop" and self._matches(node):
            node.op = ast.Or() if isinstance(node.op, ast.And) else ast.And()
            self.applied = True
        return self.generic_visit(node)

    def visit_If(self, node: ast.If) -> ast.AST:
        if self.target.kind == "branch" and self._matches(node):
            node.test = ast.UnaryOp(op=ast.Not(), operand=node.test)
            self.applied = True
        return self.generic_visit(node)

    def visit_While(self, node: ast.While) -> ast.AST:
        if self.target.kind == "branch" and self._matches(node):
            node.test = ast.UnaryOp(op=ast.Not(), operand=node.test)
            self.applied = True
        return self.generic_visit(node)

    def visit_Return(self, node: ast.Return) -> ast.AST:
        if self.target.kind == "return" and self._matches(node):
            node.value = ast.Constant(value=None)
            self.applied = True
        return node

    def visit_Constant(self, node: ast.Constant) -> ast.AST:
        if self.target.kind == "constant" and self._matches(node):
            if isinstance(node.value, str):
                node.value = node.value + "_mutated"
            elif isinstance(node.value, int):
                node.value = node.value + 1
            elif isinstance(node.value, float):
                node.value = node.value + 1.0
            self.applied = True
        return node


def _mutate_source(source: str, candidate: MutationCandidate) -> str:
    tree = ast.parse(source)
    transformer = _Mutator(candidate)
    mutated = transformer.visit(tree)
    if not transformer.applied:
        raise RuntimeError(f"could not apply mutation at {candidate.relative}:{candidate.lineno}")
    ast.fix_missing_locations(mutated)
    rendered = ast.unparse(mutated) + "\n"
    compile(rendered, candidate.relative, "exec")
    return rendered


def _source_patch(worktree: Path) -> str:
    _run(["git", "add", "-A", "--", "src/click"], cwd=worktree)
    result = _run(["git", "diff", "--cached", "--binary", "--no-color", "HEAD", "--", "src/click"], cwd=worktree)
    patch = result.stdout.rstrip() + "\n"
    if not patch.strip():
        raise RuntimeError("mutant source diff is empty")
    return patch


def _feature_tests_kill(worktree: Path, task_dir: Path) -> bool:
    feature_files = list((task_dir / "tests").glob("test_feature_*.py"))
    if len(feature_files) != 1:
        return False
    test_path = worktree / "tests" / feature_files[0].name
    test_path.write_text(feature_files[0].read_text())
    python = Path(".cache/click_venv312/bin/python").absolute()
    if not python.exists():
        python = Path(".cache/click_venv/bin/python").absolute()
    try:
        result = sandbox.run_pytest(
            worktree,
            python,
            ["-q", "--tb=short", f"tests/{test_path.name}"],
            timeout=120,
        )
        return result.returncode != 0
    finally:
        test_path.unlink(missing_ok=True)


def build_mutants(
    task_dir: Path,
    output_root: Path,
    *,
    repo: Path,
    count: int = 3,
) -> list[Mutant]:
    task_dir = task_dir.resolve()
    patch = (task_dir / "solution" / "patch.diff").read_text()
    added = _added_lines(patch)
    if not added:
        raise RuntimeError("solution patch adds no Python lines")

    output_root.mkdir(parents=True, exist_ok=True)
    mutants: list[Mutant] = []
    with Worktree(repo, cartographer.BASE_COMMIT) as worktree:
        _apply_patch(worktree, patch)
        originals = {relative: (worktree / relative).read_text() for relative in added}
        candidates: list[MutationCandidate] = []
        for relative, lines in sorted(added.items()):
            candidates.extend(_candidates_for(relative, originals[relative], lines))
        selected = _select(candidates, len(candidates))
        if len(selected) < count:
            raise RuntimeError(f"only found {len(selected)} AST mutation candidates, need {count}")

        for candidate in selected:
            for relative, source in originals.items():
                (worktree / relative).write_text(source)
            try:
                mutated = _mutate_source(originals[candidate.relative], candidate)
            except RuntimeError:
                continue
            (worktree / candidate.relative).write_text(mutated)
            if not _feature_tests_kill(worktree, task_dir):
                continue
            mutant_patch = _source_patch(worktree)
            name = f"mutant-{len(mutants) + 1}-{candidate.kind}"
            mutant_dir = output_root / task_dir.name / name
            if mutant_dir.exists():
                shutil.rmtree(mutant_dir)
            shutil.copytree(task_dir, mutant_dir)
            patch_path = mutant_dir / "solution" / "patch.diff"
            patch_path.write_text(mutant_patch)
            mutants.append(
                Mutant(
                    name=name,
                    task_dir=mutant_dir,
                    patch_path=patch_path,
                    patch_sha256=hashlib.sha256(mutant_patch.encode()).hexdigest(),
                )
            )
            if len(mutants) >= count:
                break
        for relative, source in originals.items():
            (worktree / relative).write_text(source)
    return mutants
