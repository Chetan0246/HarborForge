"""Deterministic repository pinning and AST cartography."""

from __future__ import annotations

import ast
import json
import re
import subprocess
import sys
from dataclasses import asdict, dataclass
from pathlib import Path

REPO_URL = "https://github.com/pallets/click.git"
BASE_TAG = "8.5.1"
BASE_COMMIT = "cf19179e8e2fd54c601378cec9e0d21bb12b6fb1"
CACHE_REPO = Path(".cache/click_repo")
BASELINE_VENV = Path(".cache/click_venv")

SLOTS: dict[str, dict[str, list[str]]] = {
    "param_types": {
        "sources": ["src/click/types.py"],
        "test_candidates": ["tests/test_types.py", "tests/test_arguments.py"],
    },
    "command_routing": {
        "sources": ["src/click/core.py"],
        "test_candidates": ["tests/test_commands.py", "tests/test_context.py"],
    },
    "option_parsing": {
        "sources": ["src/click/parser.py", "src/click/decorators.py"],
        "test_candidates": ["tests/test_options.py", "tests/test_parser.py"],
    },
    "help_formatting": {
        "sources": ["src/click/formatting.py", "src/click/termui.py"],
        "test_candidates": ["tests/test_formatting.py", "tests/test_termui.py"],
    },
    "shell_completion": {
        "sources": ["src/click/shell_completion.py"],
        "test_candidates": ["tests/test_shell_completion.py"],
    },
}


@dataclass(frozen=True)
class Symbol:
    kind: str
    name: str
    signature: str
    docstring: str


def _run(argv: list[str], *, cwd: Path | None = None, check: bool = True) -> subprocess.CompletedProcess[str]:
    result = subprocess.run(
        argv,
        cwd=cwd,
        text=True,
        stdout=subprocess.PIPE,
        stderr=subprocess.STDOUT,
        check=False,
    )
    if check and result.returncode != 0:
        tail = "\n".join(result.stdout.splitlines()[-40:])
        raise RuntimeError(f"command failed ({result.returncode}): {' '.join(argv)}\n{tail}")
    return result


def ensure_checkout(
    repo_dir: Path = CACHE_REPO,
    *,
    repo_url: str = REPO_URL,
    base_commit: str = BASE_COMMIT,
) -> Path:
    """Clone or refresh the cache and leave a clean detached checkout."""
    repo_dir = repo_dir.resolve()
    if not (repo_dir / ".git").exists():
        repo_dir.parent.mkdir(parents=True, exist_ok=True)
        _run(["git", "clone", "--no-checkout", repo_url, str(repo_dir)])
    _run(["git", "fetch", "--tags", "--force", "origin"], cwd=repo_dir)
    _run(["git", "checkout", "--detach", base_commit], cwd=repo_dir)
    _run(["git", "reset", "--hard", base_commit], cwd=repo_dir)
    _run(["git", "clean", "-ffdx"], cwd=repo_dir)
    head = _run(["git", "rev-parse", "HEAD"], cwd=repo_dir).stdout.strip()
    if head != base_commit:
        raise RuntimeError(f"checkout mismatch: expected {base_commit}, got {head}")
    dirty = _run(["git", "status", "--porcelain"], cwd=repo_dir).stdout.strip()
    if dirty:
        raise RuntimeError(f"checkout is not clean:\n{dirty}")
    return repo_dir


def ensure_baseline_venv(
    repo_dir: Path,
    venv_dir: Path = BASELINE_VENV,
    *,
    base_python: str = sys.executable,
) -> Path:
    """Create a dedicated editable Click test environment once."""
    venv_dir = venv_dir.resolve()
    python = venv_dir / "bin" / "python"
    if not python.exists():
        venv_dir.parent.mkdir(parents=True, exist_ok=True)
        _run([base_python, "-m", "venv", str(venv_dir)])
    _run([str(python), "-m", "pip", "install", "--disable-pip-version-check", "-e", str(repo_dir), "pytest"])
    return python


def collect_pytest_nodes(python: Path, repo_dir: Path) -> list[str]:
    result = _run([str(python), "-m", "pytest", "--collect-only", "-q"], cwd=repo_dir)
    nodes: list[str] = []
    for line in result.stdout.splitlines():
        line = line.strip()
        if "::" in line and not line.startswith("<") and not line.startswith("="):
            nodes.append(line)
    if not nodes:
        raise RuntimeError("pytest collected no test node IDs")
    return nodes


def run_baseline(python: Path, repo_dir: Path, log_path: Path) -> dict[str, object]:
    """Run the full clean suite and return its recorded result."""
    log_path.parent.mkdir(parents=True, exist_ok=True)
    junit = log_path.with_suffix(".xml")
    result = _run(
        [
            str(python),
            "-m",
            "pytest",
            "-q",
            "--tb=short",
            f"--junitxml={junit}",
        ],
        cwd=repo_dir,
        check=False,
    )
    log_path.write_text(result.stdout)
    nodes = collect_pytest_nodes(python, repo_dir)
    return {
        "returncode": result.returncode,
        "passed": result.returncode == 0,
        "node_count": len(nodes),
        "log_path": str(log_path),
        "junit_path": str(junit),
        "node_ids": nodes,
    }


def _node_signature(node: ast.FunctionDef | ast.AsyncFunctionDef) -> str:
    prefix = "async def" if isinstance(node, ast.AsyncFunctionDef) else "def"
    signature = f"{prefix} {node.name}({ast.unparse(node.args)})"
    if node.returns is not None:
        signature += f" -> {ast.unparse(node.returns)}"
    return signature


def _symbols(path: Path) -> list[Symbol]:
    tree = ast.parse(path.read_text(), filename=str(path))
    found: list[Symbol] = []
    for node in tree.body:
        if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef)) and not node.name.startswith("_"):
            found.append(
                Symbol(
                    kind="function",
                    name=node.name,
                    signature=_node_signature(node),
                    docstring=ast.get_docstring(node) or "",
                )
            )
        elif isinstance(node, ast.ClassDef) and not node.name.startswith("_"):
            found.append(
                Symbol(
                    kind="class",
                    name=node.name,
                    signature=f"class {node.name}",
                    docstring=ast.get_docstring(node) or "",
                )
            )
            for child in node.body:
                if isinstance(child, (ast.FunctionDef, ast.AsyncFunctionDef)) and not child.name.startswith("_"):
                    found.append(
                        Symbol(
                            kind="method",
                            name=f"{node.name}.{child.name}",
                            signature=_node_signature(child),
                            docstring=ast.get_docstring(child) or "",
                        )
                    )
    return sorted(found, key=lambda symbol: (symbol.kind, symbol.name))


def _relevant_tests(repo_dir: Path, slot: dict[str, list[str]], symbols: list[Symbol]) -> list[str]:
    tests_dir = repo_dir / "tests"
    existing = {path.name for path in tests_dir.glob("test_*.py")}
    selected = {Path(name).name for name in slot["test_candidates"] if Path(name).name in existing}
    probes = {
        symbol.name.split(".")[-1]
        for symbol in symbols
        if len(symbol.name.split(".")[-1]) >= 5
    }
    for path in sorted(tests_dir.glob("test_*.py")):
        text = path.read_text(errors="replace")
        if any(re.search(rf"\b{re.escape(probe)}\b", text) for probe in probes):
            selected.add(path.name)
    return sorted(f"tests/{name}" for name in selected)


def build_survey(
    repo_dir: Path,
    pass_to_pass: list[str] | None = None,
    baseline: dict[str, object] | None = None,
) -> dict[str, object]:
    """Build a deterministic, JSON-serializable map of the five slots."""
    repo_dir = repo_dir.resolve()
    slots: dict[str, object] = {}
    for name, slot in SLOTS.items():
        symbols: list[Symbol] = []
        for relative in slot["sources"]:
            symbols.extend(_symbols(repo_dir / relative))
        recent = _run(
            ["git", "log", "-n", "30", "--oneline", "--", *slot["sources"]],
            cwd=repo_dir,
        ).stdout.splitlines()
        slots[name] = {
            "sources": slot["sources"],
            "symbols": [asdict(symbol) for symbol in symbols],
            "relevant_tests": _relevant_tests(repo_dir, slot, symbols),
            "recent_commits": recent,
        }
    return {
        "repo": REPO_URL,
        "tag": BASE_TAG,
        "base_commit": BASE_COMMIT,
        "baseline": {
            key: value
            for key, value in (baseline or {}).items()
            if key != "node_ids"
        },
        "pass_to_pass": pass_to_pass or [],
        "slots": slots,
    }
