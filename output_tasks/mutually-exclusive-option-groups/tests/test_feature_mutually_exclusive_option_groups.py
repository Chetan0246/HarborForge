import click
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
    assert result.output == "True,False\n"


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
    assert result.output == "False,False\n"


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
    assert result.output == "ok\n"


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
