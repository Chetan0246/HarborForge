import click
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
    assert runner.invoke(cli, ["build"]).output == "build\n"
    assert runner.invoke(cli, ["DEPLOY"]).output == "deploy\n"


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
    assert runner.invoke(cli, ["build"]).output == "lower\n"
    assert runner.invoke(cli, ["Build"]).output == "upper\n"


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

    assert CliRunner().invoke(cli, ["build"]).output == "built\n"


def test_commands_added_after_construction_are_routable():
    cli = click.Group("cli", case_sensitive=False)
    cli.add_command(click.Command("Deploy", callback=lambda: click.echo("deployed")))
    assert CliRunner().invoke(cli, ["DEPLOY"]).output == "deployed\n"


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

    assert CliRunner().invoke(cli, ["ADMIN", "users"]).output == "users\n"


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

    assert CliRunner().invoke(cli, ["BUILD", "--count", "3"]).output == "3\n"
