#!/usr/bin/env python3
"""Grade pytest JUnit reports using the exact HarborForge reward formula."""

from __future__ import annotations

import json
import os
import sys
import xml.etree.ElementTree as ET
from pathlib import Path

TESTS = Path("/tests")
LOGS = Path("/logs/verifier")
P2P_XML = Path("/tmp/p2p.xml")
F2P_XML = Path("/tmp/f2p.xml")


def _write_reward(value: float, diagnostics: dict[str, object]) -> None:
    LOGS.mkdir(parents=True, exist_ok=True)
    temp = LOGS / "reward.txt.tmp"
    temp.write_text(f"{value:.4f}\n")
    os.replace(temp, LOGS / "reward.txt")
    diagnostic_temp = LOGS / "grade.json.tmp"
    diagnostic_temp.write_text(json.dumps(diagnostics, indent=2, sort_keys=True) + "\n")
    os.replace(diagnostic_temp, LOGS / "grade.json")


def _manifest(name: str) -> list[str]:
    try:
        value = json.loads((TESTS / name).read_text())
    except (OSError, ValueError):
        return []
    if not isinstance(value, list) or not all(isinstance(item, str) for item in value):
        return []
    return value


def _report(path: Path, expected: int, exit_code: int) -> dict[str, object]:
    if not path.exists():
        return {
            "ok": False,
            "collection_ok": False,
            "exit_code": exit_code,
            "expected": expected,
            "seen": 0,
            "passed": 0,
            "failed": 0,
            "skipped": 0,
            "error": "missing JUnit XML",
        }
    try:
        root = ET.parse(path).getroot()
    except ET.ParseError as exc:
        return {
            "ok": False,
            "collection_ok": False,
            "exit_code": exit_code,
            "expected": expected,
            "seen": 0,
            "passed": 0,
            "failed": 0,
            "skipped": 0,
            "error": f"invalid JUnit XML: {exc}",
        }

    cases = list(root.iter("testcase"))
    failed = sum(1 for case in cases if case.find("failure") is not None or case.find("error") is not None)
    skipped = sum(1 for case in cases if case.find("skipped") is not None)
    passed = len(cases) - failed - skipped
    collection_ok = len(cases) == expected and exit_code in (0, 1)
    return {
        "ok": collection_ok and failed == 0 and exit_code == 0,
        "collection_ok": collection_ok,
        "exit_code": exit_code,
        "expected": expected,
        "seen": len(cases),
        "passed": passed,
        "failed": failed,
        "skipped": skipped,
        "error": None,
    }


def main() -> int:
    p2p = _manifest("pass_to_pass.json")
    f2p = _manifest("fail_to_pass.json")
    p2p_exit = int(Path("/tmp/p2p.exit").read_text()) if Path("/tmp/p2p.exit").exists() else 2
    f2p_exit = int(Path("/tmp/f2p.exit").read_text()) if Path("/tmp/f2p.exit").exists() else 2
    p2p_report = _report(P2P_XML, len(p2p), p2p_exit)
    f2p_report = _report(F2P_XML, len(f2p), f2p_exit)

    if not p2p_report["ok"]:
        reward = 0.0
    elif f2p_report["collection_ok"] and f2p_report["passed"] == len(f2p):
        reward = 1.0
    elif f2p_report["collection_ok"] and len(f2p) > 0:
        reward = f2p_report["passed"] / len(f2p)
    else:
        reward = 0.0

    diagnostics = {
        "reward": reward,
        "p2p_ok": bool(p2p_report["ok"]),
        "p2p": p2p_report,
        "f2p_collection_ok": bool(f2p_report["collection_ok"]),
        "f2p": f2p_report,
    }
    _write_reward(reward, diagnostics)
    return 0


if __name__ == "__main__":
    try:
        raise SystemExit(main())
    except Exception as exc:  # noqa: BLE001 - the verifier must always emit a reward
        LOGS.mkdir(parents=True, exist_ok=True)
        (LOGS / "reward.txt").write_text("0.0000\n")
        (LOGS / "grade.json").write_text(json.dumps({"reward": 0.0, "error": repr(exc)}, indent=2) + "\n")
        print(f"grader error: {exc}", file=sys.stderr)
        raise SystemExit(0) from None
