# HarborForge implementation plan

1. Pin `pallets/click` at `8.5.1` (`cf19179e8e2fd54c601378cec9e0d21bb12b6fb1`),
   prove the clean pytest suite passes, and build the deterministic AST cartographer.
2. Generate and package one feature task per orthogonal subsystem through an
   OpenAI-compatible structured-output client and an isolated git worktree.
3. Validate with real Harbor nop/oracle runs, kill three AST mutants, repair at
   most twice, and record every attempt in SQLite.
4. Expose the CLI and prove one task end-to-end in Docker before reporting.
