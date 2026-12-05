# Add opt-in case-insensitive command routing

Extend `click.Group` with a public `case_sensitive: bool = True` constructor
argument. When it is false, subcommand lookup must accept names that differ only
by case while preserving existing exact-name behavior.

Requirements:

- Default groups remain case-sensitive.
- An exact registered spelling always wins, even when both `build` and `Build`
  are registered.
- If an exact spelling is absent, match command names using Unicode case folding.
- If more than one command matches case-insensitively, raise
  `click.UsageError` with an `Ambiguous command` message.
- Commands added after construction through `add_command` must participate.
- Nested groups apply their own setting independently.
- `list_commands` and command help keep the original registered spelling.
- Ordinary option and argument parsing is unchanged.
