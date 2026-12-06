# HarborForge technical explanation

## 1. What the factory produces

HarborForge converts a pinned Click checkout into standalone Harbor task
packages. Every package contains the behavioral instruction visible to an
agent, a self-contained Docker environment, a reference patch and solve script,
independent feature tests, a regression manifest, and deterministic grading.

The implementation is split into:

| Module | Responsibility |
|---|---|
| `cartographer.py` | Pin/clean Click, collect baseline node IDs, analyze public symbols, signatures, docstrings, tests, and recent history for five slots. |
| `llm_client.py` | OpenCode Go/OpenAI-compatible JSON calls with retry-on-parse-error and token/cost telemetry. Static role prompts remain byte-identical across calls. |
| `generator.py` | Two-stage live feature design and reference building inside detached git worktrees; feature-test execution and source-only diff extraction. |
| `tests/fixtures/reference_features.py` | Deterministic fixtures used only by unit tests and `--offline-fixture` CI runs. |
| `packager.py` | Emit the exact Harbor layout, validate the installed `TaskConfig`, pin a deterministic source archive, wheelhouse, and offline shims. |
| `validator.py` | Static contract checks, real Harbor nop/oracle runs, mutant orchestration, and bounded repair feedback. |
| `mutator.py` | Parse changed Python hunks, select AST mutation sites in newly added code, synthesize three patch variants, and evaluate kill status. |
| `sandbox.py` | Run untrusted generated tests with bubblewrap: no network, temporary HOME, read-only host. |
| `ledger.py` | SQLite run/task/attempt/mutation/LLM telemetry plus Markdown/JSON report export. |
| `cli.py` | `generate`, `validate`, `mutate`, `report`, and `survey`. |

## 2. Pinned checkout and subsystem variation

The cartographer pins Click `8.5.1` at
`cf19179e8e2fd54c601378cec9e0d21bb12b6fb1`. It runs the unmodified suite in a
dedicated Python 3.12 environment and records every collected node ID as the
full regression pool. Every task carries all **2,459** baseline nodes in
`pass_to_pass`, and every oracle patch also runs the full 2,434-test upstream
suite. The five orthogonal slots are:

| Slot | Primary source | Feature family |
|---|---|---|
| `param_types` | `src/click/types.py` | A public duration parameter type. |
| `command_routing` | `src/click/core.py` | Group subcommand aliases. |
| `option_parsing` | `src/click/decorators.py` | Repeatable `KEY=VALUE` options. |
| `help_formatting` | `src/click/formatting.py` | Bullet-list rendering for `HelpFormatter`. |
| `shell_completion` | `src/click/shell_completion.py` | Completion-class registry snapshots. |

Each feature is additive, public where appropriate, offline, and absent from the
pinned upstream source. The instruction files describe behavior and edge cases,
not implementation mechanics. No instruction mentions patches, solve scripts,
hidden tests, or line numbers.

## 3. Generation and packaging

The live path uses two static system prompts:

1. **Feature Architect** chooses one feature and returns a strict JSON object
   containing the slug, instruction, target files, and acceptance criteria.
2. **Reference Builder** returns a unified source patch and one complete pytest
   module. The builder writes only inside an isolated `git worktree`; the final
   source diff is extracted with `git diff`.

When `HARBORFORGE_MODEL` selects `opencode-go/*`, generation uses the system's
authenticated OpenCode v2 API through `opencode run --format json`. Streamed text
parts are merged, step-finish usage is recorded, and malformed JSON is retried.
If generated tests fail in the reference worktree, the failure is fed back to the
model for up to three in-worktree repairs before packaging. Any
OpenAI-compatible HTTP endpoint remains supported through the alternate client.
Generated tests and patches are executed inside a bubblewrap sandbox with no
network, a temporary HOME, and read-only access to the host outside the
worktree.

Offline fixtures use the same worktree/diff/package pipeline but are enabled
only by `--offline-fixture`; they are never the default.

The generated Docker environment does not depend on the factory checkout:

- `click-8.5.1.tar.gz` is a deterministic archive of the pinned commit.
- `wheelhouse/` contains the exact pytest/build wheels installed with
  `--no-index`.
- `git` is a small offline subset implementing the `git apply PATCH` command
  used by the mandated `solve.sh`.
- `less` is a pager shim required by Click's existing pager tests in a slim
  image.

The Docker build succeeds with `--network=none`; all tasks share identical
environment layers and therefore reuse Docker cache safely.

## 4. Deterministic grading

`tests/test.sh` starts by writing `0.0000` to `/logs/verifier/reward.txt`, so a
syntax error, import error, missing API, or helper crash cannot produce a null
reward. It then runs two explicit pytest selections:

```text
pass_to_pass.json -> /tmp/p2p.xml
fail_to_pass.json -> /tmp/f2p.xml
```

`grade.py` checks testcase counts, failures, errors, skips, and collection
success. P2P failure forces `0.0`; complete success forces `1.0`; otherwise the
exact fraction of passed feature tests is written. The verifier runs with no
network access.

## 5. Mutation testing design

The mutator parses the unified diff to identify newly added Python line ranges,
then parses the patched AST. It prioritizes semantic sites in added code:

- comparison operators (`==`, `is`, `in`, `<`, ...),
- boolean operators (`and` and `or`),
- branch tests and returns as fallbacks,
- constant mutations as last resort.

Each mutant is a complete task copy with its `solution/patch.diff` replaced.
Harbor runs the oracle on that copy. A mutant is recorded as killed only when
the verifier completed, P2P stayed healthy, F2P collected, and reward was below
`1.0`. Mutation selection favors distinct AST node coordinates so three mutants
exercise independent decisions in the new feature rather than three copies of
one change. Application failures are skipped so a valid candidate cannot abort
the set.

For compact execution, nop, oracle, and all three mutants run in one
five-worker wave. The full 2,459-node regression suite is still used in every
task. All five final live tasks were generated through the OpenCode API; the
recorded table below is sourced from `factory_ledger.db`.

## 6. Observed failure modes and repairs

| Failure | Evidence | Resolution |
|---|---|---|
| Docker build stalled with network isolation | Harbor and manual builds stuck while pip needed an index | Bundled a deterministic wheelhouse and installed with `--no-index`. |
| Full baseline failed 24 pager tests | `less` missing in `python:3.12-slim` | Added a minimal pager shim; baseline returned to 2434 passed. |
| Added `math` import broke Click's light-import test | `test_light_imports` failed after the first duration implementation | Removed the import and relied on `timedelta` overflow handling. |
| Early mutants regressed existing behavior | Mutations in shared routing/default paths broke P2P | Prioritized compare/boolop sites in newly added logic and distinct columns. |
| OpenCode live builder first attempt had test failures and malformed diff headers | Live smoke failed in `ByteSize` tests and a later patch omitted hunk headers | Added up to three builder-level repairs for both test failures and patch-application errors. |
| Local direct model proxy unavailable | `127.0.0.1:8080` connection refused | Added the authenticated OpenCode v2/CLI transport; deterministic fixtures remain CI-only. |

## 7. Ledger and reports

`factory_ledger.db` stores runs, task status, every Harbor attempt, mutation
results, baseline checks, and exact LLM usage. Across the recorded OpenCode
runs:

| Metric | Value |
|---|---:|
| LLM calls | 39 |
| Prompt tokens | 606,001 |
| Completion tokens | 42,831 |
| Total tokens | 1,257,942 |
| Recorded cost | $0.00 |
| Total latency | 6,096,999 ms |

DeepSeek V4.1 Flash made 32 calls; GLM-5.3 made 7 calls. `harborforge report`
writes the latest validated task matrix and the full attempt history, including
rejected or aborted runs.

## 8. Harbor lint advisories

Harbor's full lint reports two expected advisories per task:

- `unpinned-python-dependency` sees the pip command rather than the exact
  bundled wheel filenames.
- `shared-verifier` is intentional: the verifier must inspect the source tree
  modified by the oracle or evaluated agent. A separate fresh container would
  grade the unmodified base and make the oracle reward meaningless.

The factory's required static lint selection (`invalid-task-config`,
`unknown-config-field`, `invalid-task-files`) passes for all five packages.

