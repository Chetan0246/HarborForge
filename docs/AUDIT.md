# HarborForge rubric audit

- Overall: **PASS**
- Task packages: 5
- Subsystems: command_routing, help_formatting, option_parsing, param_types, shell_completion

## Structural, leakage, and security

| Task | Subsystem | Result | Tests | F2P | P2P | Issues |
|---|---|---|---|---|---|---|
| completion-class-registry-snapshot | shell_completion | PASS | 11 | 11 | 2459 | none |
| duration-param-type | param_types | PASS | 11 | 27 | 2459 | none |
| group-subcommand-aliases | command_routing | PASS | 15 | 15 | 2459 | none |
| helpformatter-bullet-list | help_formatting | PASS | 12 | 12 | 2459 | none |
| key-value-option | option_parsing | PASS | 13 | 13 | 2459 | none |

## Validation matrix

| Task | Status | Nop | Oracle | Mutants killed |
|---|---|---|---|---|
| group-subcommand-aliases | validated | 0.0 | 1.0 | 3/3 |
| helpformatter-bullet-list | validated | 0.0 | 1.0 | 3/3 |
| key-value-option | validated | 0.0 | 1.0 | 3/3 |
| duration-param-type | validated | 0.0 | 1.0 | 3/3 |
| completion-class-registry-snapshot | validated | 0.0 | 1.0 | 3/3 |

## Historical failed/rejected attempts

- `duration-parameter-type` in run `31e3dd0d-5c57-46fc-8ab5-21e9957e7254`: rejected
- `case-insensitive-command-routing` in run `e834e1e8-5c56-47da-b774-1cdfa4c4926c`: rejected
- `ranked-shell-completions` in run `e834e1e8-5c56-47da-b774-1cdfa4c4926c`: generated
- `add-verbose-option-decorator` in run `3ff56c8f-6157-4d3b-9263-807191560536`: rejected
- `list-completion-shells` in run `3ff56c8f-6157-4d3b-9263-807191560536`: rejected
- `commandcollection-command-source` in run `2463efb4-3a39-4b08-9e93-046dce5ee277`: rejected
- `long-option-abbreviation` in run `179b53b8-9feb-4e71-ab15-fd6b0f7ae386`: rejected
- `duration-parameter-type` in run `ab267d5a-0153-427f-8b06-c524f2241240`: rejected
- `duration-parameter-type` in run `2143f157-a588-4021-b4ef-0b07b107ee13`: rejected
- `duration-parameter-type` in run `8acc71f6-fff1-413c-b026-283b15446472`: rejected

## Live LLM telemetry

- Calls: 39
- Prompt tokens: 606001
- Completion tokens: 42831
- Total tokens: 1257942
- Cost USD: 0.0
- Latency ms: 6096999
