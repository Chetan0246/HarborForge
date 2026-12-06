# Subcommand aliases for groups

Click groups currently route subcommands only by exact registered command name. Add a small public API for registering alternative names, called aliases, for commands already attached to a `Group`.

## API

`Group.add_alias(alias: str, command_name: str) -> None`

Register `alias` as another name that may be used to invoke the command registered under `command_name` on this group.

- Both arguments must be strings. Raise `TypeError` if either is not a `str`.
- Raise `ValueError` if `alias` is empty, consists only of whitespace, or contains any whitespace.
- Raise `ValueError` if `alias` starts with `-`, because it could not be used as a subcommand token.
- `command_name` must name a command already registered on that group. Otherwise raise `ValueError`.
- Aliases may not target other aliases. The target must be an actual command name.
- Raise `ValueError` if `alias` is already a registered command name or has already been registered as an alias. Alias registration is not idempotent.

## Routing behavior

Once registered:

- `group.get_command(ctx, alias)` returns the same `Command` object as `group.get_command(ctx, command_name)`.
- Parsing or invoking the group with the alias as the subcommand token invokes the target command exactly as if its real name had been used. Remaining arguments are parsed and validated by the target command, including nested groups.
- The resolved alias token is used as the subcommand context's `info_name`, subject to normal token normalization. It is not replaced by the target command's real name.
- Aliases are not new commands. They do not appear in `Group.list_commands(ctx)`, help listings, shell completion, or `Context.to_info_dict()`. Only real registered command names are listed.
- Alias lookup uses the same token normalization as normal subcommand lookup. An alias registered on a source group is honored when that command is reached through a `CommandCollection`.
- Aliases registered on a group are local to that group and are not inherited by parent or sibling groups.

## Example

```python
import click

@click.group()
def cli():
    pass

@cli.command()
@click.argument('branch')
def checkout(branch):
    click.echo('checking out ' + branch)

cli.add_alias('co', 'checkout')

# Equivalent invocations:
# cli ['checkout', 'main'] -> checking out main
# cli ['co', 'main']       -> checking out main
```

Invalid examples:

```python
cli.add_alias('', 'checkout')          # ValueError: empty alias
cli.add_alias('co', 'missing')         # ValueError: unknown target
cli.add_alias('checkout', 'checkout')  # ValueError: collides with command name
cli.add_alias('co', 'checkout')        # ValueError: duplicate alias
```
