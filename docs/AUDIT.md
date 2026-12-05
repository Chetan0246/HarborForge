# HarborForge rubric audit

- Overall: **PASS**
- Task packages: 5
- Subsystems: command_routing, help_formatting, option_parsing, param_types, shell_completion

## Structural, leakage, and security

| Task | Subsystem | Result | Tests | F2P | P2P | Issues |
|---|---|---|---|---|---|---|
| case-insensitive-command-routing | command_routing | PASS | 9 | 9 | 2459 | none |
| duration-parameter-type | param_types | PASS | 14 | 18 | 2459 | none |
| mutually-exclusive-option-groups | option_parsing | PASS | 9 | 9 | 2459 | none |
| plain-text-table-formatting | help_formatting | PASS | 10 | 10 | 2459 | none |
| ranked-shell-completions | shell_completion | PASS | 10 | 10 | 2459 | none |

## Validation matrix

| Task | Status | Nop | Oracle | Mutants killed |
|---|---|---|---|---|
| case-insensitive-command-routing | validated | 0.0 | 1.0 | 3/3 |
| plain-text-table-formatting | validated | 0.0 | 1.0 | 3/3 |
| mutually-exclusive-option-groups | validated | 0.0 | 1.0 | 3/3 |
| duration-parameter-type | validated | 0.0 | 1.0 | 3/3 |
| ranked-shell-completions | validated | 0.0 | 1.0 | 3/3 |

## Historical failed/rejected attempts

- `duration-parameter-type` in run `31e3dd0d-5c57-46fc-8ab5-21e9957e7254`: rejected
- `case-insensitive-command-routing` in run `e834e1e8-5c56-47da-b774-1cdfa4c4926c`: rejected
- `ranked-shell-completions` in run `e834e1e8-5c56-47da-b774-1cdfa4c4926c`: generated
