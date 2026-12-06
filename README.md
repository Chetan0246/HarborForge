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
| Generation provider | **OpenCode Go API**, primary `opencode-go/deepseek-v4.1-flash`, fallback `opencode-go/glm-5.3` |
| Harbor-compatible agent interface | **Pi** (Harbor agent; validation runs use Harbor `nop` and `oracle`) |
| Task execution contract | **Harbor v0.25.x**, local Docker |
| Alternate live LLM provider | Any OpenAI-compatible endpoint through `OPENAI_BASE_URL`, `OPENAI_API_KEY`, `HARBORFORGE_MODEL` |
| CI-only fallback | `tests/fixtures/reference_features.py`, enabled only by `--offline-fixture` |

HarborForge selects the authenticated OpenCode API when
`HARBORFORGE_MODEL` starts with `opencode-go/`, or when
`HARBORFORGE_PROVIDER=opencode` is set. The OpenCode transport invokes the
system’s authenticated v2 API through `opencode run --format json`, parses the
streamed events, sends prompts over stdin, and repairs failing tests and patches
inside an isolated worktree. The OpenAI-compatible HTTP transport remains
available for other providers.

The checked-in five-task matrix was generated live through the OpenCode API.
The recorded run made **39 model calls**, used **606,001 prompt tokens**,
**42,831 completion tokens**, **1,257,942 total tokens**, **6,096,999 ms total
latency**, and **$0.00** recorded provider cost. The deterministic fixtures are
kept only for CI packager/validator smoke tests.

## Setup

```bash
git clone <this-repository> harborforge
cd harborforge
python3.12 -m venv .venv
. .venv/bin/activate
pip install -e .
# Needed once by the self-contained task environments:
pip download --only-binary=:all: --dest .cache/wheelhouse \
  pytest setuptools wheel flit_core
```

Live generation also requires the authenticated `opencode` CLI. Set
`HARBORFORGE_PROVIDER=openai` with `OPENAI_BASE_URL`, `OPENAI_API_KEY`, and
`HARBORFORGE_MODEL` to use the HTTP transport instead.

The bootstrap also needs the pinned Click checkout and the baseline node pool.
`scripts/reproduce.sh` creates both automatically with
`.cache/click_venv312` and writes `.cache/pass_to_pass.json` and
`.cache/cartography.json`.

## One-command reproduction

```bash
BASE_PYTHON=python3.12 ./scripts/reproduce.sh
```

For CI without a model endpoint:

```bash
OFFLINE_FIXTURE=1 BASE_PYTHON=python3.12 ./scripts/reproduce.sh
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
| `param_types` | `duration-param-type` |
| `command_routing` | `group-subcommand-aliases` |
| `option_parsing` | `key-value-option` |
| `help_formatting` | `helpformatter-bullet-list` |
| `shell_completion` | `completion-class-registry-snapshot` |

All five have `nop = 0.0`, `oracle = 1.0`, and `3/3` AST mutants killed in real
Harbor/Docker validation. Every oracle patch also passed the full upstream
baseline: **2,434 passed, 24 skipped, 1 xfailed**, with **2,459 total nodes**.
All tasks carry the full 2,459-node `pass_to_pass` suite. See
[`docs/VALIDATION.md`](docs/VALIDATION.md) and [`docs/AUDIT.md`](docs/AUDIT.md).

## Presentation

- [HarborForge 10-slide deck](docs/HarborForge_10_Slides.pptx)
- [Exported PDF, 10 pages, 322 KB](docs/HarborForge_10_Slides.pdf)
- Rebuild with `python scripts/build_deck.py` and LibreOffice.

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
