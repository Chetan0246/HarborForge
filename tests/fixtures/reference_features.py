"""Deterministic reference features for offline five-slot smoke generation."""

from __future__ import annotations

from pathlib import Path


# ArchitectSpec is imported lazily to avoid a generator/reference cycle.


COMMAND_ROUTING_TESTS = '''import click
from click.testing import CliRunner


def _group(case_sensitive: bool = False):
    @click.group(case_sensitive=case_sensitive)
    def cli():
        pass

    @cli.command()
    def build():
        click.echo("build")

    @cli.command()
    def deploy():
        click.echo("deploy")

    return cli


def test_case_sensitive_default_rejects_uppercase():
    result = CliRunner().invoke(_group(case_sensitive=True), ["BUILD"])
    assert result.exit_code == 2
    assert "No such command" in result.output


def test_case_insensitive_lower_and_upper():
    runner = CliRunner()
    cli = _group()
    assert runner.invoke(cli, ["build"]).output == "build\\n"
    assert runner.invoke(cli, ["DEPLOY"]).output == "deploy\\n"


def test_exact_case_wins_when_both_are_registered():
    @click.group(case_sensitive=False)
    def cli():
        pass

    @cli.command("build")
    def lower():
        click.echo("lower")

    @cli.command("Build")
    def upper():
        click.echo("upper")

    runner = CliRunner()
    assert runner.invoke(cli, ["build"]).output == "lower\\n"
    assert runner.invoke(cli, ["Build"]).output == "upper\\n"


def test_ambiguous_casefold_match_is_rejected():
    @click.group(case_sensitive=False)
    def cli():
        pass

    @cli.command("build")
    def lower():
        click.echo("lower")

    @cli.command("BUILD")
    def upper():
        click.echo("upper")

    result = CliRunner().invoke(cli, ["Build"])
    assert result.exit_code == 2
    assert "Ambiguous command" in result.output


def test_mixed_case_registration_is_routable():
    @click.group(case_sensitive=False)
    def cli():
        pass

    @cli.command("Build")
    def build():
        click.echo("built")

    assert CliRunner().invoke(cli, ["build"]).output == "built\\n"


def test_commands_added_after_construction_are_routable():
    cli = click.Group("cli", case_sensitive=False)
    cli.add_command(click.Command("Deploy", callback=lambda: click.echo("deployed")))
    assert CliRunner().invoke(cli, ["DEPLOY"]).output == "deployed\\n"


def test_nested_groups_route_case_insensitively():
    @click.group(case_sensitive=False)
    def cli():
        pass

    @cli.group(case_sensitive=False)
    def admin():
        pass

    @admin.command("Users")
    def users():
        click.echo("users")

    assert CliRunner().invoke(cli, ["ADMIN", "users"]).output == "users\\n"


def test_list_commands_keeps_registered_spelling():
    @click.group(case_sensitive=False)
    def cli():
        pass

    @cli.command("Build")
    def build():
        pass

    names = cli.list_commands(click.Context(cli))
    assert names == ["Build"]


def test_options_still_parse_normally():
    @click.group(case_sensitive=False)
    def cli():
        pass

    @cli.command()
    @click.option("--count", type=int, default=1)
    def build(count: int):
        click.echo(str(count))

    assert CliRunner().invoke(cli, ["BUILD", "--count", "3"]).output == "3\\n"
'''


OPTION_PARSING_TESTS = '''import click
from click.testing import CliRunner


def _format_cli(required: bool = True):
    @click.command()
    @click.option("--json", "fmt_json", is_flag=True)
    @click.option("--yaml", "fmt_yaml", is_flag=True)
    @click.option_group("format", "fmt_json", "fmt_yaml", required=required)
    def cli(fmt_json: bool, fmt_yaml: bool):
        click.echo(f"{fmt_json},{fmt_yaml}")

    return cli


def test_one_option_is_allowed():
    result = CliRunner().invoke(_format_cli(), ["--json"])
    assert result.exit_code == 0
    assert result.output == "True,False\\n"


def test_two_options_are_rejected():
    result = CliRunner().invoke(_format_cli(), ["--json", "--yaml"])
    assert result.exit_code == 2
    assert "mutually exclusive" in result.output
    assert "fmt_json" in result.output
    assert "fmt_yaml" in result.output


def test_required_group_requires_a_selection():
    result = CliRunner().invoke(_format_cli(), [])
    assert result.exit_code == 2
    assert "requires one of" in result.output


def test_optional_group_allows_no_selection():
    result = CliRunner().invoke(_format_cli(required=False), [])
    assert result.exit_code == 0
    assert result.output == "False,False\\n"


def test_environment_source_counts_as_explicit():
    @click.command()
    @click.option("--json", "fmt_json", is_flag=True, envvar="FMT_JSON")
    @click.option("--yaml", "fmt_yaml", is_flag=True)
    @click.option_group("format", "fmt_json", "fmt_yaml", required=True)
    def cli(fmt_json: bool, fmt_yaml: bool):
        click.echo(f"{fmt_json},{fmt_yaml}")

    result = CliRunner().invoke(cli, ["--yaml"], env={"FMT_JSON": "1"})
    assert result.exit_code == 2
    assert "mutually exclusive" in result.output


def test_two_independent_groups_can_each_select_one():
    @click.command()
    @click.option("--json", "out_json", is_flag=True)
    @click.option("--yaml", "out_yaml", is_flag=True)
    @click.option("--fast", "speed_fast", is_flag=True)
    @click.option("--slow", "speed_slow", is_flag=True)
    @click.option_group("output", "out_json", "out_yaml", required=True)
    @click.option_group("speed", "speed_fast", "speed_slow", required=True)
    def cli(out_json: bool, out_yaml: bool, speed_fast: bool, speed_slow: bool):
        click.echo("ok")

    result = CliRunner().invoke(cli, ["--json", "--fast"])
    assert result.exit_code == 0
    assert result.output == "ok\\n"


def test_decorator_preserves_callback_metadata():
    cli = _format_cli()
    assert cli.callback is not None
    assert cli.callback.__name__ == "cli"


def test_empty_option_names_are_rejected():
    try:
        click.option_group("empty")
    except TypeError as exc:
        assert "at least one" in str(exc)
    else:
        raise AssertionError("expected TypeError")


def test_group_names_must_be_strings():
    try:
        click.option_group(123, "fmt_json")
    except TypeError as exc:
        assert "group name" in str(exc)
    else:
        raise AssertionError("expected TypeError")
'''


HELP_FORMATTING_TESTS = '''import click


def test_basic_table_rendering():
    text = click.format_table([["a", "bb"], ["ccc", "d"]], headers=["X", "Y"])
    assert text == "X   | Y\\n----+---\\na   | bb\\nccc | d"


def test_right_alignment():
    text = click.format_table([["a", "bb"]], align="right")
    assert text == "a | bb"


def test_per_column_alignment():
    text = click.format_table([["a", "bb"], ["ccc", "d"]], align=["right", "left"])
    assert text == "  a | bb\\nccc | d"


def test_wrapping_long_cells():
    text = click.format_table([["alpha beta gamma", "x"]], max_col_width=5)
    assert text == "alpha | x\\nbeta  |\\ngamma |"


def test_headers_only():
    assert click.format_table([], headers=["Name", "Value"]) == "Name | Value\\n-----+------"


def test_empty_table_returns_empty_string():
    assert click.format_table([]) == ""


def test_inconsistent_row_widths_are_rejected():
    try:
        click.format_table([["a", "b"], ["c"]])
    except ValueError as exc:
        assert "same number of columns" in str(exc)
    else:
        raise AssertionError("expected ValueError")


def test_invalid_alignment_is_rejected():
    try:
        click.format_table([["a"]], align="center")
    except ValueError as exc:
        assert "left or right" in str(exc)
    else:
        raise AssertionError("expected ValueError")


def test_non_string_values_are_converted():
    assert click.format_table([[1, True]]) == "1 | True"


def test_invalid_max_width_is_rejected():
    try:
        click.format_table([["a"]], max_col_width=0)
    except ValueError as exc:
        assert "positive" in str(exc)
    else:
        raise AssertionError("expected ValueError")
'''


SHELL_COMPLETION_TESTS = '''import click
from click.shell_completion import CompletionItem


def _values(items):
    return [item.value for item in items]


def test_exact_match_ranks_before_prefixes():
    items = [
        CompletionItem("builder", priority=100),
        CompletionItem("build"),
        CompletionItem("b"),
    ]
    assert _values(click.rank_completions(items, "b")) == ["b", "builder", "build"]


def test_priority_breaks_ties_within_match_tier():
    items = [CompletionItem("build", priority=1), CompletionItem("builder", priority=9)]
    assert _values(click.rank_completions(items, "bu")) == ["builder", "build"]


def test_case_sensitive_prefix_beats_case_insensitive():
    items = [CompletionItem("Build"), CompletionItem("builder")]
    assert _values(click.rank_completions(items, "bu")) == ["builder", "Build"]


def test_duplicate_values_keep_highest_priority_item():
    low = CompletionItem("build", priority=1, help="low")
    high = CompletionItem("build", priority=5, help="high")
    ranked = click.rank_completions([low, high], "bu")
    assert ranked == [high]


def test_non_matches_are_filtered():
    items = [CompletionItem("build"), CompletionItem("deploy")]
    assert _values(click.rank_completions(items, "bu")) == ["build"]


def test_empty_incomplete_keeps_all_items():
    items = [CompletionItem("b"), CompletionItem("a", priority=2)]
    assert _values(click.rank_completions(items, "")) == ["a", "b"]


def test_empty_input_returns_empty_list():
    assert click.rank_completions([], "anything") == []


def test_metadata_is_preserved():
    item = CompletionItem("build", type="dir", help="help", custom="value")
    ranked = click.rank_completions([item], "b")[0]
    assert ranked.type == "dir"
    assert ranked.help == "help"
    assert ranked.custom == "value"


def test_equal_scores_keep_insertion_order():
    items = [CompletionItem("aa"), CompletionItem("ab")]
    assert _values(click.rank_completions(items, "a")) == ["aa", "ab"]


def test_priority_must_be_an_integer():
    try:
        CompletionItem("build", priority="high")
    except TypeError as exc:
        assert "integer" in str(exc)
    else:
        raise AssertionError("expected TypeError")
'''


def spec_for(slot: str) -> ArchitectSpec:
    from harborforge.generator import ArchitectSpec

    if slot == "param_types":
        return ArchitectSpec(
            slug="duration-parameter-type",
            title="Add a reusable duration parameter type",
            instruction_md="""# Add a reusable duration parameter type

Click should provide a built-in parameter type for command-line durations.

Add a public `DurationType` class and a shared `DURATION` instance, both exported
from the top-level `click` package. A duration is returned as a
`datetime.timedelta`.

The textual format is one or more non-negative numeric segments followed by a
unit. Supported units, case-insensitively, are milliseconds (`ms`), seconds
(`s`, `sec`, `second`), minutes (`m`, `min`, `minute`), hours (`h`, `hr`,
`hour`), days (`d`, `day`), and weeks (`w`, `wk`, `week`) including common plural
and abbreviated forms.

Segments may be adjacent or separated by whitespace, may appear in any order,
and may use fractional values. A single leading `+` or `-` applies to the whole
duration. For example, `1h30m`, `2 days 3hrs`, `1.5h`, and `-30m` are valid.
`0s` is valid.

`DurationType.convert` must pass through existing `timedelta` values and return
`None` when called with `None`. Empty strings, bare numbers without a unit,
unknown units, non-finite values, and values that overflow `timedelta` must raise
`click.BadParameter`.

The type's `name` is `duration`, its help metavar is `[DURATION]`, and its
`to_info_dict()` reports `param_type` `DurationType` and `name` `duration`. The
type must work with `click.option`, `click.argument`, prompts, and existing
commands.
""",
            target_files=["src/click/types.py", "src/click/__init__.py"],
            acceptance_criteria=[
                "DurationType and DURATION are importable from click and click.types",
                "Compound, fractional, signed, case-insensitive, and whitespace-separated durations parse to timedelta",
                "timedelta values pass through and None remains None",
                "Malformed, unitless, unknown-unit, non-finite, and overflowing values raise BadParameter",
                "DURATION works with options, arguments, and help metavar rendering",
            ],
        )

    if slot == "command_routing":
        return ArchitectSpec(
            slug="case-insensitive-command-routing",
            title="Add case-insensitive command routing groups",
            instruction_md="""# Add opt-in case-insensitive command routing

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
""",
            target_files=["src/click/core.py"],
            acceptance_criteria=[
                "Default command routing remains case-sensitive",
                "case_sensitive=False routes unique case-insensitive matches",
                "Exact spelling wins and ambiguous matches raise UsageError",
                "Dynamically added and nested commands are supported",
            ],
        )
    if slot == "option_parsing":
        return ArchitectSpec(
            slug="mutually-exclusive-option-groups",
            title="Add mutually exclusive option groups",
            instruction_md="""# Add mutually exclusive option groups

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
""",
            target_files=["src/click/decorators.py", "src/click/__init__.py"],
            acceptance_criteria=[
                "option_group is importable from click",
                "Mutual exclusion covers command line, environment, and prompts",
                "Required and optional group behavior is enforced",
                "Defaults do not count as explicit and independent groups coexist",
            ],
        )
    if slot == "help_formatting":
        return ArchitectSpec(
            slug="plain-text-table-formatting",
            title="Add reusable plain-text table formatting",
            instruction_md="""# Add reusable plain-text table formatting

Add a public `click.format_table` helper for deterministic plain-text tables.

Signature:

```python
format_table(rows, headers=None, *, align="left", max_col_width=30) -> str
```

Requirements:

- Every row must have the same column count; headers define the count when
  supplied.
- Cells are converted to strings and aligned left or right. `align` may be one
  string or one alignment per column.
- Column widths follow the widest rendered cell, capped by `max_col_width`.
- Long cells wrap through Click's existing `wrap_text` behavior; wrapped rows
  remain aligned.
- Header rows are followed by a `-+-`-joined separator.
- Trailing whitespace is removed from every output line.
- Empty rows without headers return an empty string.
- Inconsistent widths, unsupported alignment, or a non-positive maximum width
  raise `ValueError`.
""",
            target_files=["src/click/formatting.py", "src/click/__init__.py"],
            acceptance_criteria=[
                "format_table is importable from click",
                "Headers, alignment, wrapping, and width limits render deterministically",
                "Invalid shapes and alignment fail with ValueError",
                "Empty and header-only inputs have defined behavior",
            ],
        )
    if slot == "shell_completion":
        return ArchitectSpec(
            slug="ranked-shell-completions",
            title="Add ranked shell completion results",
            instruction_md="""# Add ranked shell completion results

Extend Click's shell-completion API with ranked results.

Add an integer `priority` field to `CompletionItem`, defaulting to zero, and a
public `click.rank_completions(items, incomplete)` helper. Both
`CompletionItem` and `rank_completions` must be importable from top-level
`click`.

Ranking rules:

- Discard items whose value does not start with `incomplete`, comparing case
  insensitively when no case-sensitive prefix matches.
- Rank exact matches first, then case-sensitive prefixes, then
  case-insensitive prefixes.
- Within a tier, higher `priority` wins; then shorter values; then original
  order.
- Deduplicate equal values, retaining the highest-ranked item and its metadata.
- An empty `incomplete` value considers every item.
- Empty input returns an empty list.
- Non-integer priority values raise `TypeError`.
""",
            target_files=["src/click/shell_completion.py", "src/click/__init__.py"],
            acceptance_criteria=[
                "CompletionItem priority and top-level exports are available",
                "Exact, case-sensitive, and case-insensitive tiers rank correctly",
                "Priority, length, insertion order, and metadata are deterministic",
                "Duplicates are removed and invalid priorities fail",
            ],
        )
    raise ValueError(f"no offline reference for {slot}")


def _replace(text: str, old: str, new: str, label: str) -> str:
    if old not in text:
        raise RuntimeError(f"could not locate {label}")
    return text.replace(old, new, 1)


def _command_routing(root: Path) -> None:
    path = root / "src" / "click" / "core.py"
    text = path.read_text()
    text = _replace(
        text,
        "        chain: bool = False,\n        result_callback: t.Callable[..., t.Any] | None = None,\n        **kwargs: t.Any,\n",
        "        chain: bool = False,\n        result_callback: t.Callable[..., t.Any] | None = None,\n        case_sensitive: bool = True,\n        **kwargs: t.Any,\n",
        "Group case_sensitive argument",
    )
    text = _replace(
        text,
        "        self.commands = commands\n",
        "        self.commands = commands\n        #: Whether subcommand lookup is case-sensitive.\n        self.case_sensitive = case_sensitive\n",
        "Group commands assignment",
    )
    text = _replace(
        text,
        '''    def get_command(self, ctx: Context, cmd_name: str) -> Command | None:
        """Given a context and a command name, this returns a :class:`Command`
        object if it exists or returns ``None``.
        """
        return self.commands.get(cmd_name)
''',
        '''    def get_command(self, ctx: Context, cmd_name: str) -> Command | None:
        """Given a context and a command name, this returns a :class:`Command`
        object if it exists or returns ``None``.
        """
        exact = self.commands.get(cmd_name)

        if self.case_sensitive or exact is not None:
            return exact

        folded = cmd_name.casefold()
        matches = [name for name in self.commands if name.casefold() == folded]

        if len(matches) > 1:
            raise UsageError(
                _("Ambiguous command {name!r}; matches: {matches}.").format(
                    name=cmd_name, matches=", ".join(sorted(matches))
                )
            )

        if matches:
            return self.commands[matches[0]]

        return None
''',
        "Group.get_command",
    )
    path.write_text(text)


def _option_parsing(root: Path) -> None:
    path = root / "src" / "click" / "decorators.py"
    text = path.read_text()
    text = _replace(
        text,
        "from .core import Parameter\n",
        "from .core import Parameter\nfrom .core import ParameterSource\n",
        "ParameterSource import",
    )
    text += '''

def option_group(
    group_name: str, *option_names: str, required: bool = False
) -> t.Callable[[FC], FC]:
    """Require at most one option from *option_names* to be explicitly set.

    :param group_name: Human-readable group name used in errors.
    :param option_names: Parameter names of existing options.
    :param required: Require exactly one explicit option when true.
    """
    if not isinstance(group_name, str):
        raise TypeError("group name must be a string")
    if not option_names:
        raise TypeError("option_group requires at least one option name")
    if not all(isinstance(name, str) for name in option_names):
        raise TypeError("option names must be strings")

    def decorator(f: FC) -> FC:
        def wrapper(*args: t.Any, **kwargs: t.Any) -> t.Any:
            ctx = get_current_context()
            explicit = []
            for name in option_names:
                source = ctx.get_parameter_source(name)
                if source not in (
                    None,
                    ParameterSource.DEFAULT,
                    ParameterSource.DEFAULT_MAP,
                ):
                    explicit.append(name)

            if len(explicit) > 1:
                raise click.UsageError(
                    _("Options in group {group!r} are mutually exclusive: {options}.").format(
                        group=group_name, options=", ".join(explicit)
                    )
                )
            if required and not explicit:
                raise click.UsageError(
                    _("Group {group!r} requires one of: {options}.").format(
                        group=group_name, options=", ".join(option_names)
                    )
                )
            return f(*args, **kwargs)

        return update_wrapper(wrapper, f)

    return decorator
'''
    # The added function uses click.UsageError; import the module lazily.
    text = _replace(
        text,
        "from .core import ParameterSource\n",
        "from .core import ParameterSource\nfrom .exceptions import UsageError\n",
        "UsageError import",
    )
    text = text.replace("raise click.UsageError(", "raise UsageError(")
    path.write_text(text)

    init_path = root / "src" / "click" / "__init__.py"
    init = init_path.read_text()
    init = _replace(
        init,
        "from .decorators import option as option\n",
        "from .decorators import option as option\nfrom .decorators import option_group as option_group\n",
        "option_group export",
    )
    init_path.write_text(init)


def _help_formatting(root: Path) -> None:
    path = root / "src" / "click" / "formatting.py"
    text = path.read_text()
    if "import typing as t\n" not in text:
        text = _replace(
            text,
            "import collections.abc as cabc\n",
            "import collections.abc as cabc\nimport typing as t\n",
            "typing import",
        )
    text = _replace(
        text,
        "class HelpFormatter:\n",
        '''def format_table(
    rows: cabc.Sequence[cabc.Sequence[t.Any]],
    headers: cabc.Sequence[t.Any] | None = None,
    *,
    align: str | cabc.Sequence[str] = "left",
    max_col_width: int = 30,
) -> str:
    """Render rows as a deterministic plain-text table."""
    if max_col_width < 1:
        raise ValueError("max_col_width must be positive")

    data = [[str(value) for value in row] for row in rows]
    header = [str(value) for value in headers] if headers is not None else None

    if not data and header is None:
        return ""

    col_count = len(header) if header is not None else len(data[0])
    if col_count == 0:
        return ""

    all_rows = ([header] if header is not None else []) + data
    for row in all_rows:
        if len(row) != col_count:
            raise ValueError("every row and header must have the same number of columns")

    if isinstance(align, str):
        alignments = [align] * col_count
    else:
        alignments = list(align)
    if len(alignments) != col_count:
        raise ValueError("alignment count must match the column count")
    if any(value not in {"left", "right"} for value in alignments):
        raise ValueError("alignment must be left or right")

    widths = [
        min(max(term_len(row[index]) for row in all_rows), max_col_width)
        for index in range(col_count)
    ]
    rendered: list[str] = []
    for row in all_rows:
        cells = [wrap_text(cell, width=widths[index]).splitlines() or [""] for index, cell in enumerate(row)]
        height = max(len(cell) for cell in cells)
        for line_index in range(height):
            parts = []
            for index, cell in enumerate(cells):
                value = cell[line_index] if line_index < len(cell) else ""
                if alignments[index] == "right":
                    value = value.rjust(widths[index])
                else:
                    value = value.ljust(widths[index])
                parts.append(value)
            rendered.append(" | ".join(parts).rstrip())

    if header is not None:
        separator = "-+-".join("-" * width for width in widths)
        rendered.insert(1, separator)

    return "\\n".join(rendered)


class HelpFormatter:
''',
        "HelpFormatter insertion",
    )
    path.write_text(text)

    init_path = root / "src" / "click" / "__init__.py"
    init = init_path.read_text()
    init = _replace(
        init,
        "from .formatting import HelpFormatter as HelpFormatter\n",
        "from .formatting import HelpFormatter as HelpFormatter\nfrom .formatting import format_table as format_table\n",
        "format_table export",
    )
    init_path.write_text(init)


def _shell_completion(root: Path) -> None:
    path = root / "src" / "click" / "shell_completion.py"
    text = path.read_text()
    text = _replace(
        text,
        '"value", "type", "help", "_info"',
        '"value", "type", "help", "priority", "_info"',
        "CompletionItem slots",
    )
    text = _replace(
        text,
        '''        type: str = "plain",
        help: str | None = None,
        **kwargs: t.Any,
    ) -> None:
        self.value: _ValueT_co = value
        self.type: str = type
        self.help: str | None = help
        self._info = kwargs
''',
        '''        type: str = "plain",
        help: str | None = None,
        priority: int = 0,
        **kwargs: t.Any,
    ) -> None:
        if not isinstance(priority, int):
            raise TypeError("priority must be an integer")
        self.value: _ValueT_co = value
        self.type: str = type
        self.help: str | None = help
        self.priority: int = priority
        self._info = kwargs
''',
        "CompletionItem initializer",
    )
    text = _replace(
        text,
        "# Only Bash >= 4.4 has the nosort option.\n",
        '''def rank_completions(
    items: cabc.Iterable[CompletionItem[t.Any]], incomplete: str
) -> list[CompletionItem[t.Any]]:
    """Filter, deduplicate, and rank completion items deterministically."""
    folded_incomplete = incomplete.casefold()
    best: dict[str, tuple[tuple[int, int, int, int], CompletionItem[t.Any]]] = {}

    for index, item in enumerate(items):
        value = str(item.value)
        stripped = value.lstrip()
        if not stripped.casefold().startswith(folded_incomplete):
            continue

        if value == incomplete:
            tier = 3
        elif value.startswith(incomplete):
            tier = 2
        else:
            tier = 1

        score = (tier, item.priority, -len(value), -index)
        existing = best.get(value)
        if existing is None or score > existing[0]:
            best[value] = (score, item)

    ordered = sorted(best.items(), key=lambda pair: pair[1][0], reverse=True)
    return [item for _value, (_score, item) in ordered]


# Only Bash >= 4.4 has the nosort option.
''',
        "rank_completions insertion",
    )
    path.write_text(text)

    init_path = root / "src" / "click" / "__init__.py"
    init = init_path.read_text()
    init = _replace(
        init,
        "from .termui import unstyle as unstyle\n",
        "from .termui import unstyle as unstyle\nfrom .shell_completion import CompletionItem as CompletionItem\nfrom .shell_completion import rank_completions as rank_completions\n",
        "shell completion exports",
    )
    init_path.write_text(init)


def build(slot: str, root: Path) -> tuple[str, str]:
    if slot == "param_types":
        return _param_types_builder(root, spec_for(slot)), "duration-parameter-type"
    if slot == "command_routing":
        _command_routing(root)
        return COMMAND_ROUTING_TESTS, "case-insensitive-command-routing"
    if slot == "option_parsing":
        _option_parsing(root)
        return OPTION_PARSING_TESTS, "mutually-exclusive-option-groups"
    if slot == "help_formatting":
        _help_formatting(root)
        return HELP_FORMATTING_TESTS, "plain-text-table-formatting"
    if slot == "shell_completion":
        _shell_completion(root)
        return SHELL_COMPLETION_TESTS, "ranked-shell-completions"
    raise ValueError(f"no offline reference for {slot}")


DURATION_CLASS = '''class DurationType(ParamType[timedelta]):
    """Convert human-readable duration strings into :class:`datetime.timedelta`.

    A duration consists of one or more numeric segments with units. Supported
    units are milliseconds, seconds, minutes, hours, days, and weeks. Segments
    may be combined, fractional, whitespace-separated, and in any order.
    """

    name = "duration"
    _UNITS: t.ClassVar[dict[str, float]] = {
        "ms": 0.001,
        "millisecond": 0.001,
        "milliseconds": 0.001,
        "s": 1.0,
        "sec": 1.0,
        "secs": 1.0,
        "second": 1.0,
        "seconds": 1.0,
        "m": 60.0,
        "min": 60.0,
        "mins": 60.0,
        "minute": 60.0,
        "minutes": 60.0,
        "h": 3600.0,
        "hr": 3600.0,
        "hrs": 3600.0,
        "hour": 3600.0,
        "hours": 3600.0,
        "d": 86400.0,
        "day": 86400.0,
        "days": 86400.0,
        "w": 604800.0,
        "wk": 604800.0,
        "wks": 604800.0,
        "week": 604800.0,
        "weeks": 604800.0,
    }
    _SEGMENT = re.compile(r"\\s*(?P<number>\\d+(?:\\.\\d+)?)\\s*(?P<unit>[A-Za-z]+)")

    def get_metavar(self, param: Parameter, ctx: Context) -> str:
        return "[DURATION]"

    def convert(
        self, value: t.Any, param: Parameter | None, ctx: Context | None
    ) -> timedelta:
        if isinstance(value, timedelta):
            return value
        if isinstance(value, bool) or not isinstance(value, str):
            self.fail(f"{value!r} is not a valid duration.", param, ctx)

        text = value.strip()
        if not text:
            self.fail("A duration cannot be empty.", param, ctx)

        sign = 1.0
        if text[0] in "+-":
            if text[0] == "-":
                sign = -1.0
            text = text[1:].lstrip()
        if not text:
            self.fail(f"{value!r} is not a valid duration.", param, ctx)

        total = 0.0
        position = 0
        segments = 0
        while position < len(text):
            match = self._SEGMENT.match(text, position)
            if match is None:
                self.fail(f"{value!r} is not a valid duration.", param, ctx)
            unit = match.group("unit").lower()
            if unit not in self._UNITS:
                self.fail(
                    f"{value!r} uses an unknown duration unit {unit!r}; "
                    "use ms, s, m, h, d, or w.",
                    param,
                    ctx,
                )
            total += float(match.group("number")) * self._UNITS[unit]
            position = match.end()
            segments += 1

        if segments == 0:
            self.fail(f"{value!r} is not a valid duration.", param, ctx)
        try:
            return timedelta(seconds=sign * total)
        except OverflowError:
            self.fail(f"{value!r} is outside the supported duration range.", param, ctx)

    def __repr__(self) -> str:
        return "DurationType"


DURATION: DurationType = DurationType()


'''

DURATION_TESTS = '''from datetime import timedelta

import pytest

import click
from click.types import DURATION
from click.types import DurationType


def test_compound_duration() -> None:
    assert DURATION.convert("1h30m", None, None) == timedelta(hours=1, minutes=30)


def test_long_alias_units_and_spacing() -> None:
    value = DURATION.convert("2 days 3hrs 4min 5 seconds 250 milliseconds", None, None)
    assert value == timedelta(days=2, hours=3, minutes=4, seconds=5, milliseconds=250)


def test_fractional_and_reordered_segments() -> None:
    assert DURATION.convert("30m 1.5h", None, None) == timedelta(minutes=120)


def test_negative_and_leading_plus() -> None:
    assert DURATION.convert("-30m", None, None) == timedelta(minutes=-30)
    assert DURATION.convert("+ 1h", None, None) == timedelta(hours=1)


def test_zero_and_case_insensitive() -> None:
    assert DURATION.convert("0S", None, None) == timedelta(0)
    assert DURATION.convert("1DAY", None, None) == timedelta(days=1)


def test_supported_alias_units() -> None:
    assert DURATION.convert("1wk 2hr 3sec 4ms", None, None) == timedelta(
        weeks=1, hours=2, seconds=3, milliseconds=4
    )


def test_timedelta_passthrough_and_none() -> None:
    original = timedelta(days=3)
    assert DURATION.convert(original, None, None) is original
    assert DURATION(None) is None


@pytest.mark.parametrize("value", ["", "30", "1h junk", "1h-30m", "nan h"])
def test_invalid_durations_raise_bad_parameter(value: str) -> None:
    with pytest.raises(click.BadParameter):
        DURATION.convert(value, None, None)


def test_unknown_unit_is_explained() -> None:
    with pytest.raises(click.BadParameter, match="unknown duration unit"):
        DURATION.convert("10fortnights", None, None)


def test_non_string_input_is_rejected() -> None:
    with pytest.raises(click.BadParameter):
        DURATION.convert(10, None, None)


def test_overflow_is_rejected() -> None:
    with pytest.raises(click.BadParameter):
        DURATION.convert("9" * 100 + "d", None, None)


def test_option_integration_and_metavar() -> None:
    @click.command()
    @click.option("--wait", type=click.DURATION)
    def cli(wait: timedelta) -> None:
        click.echo(f"{wait.total_seconds():.0f}")

    runner = click.testing.CliRunner()
    assert runner.invoke(cli, ["--wait", "1h30m"]).output == "5400\\n"
    assert "[DURATION]" in runner.invoke(cli, ["--help"]).output


def test_argument_integration() -> None:
    @click.command()
    @click.argument("interval", type=click.DURATION)
    def cli(interval: timedelta) -> None:
        click.echo(interval)

    result = click.testing.CliRunner().invoke(cli, ["2d"])
    assert result.exit_code == 0
    assert result.output.strip() == "2 days, 0:00:00"


def test_public_exports_and_info_dict() -> None:
    assert click.DurationType is DurationType
    assert click.DURATION is DURATION
    assert DURATION.to_info_dict() == {"param_type": "DurationType", "name": "duration"}
'''


def _param_types_builder(worktree: Path, spec: ArchitectSpec) -> str:
    if spec.slug != "duration-parameter-type":
        raise RuntimeError("unknown offline task")
    types_path = worktree / "src" / "click" / "types.py"
    text = types_path.read_text()
    text = text.replace("import enum\nimport os\n", "import enum\nimport os\nimport re\n", 1)
    text = text.replace("from datetime import datetime\n", "from datetime import datetime\nfrom datetime import timedelta\n", 1)
    marker = "class _NumberParamTypeBase(\n"
    if marker not in text or "class DurationType" in text:
        raise RuntimeError("could not locate types.py insertion point")
    text = text.replace(marker, DURATION_CLASS + marker, 1)
    types_path.write_text(text)

    init_path = worktree / "src" / "click" / "__init__.py"
    init = init_path.read_text()
    marker = "from .types import DateTime as DateTime\n"
    insert = (
        "from .types import DURATION as DURATION\n"
        "from .types import DateTime as DateTime\n"
        "from .types import DurationType as DurationType\n"
    )
    if marker not in init or "DurationType" in init:
        raise RuntimeError("could not locate click/__init__.py insertion point")
    init_path.write_text(init.replace(marker, insert, 1))
    return DURATION_TESTS
