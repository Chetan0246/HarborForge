"""Live Harbor-style verifier: apply a solution to pinned Click and grade it.

Mirrors each task's tests/test.sh + tests/grade.py, without Docker:
copy the pristine Click 8.5.1 tree, apply the patch with the task's offline
`git apply` shim, drop in the feature tests, run pass_to_pass and fail_to_pass
with JUnit XML, and compute the exact HarborForge reward.
"""

from __future__ import annotations

import json
import os
import shutil
import subprocess
import sys
import tempfile
import time
import xml.etree.ElementTree as ET
from pathlib import Path
from typing import Callable, Iterator

ROOT = Path(__file__).resolve().parent.parent
TASKS = ROOT / "output_tasks"
PRISTINE = Path(os.environ.get("CLICK_PRISTINE", ROOT / ".cache" / "click-8.5.1"))
PY = sys.executable


def ensure_pristine() -> Path:
    if (PRISTINE / "src" / "click" / "__init__.py").exists():
        return PRISTINE
    tarball = next(TASKS.glob("*/environment/click-8.5.1.tar.gz"))
    PRISTINE.mkdir(parents=True, exist_ok=True)
    shutil.unpack_archive(str(tarball), str(PRISTINE))
    return PRISTINE


def _report(path: Path, expected: int, exit_code: int) -> dict:
    if not path.exists():
        return {"ok": False, "collection_ok": False, "exit_code": exit_code, "expected": expected,
                "seen": 0, "passed": 0, "failed": 0, "skipped": 0, "error": "missing JUnit XML"}
    try:
        root = ET.parse(path).getroot()
    except ET.ParseError as exc:
        return {"ok": False, "collection_ok": False, "exit_code": exit_code, "expected": expected,
                "seen": 0, "passed": 0, "failed": 0, "skipped": 0, "error": f"invalid JUnit XML: {exc}"}
    cases = list(root.iter("testcase"))
    failed = sum(1 for c in cases if c.find("failure") is not None or c.find("error") is not None)
    skipped = sum(1 for c in cases if c.find("skipped") is not None)
    passed = len(cases) - failed - skipped
    collection_ok = len(cases) == expected and exit_code in (0, 1)
    return {"ok": collection_ok and failed == 0 and exit_code == 0, "collection_ok": collection_ok,
            "exit_code": exit_code, "expected": expected, "seen": len(cases), "passed": passed,
            "failed": failed, "skipped": skipped, "error": None}


def reward_from(p2p: dict, f2p: dict, n_f2p: int) -> float:
    if not p2p["ok"]:
        return 0.0
    if f2p["collection_ok"] and f2p["passed"] == n_f2p:
        return 1.0
    if f2p["collection_ok"] and n_f2p > 0:
        return f2p["passed"] / n_f2p
    return 0.0


def _pytest(workdir: Path, nodes: list[str], xml: Path, log: Callable[[str], None]) -> int:
    listfile = workdir / ".nodes.txt"
    listfile.write_text("\n".join(nodes))
    env = dict(os.environ, PYTHONPATH=str(workdir / "src"), PYTHONDONTWRITEBYTECODE="1",
               PATH=str(workdir / ".bin") + os.pathsep + os.environ.get("PATH", ""))
    # Read node ids from a file via a tiny shim so ids with spaces survive intact.
    code = (
        "import sys,pytest;ids=open(sys.argv[1]).read().splitlines();"
        "sys.exit(pytest.main(['-q','--tb=line','-p','no:cacheprovider','--junitxml='+sys.argv[2],*ids]))"
    )
    proc = subprocess.Popen([PY, "-c", code, str(listfile), str(xml)], cwd=workdir, env=env,
                            stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True)
    tail: list[str] = []
    assert proc.stdout
    for line in proc.stdout:
        line = line.rstrip()
        if line:
            tail.append(line)
            if len(tail) > 400:
                tail.pop(0)
            if not line.startswith((".", "s", "x")) or len(line) < 60:
                log(line)
    try:
        return proc.wait(timeout=300)
    except subprocess.TimeoutExpired:
        proc.kill()
        return 2


def run(task: str, mode: str, custom_patch: str | None = None) -> Iterator[dict]:
    """Yield progress events, ending with a {"type": "result", ...} event."""
    tdir = TASKS / task
    if not tdir.is_dir() or "/" in task or ".." in task:
        yield {"type": "error", "msg": f"unknown task {task}"}
        return
    started = time.time()
    logs: list[dict] = []

    def log(msg: str) -> None:
        logs.append({"type": "log", "msg": msg})

    pristine = ensure_pristine()
    work = Path(tempfile.mkdtemp(prefix=f"hf-{task}-"))
    try:
        yield {"type": "log", "msg": f"$ fresh checkout of pallets/click 8.5.1 @ cf19179e -> {work.name}"}
        shutil.copytree(pristine, work, dirs_exist_ok=True)

        if mode == "oracle":
            patch = (tdir / "solution" / "patch.diff").read_text()
        elif mode == "custom":
            patch = custom_patch or ""
        else:
            patch = ""
        if patch.strip():
            pfile = work / ".agent.patch"
            pfile.write_text(patch if patch.endswith("\n") else patch + "\n")
            yield {"type": "log", "msg": f"$ git apply solution ({mode}, {patch.count(chr(10))} lines)"}
            ap = subprocess.run([PY, str(tdir / "environment" / "git"), "apply", str(pfile)],
                                cwd=work, capture_output=True, text=True)
            if ap.returncode != 0:
                yield {"type": "log", "msg": "patch failed to apply: " + (ap.stderr or ap.stdout).strip()[:800]}
        else:
            yield {"type": "log", "msg": "$ nop agent: no changes applied"}

        bindir = work / ".bin"
        bindir.mkdir(exist_ok=True)
        for shim in ("git", "less"):  # same offline shims the task's Docker image installs
            dst = bindir / shim
            shutil.copy(tdir / "environment" / shim, dst)
            dst.chmod(0o755)
        for f in (tdir / "tests").glob("test_feature_*.py"):
            shutil.copy(f, work / "tests" / f.name)
        p2p = json.loads((tdir / "tests" / "pass_to_pass.json").read_text())
        f2p = json.loads((tdir / "tests" / "fail_to_pass.json").read_text())

        yield {"type": "log", "msg": f"$ pytest pass_to_pass ({len(p2p)} regression nodes)"}
        yield {"type": "stage", "stage": "p2p"}
        p2p_exit = _pytest(work, p2p, work / "p2p.xml", log)
        yield from logs; logs.clear()
        p2p_rep = _report(work / "p2p.xml", len(p2p), p2p_exit)
        yield {"type": "log", "msg": f"pass_to_pass: {p2p_rep['passed']} passed, {p2p_rep['failed']} failed, {p2p_rep['skipped']} skipped"}

        yield {"type": "log", "msg": f"$ pytest fail_to_pass ({len(f2p)} feature nodes)"}
        yield {"type": "stage", "stage": "f2p"}
        f2p_exit = _pytest(work, f2p, work / "f2p.xml", log)
        yield from logs; logs.clear()
        f2p_rep = _report(work / "f2p.xml", len(f2p), f2p_exit)
        yield {"type": "log", "msg": f"fail_to_pass: {f2p_rep['passed']} passed, {f2p_rep['failed']} failed"}

        reward = reward_from(p2p_rep, f2p_rep, len(f2p))
        yield {"type": "result", "task": task, "mode": mode, "reward": round(reward, 4),
               "p2p": p2p_rep, "f2p": f2p_rep, "seconds": round(time.time() - started, 1)}
    finally:
        shutil.rmtree(work, ignore_errors=True)


if __name__ == "__main__":
    for ev in run(sys.argv[1], sys.argv[2] if len(sys.argv) > 2 else "oracle"):
        print(json.dumps(ev) if ev["type"] == "result" else ev.get("msg", ev))
