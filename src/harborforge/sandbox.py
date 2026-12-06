"""Run untrusted generated tests without network or access to user files."""

from __future__ import annotations

import os
import shutil
import subprocess
from pathlib import Path


def run_pytest(
    worktree: Path,
    python: Path,
    args: list[str],
    *,
    timeout: int = 180,
    tmp_dir: Path | None = None,
) -> subprocess.CompletedProcess[str]:
    root = Path(__file__).resolve().parents[2]
    worktree = worktree.resolve()
    python = python.absolute()
    bwrap = shutil.which("bwrap")
    if bwrap is None:
        raise RuntimeError("bubblewrap is required to run generated tests safely")
    command = [
        bwrap,
        "--unshare-all",
        "--die-with-parent",
        "--new-session",
        "--ro-bind",
        "/usr",
        "/usr",
        "--ro-bind",
        "/lib",
        "/lib",
    ]
    if Path("/lib64").exists():
        command += ["--ro-bind", "/lib64", "/lib64"]
    command += [
        "--ro-bind",
        "/bin",
        "/bin",
        "--ro-bind",
        "/etc",
        "/etc",
    ]
    local_prefix = Path.home() / ".local"
    if local_prefix.exists():
        command += ["--ro-bind", str(local_prefix), str(local_prefix)]
    command += [
        "--ro-bind",
        str(root),
        str(root),
        "--bind",
        str(worktree),
        str(worktree),
        "--proc",
        "/proc",
        "--dev",
        "/dev",
    ]
    if tmp_dir is None:
        command += ["--tmpfs", "/tmp"]
    else:
        command += [
            "--tmpfs",
            "/tmp",
            "--bind",
            str(tmp_dir),
            str(tmp_dir),
        ]
    command += [
        "--chdir",
        str(worktree),
        "--clearenv",
        "--setenv",
        "HOME",
        "/tmp",
        "--setenv",
        "PATH",
        "/usr/local/bin:/usr/bin:/bin",
        "--setenv",
        "PYTHONPATH",
        str(worktree / "src"),
        "--setenv",
        "PYTHONNOUSERSITE",
        "1",
        str(python),
        "-m",
        "pytest",
        *args,
    ]
    return subprocess.run(
        command,
        text=True,
        stdout=subprocess.PIPE,
        stderr=subprocess.STDOUT,
        check=False,
        timeout=timeout,
        env={"PATH": os.environ.get("PATH", "/usr/bin:/bin")},
    )
