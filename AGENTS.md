# AGENTS.md — HarborForge (Innodata AI Hackathon Track 1)

## Hard Constraints
- Target repository: `https://github.com/pallets/click` pinned to a verified stable release commit (40-char SHA).
- Harbor CLI version: `harbor==0.25.*` executed against local Docker.
- Task type: NEW feature development or behavioral extensions ONLY. Bug fixes are forbidden.
- Every task must start from an unmodified checkout at `base_commit` where all existing `pytest` tests pass.
- Security scope: No exploits, no external network calls in tests, no real credentials.
- Pipe verbose `docker build`, `pytest`, and `harbor run` outputs through `rtk` (or capture to log files and inspect tail/summary only) to preserve token budget.

## Mandatory Harbor v0.25.x Task Package Layout
Each generated task under `output_tasks/<task_slug>/` MUST contain:
1. `task.toml`:
   - `version = "1.0"`
   - `[metadata]` with `repo = "pallets/click"`, `base_commit = "<40-char-sha>"`, `license = "BSD-3-Clause"`, `subsystem`, `difficulty`, `category = "feature-development"`, `tags`
   - `[verifier]` `timeout_sec = 300.0`
   - `[agent]` `timeout_sec = 600.0`
   - `[environment]` `build_timeout_sec = 600.0`, `cpus = 2`, `memory_mb = 2048`, `storage_mb = 4096`
2. `instruction.md`: Complete, self-contained behavioral requirement spec. ONLY file visible to evaluated agents. Must NOT mention patch files, hidden tests, or solution implementation hints.
3. `environment/Dockerfile`: Based on `python:3.12-slim` (has bash, timeout, tar, gzip, find). Clones `pallets/click` (or copies local bundle), checks out `base_commit`, installs `pip install --no-cache-dir -e . pytest`. `WORKDIR /app`.
4. `solution/patch.diff` and executable `solution/solve.sh`: `solve.sh` runs `git apply /solution/patch.diff` inside `/app` and exits non-zero on failure.
5. `tests/`:
   - `test_feature_<slug>.py`: New pytest tests covering core behavior + edge cases.
   - `fail_to_pass.json`: JSON array of pytest node IDs for the new feature tests.
   - `pass_to_pass.json`: JSON array of existing Click pytest node IDs (regression suite).
   - `test.sh` (executable): Copies `test_feature_<slug>.py` into `/app/tests/`, runs P2P and F2P pytest suites, computes exact reward:
     - If ANY P2P test fails -> `0.0`
     - Else if ALL F2P tests pass -> `1.0`
     - Else -> `passed_f2p / total_f2p` (formatted to 4 decimals)
     Writes numeric reward to `/logs/verifier/reward.txt` (creating `/logs/verifier` first).

## Validation Commands
- Baseline (`nop`): `harbor run -p <task_dir> -a nop -k 1 -o <out_dir> --no-delete -y` -> MUST produce reward `0.0`
- Oracle (`oracle`): `harbor run -p <task_dir> -a oracle -k 1 -o <out_dir> --no-delete -y` -> MUST produce reward `1.0`