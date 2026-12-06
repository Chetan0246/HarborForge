#!/usr/bin/env bash
set -euo pipefail

ROOT="$(cd "$(dirname "$0")/.." && pwd)"
cd "$ROOT"
PYTHON="${PYTHON:-$ROOT/.venv/bin/python}"
BASE_PYTHON="${BASE_PYTHON:-python3.12}"

mkdir -p .cache .logs artifacts output_tasks docs

if ! ls .cache/wheelhouse/pytest-*.whl .cache/wheelhouse/setuptools-*.whl \
    .cache/wheelhouse/wheel-*.whl .cache/wheelhouse/flit_core-*.whl >/dev/null 2>&1; then
  "$PYTHON" -m pip download --disable-pip-version-check --only-binary=:all: \
    --dest .cache/wheelhouse pytest setuptools wheel flit_core > .logs/wheel-download.log 2>&1
fi

"$PYTHON" - <<PY
from pathlib import Path
from harborforge.cartographer import (
    build_survey,
    ensure_baseline_venv,
    ensure_checkout,
    run_baseline,
)
repo = ensure_checkout(Path(".cache/click_repo"))
python = ensure_baseline_venv(
    repo, Path(".cache/click_venv312"), base_python="$BASE_PYTHON"
)
baseline = run_baseline(python, repo, Path(".logs/baseline-pytest-312.log"))
if not baseline["passed"]:
    raise SystemExit("baseline Click test suite failed")
Path(".cache/pass_to_pass.json").write_text(
    __import__("json").dumps(baseline["node_ids"], indent=2) + "\\n"
)
survey = build_survey(repo, baseline["node_ids"], baseline)
Path(".cache/cartography.json").write_text(
    __import__("json").dumps(survey, indent=2) + "\\n"
)
PY

"$PYTHON" -m harborforge.cli generate --count 5 --output output_tasks/ \
  ${OFFLINE_FIXTURE:+--offline-fixture} > .logs/generate-five.log 2>&1
"$PYTHON" -m harborforge.cli report > .logs/report.json
"$PYTHON" scripts/audit_tasks.py > .logs/audit.json
echo "HarborForge reproduction complete. See docs/VALIDATION.md and docs/AUDIT.md."
