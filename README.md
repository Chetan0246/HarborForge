# HarborForge

Repeatable feature-task factory for `pallets/click`, pinned to Click `8.5.1`
(`cf19179e8e2fd54c601378cec9e0d21bb12b6fb1`) and Harbor `0.25.*`.

## Commands

```bash
pip install -e .
harborforge generate --count 1 --slot param_types
harborforge validate output_tasks/<task>
harborforge mutate output_tasks/<task>
harborforge report
```

`generate` requires `OPENAI_BASE_URL`, `OPENAI_API_KEY`, and
`HARBORFORGE_MODEL` for live LLM generation. Without a model, it uses the
explicit offline `param_types` reference builder for reproducible smoke checks.

Generated environments are offline: each task contains a deterministic Click
source archive, Python wheels, and minimal `git apply`/pager shims. Prepare the
wheelhouse once with:

```bash
python -m pip download --only-binary=:all: --dest .cache/wheelhouse \
  pytest setuptools wheel flit_core
```

Validation runs the real Harbor nop and oracle commands, then kills three AST
mutants. Results are stored in `factory_ledger.db`; `harborforge report` exports
`docs/VALIDATION.md` and `docs/metrics.json`.
