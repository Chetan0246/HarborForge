#!/usr/bin/env python3
"""Offline subset of `git apply` used by the oracle solve script."""

from __future__ import annotations

import os
import sys
from pathlib import Path


def _patch_path(raw: str) -> str | None:
    value = raw.rstrip("\n").split("\t", 1)[0]
    if value == "/dev/null":
        return None
    if value.startswith(("a/", "b/")):
        value = value[2:]
    target = Path(value)
    if target.is_absolute() or ".." in target.parts:
        raise ValueError(f"unsafe patch path: {value}")
    return str(target)


def _apply_file(patch: list[str], index: int) -> int:
    old_path: str | None = None
    new_path: str | None = None
    while index < len(patch):
        line = patch[index]
        if line.startswith("--- "):
            old_path = _patch_path(line[4:])
        elif line.startswith("+++ "):
            new_path = _patch_path(line[4:])
        elif line.startswith("@@"):
            break
        elif line.startswith("diff --git "):
            break
        index += 1
    if new_path is None:
        raise ValueError("patch file has no target path")

    target = Path(new_path)
    original = target.read_text() if target.exists() else ""
    old_lines = original.splitlines(keepends=True)
    output: list[str] = []
    cursor = 0
    while index < len(patch) and patch[index].startswith("@@"):
        header = patch[index]
        try:
            old_range = header.split(" ")[1][1:]
            old_start = int(old_range.split(",", 1)[0])
        except (IndexError, ValueError) as exc:
            raise ValueError(f"invalid hunk header: {header.rstrip()}") from exc
        start = max(old_start - 1, 0)
        if start < cursor or start > len(old_lines):
            raise ValueError(f"invalid hunk position: {header.rstrip()}")
        output.extend(old_lines[cursor:start])
        cursor = start
        index += 1
        while index < len(patch) and not patch[index].startswith(("@@", "diff --git ")):
            line = patch[index]
            if line.startswith("\\ No newline"):
                index += 1
                continue
            marker = line[:1]
            content = line[1:]
            if marker == " ":
                if cursor >= len(old_lines) or old_lines[cursor].rstrip("\n") != content.rstrip("\n"):
                    raise ValueError(f"patch context mismatch in {new_path}")
                output.append(old_lines[cursor])
                cursor += 1
            elif marker == "-":
                if cursor >= len(old_lines) or old_lines[cursor].rstrip("\n") != content.rstrip("\n"):
                    raise ValueError(f"patch removal mismatch in {new_path}")
                cursor += 1
            elif marker == "+":
                output.append(content)
            else:
                raise ValueError(f"invalid patch line in {new_path}: {line.rstrip()}")
            index += 1
    output.extend(old_lines[cursor:])
    if old_path is None and target.exists():
        raise ValueError(f"refusing to overwrite {new_path}")
    if new_path == "/dev/null":
        return index
    target.parent.mkdir(parents=True, exist_ok=True)
    target.write_text("".join(output))
    return index


def main(argv: list[str]) -> int:
    if len(argv) != 3 or argv[1] != "apply":
        print("usage: git apply PATCH", file=sys.stderr)
        return 2
    patch_lines = Path(argv[2]).read_text().splitlines(keepends=True)
    index = 0
    while index < len(patch_lines):
        if patch_lines[index].startswith("diff --git "):
            index = _apply_file(patch_lines, index + 1)
        else:
            index += 1
    return 0


if __name__ == "__main__":
    try:
        raise SystemExit(main(sys.argv))
    except Exception as exc:  # noqa: BLE001
        print(f"git apply failed: {exc}", file=sys.stderr)
        raise SystemExit(1)
