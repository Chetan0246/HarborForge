Add a new public decorator `click.key_value_option` for repeatable `KEY=VALUE` options.

`click.key_value_option(*param_decls, **attrs)` follows the same calling convention as `click.option`, but the command callback receives a `dict` mapping string keys to string values instead of a tuple. At least one option declaration is required. Long and short aliases are accepted. The option is always repeatable.

Each occurrence is parsed by splitting once at the first `=`:
- The text before the first `=` is the key, and the text after it is the value.
- Empty values are allowed: `name=` produces `{'name': ''}`.
- Values may contain additional `=` characters: `url=a=b` produces `{'url': 'a=b'}`.
- Keys and values are preserved exactly; do not trim whitespace or change case.
- Occurrences are combined in command-line order. If the same key appears more than once, the last value wins.
- If the option is omitted, the callback receives `{}`.

Invalid input:
- A token without `=` or with an empty key, such as `broken` or `=value`, must raise `click.BadParameter`.
- The command must exit with Click's normal usage-error status 2.
- The error message must include the text `KEY=VALUE` and the offending token.

Supported keyword arguments:
- Ordinary option keywords such as `help`, `required`, `metavar`, `hidden`, `show_default`, and `prompt` are forwarded to the generated option.
- `multiple`, `callback`, `type`, and `default` are managed by this decorator and must raise `TypeError` when supplied.
- Calling `click.key_value_option()` with no option declarations must raise `TypeError`.

Example:
```python
@click.command()
@click.key_value_option('--define', '-D', help='Set a value.')
def cli(define):
    click.echo(repr(define))
```

Behavior:
- `cli --define a=1 -D b=two` produces `{'a': '1', 'b': 'two'}`.
- `cli --define a=1 --define a=2` produces `{'a': '2'}`.
- `cli --define path=/tmp/x=y` produces `{'path': '/tmp/x=y'}`.
- `cli --define =bad` exits with status 2 and an error mentioning `KEY=VALUE` and `=bad`.
- `cli` produces `{}`.
