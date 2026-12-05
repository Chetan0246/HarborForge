# Add a reusable duration parameter type

Click should provide a built-in parameter type for command-line durations.

Add a public `DurationType` class and a shared `DURATION` instance, both exported
from the top-level `click` package. A duration is returned as a
`datetime.timedelta`.

The textual format is one or more non-negative numeric segments followed by a
unit. Supported units, case-insensitively, are:

- milliseconds: `ms`, `millisecond`, `milliseconds`
- seconds: `s`, `sec`, `secs`, `second`, `seconds`
- minutes: `m`, `min`, `mins`, `minute`, `minutes`
- hours: `h`, `hr`, `hrs`, `hour`, `hours`
- days: `d`, `day`, `days`
- weeks: `w`, `wk`, `wks`, `week`, `weeks`

Segments may be adjacent or separated by whitespace, may appear in any order,
and may use fractional values. A single leading `+` or `-` applies to the whole
duration. For example, `1h30m`, `2 days 3hrs`, `1.5h`, and `-30m` are valid.
`0s` is valid.

`DurationType.convert` must pass through existing `timedelta` values and return
`None` when called with `None`. Empty strings, bare numbers without a unit,
unknown units, non-finite values, and values that overflow `timedelta` must raise
`click.BadParameter`.

The type's `name` is `duration`, its help metavar is `[DURATION]`, and its
`to_info_dict()` reports `param_type` `DurationType` and `name` `duration`. The type
must work with `click.option`, `click.argument`, prompts, and existing commands.
