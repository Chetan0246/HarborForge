# Add a human-readable `Duration` parameter type

Click supports dates and times but has no built-in way to accept a duration such as `1h30m`. Add a new public parameter type, `click.Duration`, that converts a human-readable duration string into a `datetime.timedelta`.

## Public API

- `from click import Duration` must work.
- `Duration()` takes no constructor arguments and can be used as the `type=` of a `click.argument` or `click.option`.
- `Duration` must behave like a normal `click.ParamType` and must not add any third-party dependencies.
- Its `name` attribute must be `duration`.

## Accepted values

`Duration` accepts:

- A `datetime.timedelta`, which is returned unchanged.
- A string containing one or more duration components. A component is a non-negative integer followed by an optional amount of whitespace and a unit. A unit is one of `d` (days), `h` (hours), `m` (minutes), or `s` (seconds). Units are case-insensitive.
- A string containing only a non-negative integer, which is interpreted as seconds.
- Components may be written together or separated by whitespace, and whitespace around the whole value is ignored.
- Components must appear in descending unit order: `d`, then `h`, then `m`, then `s`. No unit may appear more than once.
- `0` and `0s` are valid and produce a zero-length `timedelta`.

Examples:

- `90s` -> `timedelta(seconds=90)`
- `1h30m` -> `timedelta(hours=1, minutes=30)`
- `1d 2h 3m 4s` -> `timedelta(days=1, hours=2, minutes=3, seconds=4)`
- `1H 30M` -> the same value as `1h30m`
- `45` -> `timedelta(seconds=45)`

## Rejected values

Reject, through Click's normal conversion-error path:

- empty or whitespace-only strings;
- negative or fractional components, such as `-1h` or `1.5h`;
- unknown units or words, such as `10x` or `10 hours`;
- repeated or out-of-order units, such as `1h2h` or `1m2h`;
- a bare integer mixed with units, such as `1h30`;
- malformed strings such as `abc`, `1h-30m`, or `1h 30m extra`.

When used by a command, an invalid value must produce a usage error (exit status 2), and the error message must contain `Invalid duration` and the offending input. Valid command input must reach the callback as a `datetime.timedelta`.

Example command:

```python
import click

@click.command()
@click.argument('span', type=click.Duration())
def cli(span):
    click.echo(span.total_seconds())
```

Running it with `1h30m` prints `5400.0`. Running it with `1h30` exits with status 2 and reports an invalid duration for `1h30`.
