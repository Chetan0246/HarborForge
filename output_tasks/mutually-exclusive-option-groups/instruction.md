# Add mutually exclusive option groups

Add a public `click.option_group(group_name, *option_names, required=False)`
decorator. It groups existing option parameter names and validates them during
command invocation.

Requirements:

- No more than one listed option may come from an explicit source
  (`COMMANDLINE`, `ENVIRONMENT`, or `PROMPT`).
- Two explicit options raise `click.UsageError` naming the group and options.
- With `required=True`, zero explicit options raise `click.UsageError`.
- Defaults and `default_map` do not count as explicit selections.
- Independent option groups may each select one option.
- Empty `option_names` raise `TypeError`; a non-string group name raises
  `TypeError`.
- The decorator preserves callback metadata and normal option parsing.
