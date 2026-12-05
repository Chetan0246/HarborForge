# HarborForge

HarborForge is a reproducible feature-task factory for
[`pallets/click`](https://github.com/pallets/click), targeting Harbor `0.25.*`
and the Innodata AI Hackathon Track 1 rubric. Every task starts from one pinned,
tested commit and ships a standalone offline environment.

## Pinned inputs

- Click `8.5.1` — `cf19179e8e2fd54c601378cec9e0d21bb12b6fb1`
- Harbor `0.25.0`
- Python `3.12` in generated environments
- Baseline: `2434 passed, 24 skipped, 1 xfailed`

## Declared models and tools

| Role | Declared tool/model |
|---|---|
| Factory authoring / orchestration | **OpenCode** with **DeepSeek V4.1 Flash 1017** |
| Generation provider | **OpenCode Go API**, model `opencode-go/deepseek-v4.1-flash` |
| Harbor-compatible agent interface | **Pi** (Harbor agent; validation runs use Harbor `nop` and `oracle`) |
| Task execution contract | **Harbor v0.25.x**, local Docker |
| Alternate live LLM provider | Any OpenAI-compatible endpoint through `OPENAI_BASE_URL`, `OPENAI_API_KEY`, `HARBORFORGE_MODEL` |
| Reproducible fallback | HarborForge deterministic reference builders for all five subsystems |

HarborForge selects the authenticated OpenCode API when
`HARBORFORGE_MODEL` starts with `opencode-go/`, or when
`HARBORFORGE_PROVIDER=opencode` is set. The OpenCode transport invokes the
system’s authenticated v2 API through `opencode run --format json`, parses the
streamed events, and applies builder-level repair when generated tests or
patches fail. The OpenAI-compatible HTTP transport remains available for other
providers.

The checked-in five-task matrix uses the deterministic reference builders so it
can be reproduced in minutes without a model. A live OpenCode API smoke task was
generated and tested successfully with `opencode-go/deepseek-v4.1-flash`; the
full five-task live run was stopped after its first task because model latency
made the requested compact runtime impossible.

## Setup

```bash
git clone <this-repository> harborforge
cd harborforge
python3.12 -m venv .venv
. .venv/bin/activate
pip install -e .
# Needed once by the deterministic offline Docker environment:
pip download --only-binary=:all: --dest .cache/wheelhouse \
  pytest setuptools wheel flit_core
```

The bootstrap also needs the pinned Click checkout and the baseline node pool.
`scripts/reproduce.sh` creates both automatically with
`.cache/click_venv312` and writes `.cache/pass_to_pass.json` and
`.cache/cartography.json`.

## One-command reproduction

```bash
BASE_PYTHON=python3.12 ./scripts/reproduce.sh
```

The script performs the complete pipeline:

1. Downloads the pinned wheelhouse when missing.
2. Checks out Click at the exact 40-character commit.
3. Runs the clean baseline suite and records all regression node IDs.
4. Builds the AST cartography for the five orthogonal subsystems.
5. Runs `harborforge generate --count 5 --output output_tasks/`.
6. Runs real Harbor `nop`, `oracle`, and three AST-mutant checks per task.
7. Exports `docs/VALIDATION.md`, `docs/metrics.json`, and `docs/AUDIT.md`.

Useful individual commands:

```bash
harborforge generate --count 5 --output output_tasks/
harborforge validate output_tasks/<task>
harborforge mutate output_tasks/<task>
harborforge report
python scripts/audit_tasks.py
```

## Current validated set

| Subsystem | Task |
|---|---|
| `param_types` | `duration-parameter-type` |
| `command_routing` | `case-insensitive-command-routing` |
| `option_parsing` | `mutually-exclusive-option-groups` |
| `help_formatting` | `plain-text-table-formatting` |
| `shell_completion` | `ranked-shell-completions` |

All five have `nop = 0.0`, `oracle = 1.0`, and `3/3` AST mutants killed in real
Harbor/Docker validation. The compact suite generates, packages, and validates
all five in **171 seconds** (about 34 seconds per task). See
[`docs/VALIDATION.md`](docs/VALIDATION.md) and [`docs/AUDIT.md`](docs/AUDIT.md).

## Task layout

```text
output_tasks/<slug>/
├── task.toml
├── instruction.md
├── environment/
│   ├── Dockerfile
│   ├── click-8.5.1.tar.gz
│   ├── wheelhouse/
│   ├── git                 # offline `git apply` shim used by solve.sh
│   └── less                # pager shim for Click's pager tests
├── solution/
│   ├── patch.diff
│   └── solve.sh
└── tests/
    ├── test_feature_<slug>.py
    ├── fail_to_pass.json
    ├── pass_to_pass.json
    ├── grade.py
    └── test.sh
```

## Reward contract

`tests/test.sh` always writes an initial `0.0000` reward, runs the regression
and feature JUnit suites, then invokes `tests/grade.py`. Rewards are:

```text
ANY P2P failure              -> 0.0
all F2P and P2P pass         -> 1.0
otherwise                    -> passed_f2p / total_f2p
```

The verifier is offline (`network_mode = "no-network"`), the test scripts use no
credentials, and the solution patch is restricted to `src/click/`.

See [`docs/TECHNICAL_EXPLANATION.md`](docs/TECHNICAL_EXPLANATION.md) for the
architecture and mutation design, and [`docs/VALIDATION.md`](docs/VALIDATION.md)
for the observed matrix.
