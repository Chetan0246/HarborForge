import click
import pytest
from click.testing import CliRunner


def _make_cli():
    @click.group()
    def cli():
        pass

    @cli.command()
    def checkout():
        pass

    return cli


def test_get_command_resolves_alias():
    @click.group()
    def cli():
        pass

    @cli.command()
    def checkout():
        pass

    cli.add_alias("co", "checkout")
    ctx = click.Context(cli)
    assert cli.get_command(ctx, "co") is cli.get_command(ctx, "checkout")


def test_invoke_alias_runs_target_command():
    @click.group()
    def cli():
        pass

    @cli.command()
    @click.argument("branch")
    def checkout(branch):
        click.echo(f"checking out {branch}")

    cli.add_alias("co", "checkout")
    result = CliRunner().invoke(cli, ["co", "main"])
    assert result.exit_code == 0
    assert result.output == "checking out main\n"


def test_alias_forwards_options_and_arguments():
    @click.group()
    def cli():
        pass

    @cli.command()
    @click.option("--force", is_flag=True)
    @click.argument("branch")
    def switch(branch, force):
        click.echo(f"{'forced ' if force else ''}{branch}")

    cli.add_alias("sw", "switch")
    result = CliRunner().invoke(cli, ["sw", "--force", "dev"])
    assert result.exit_code == 0
    assert result.output == "forced dev\n"


def test_alias_to_nested_group():
    @click.group()
    def cli():
        pass

    @cli.group()
    def config():
        pass

    @config.command()
    @click.argument("key")
    def get(key):
        click.echo(f"get {key}")

    cli.add_alias("cfg", "config")
    result = CliRunner().invoke(cli, ["cfg", "get", "color"])
    assert result.exit_code == 0
    assert result.output == "get color\n"


def test_alias_used_as_info_name_after_normalization():
    @click.group()
    def cli():
        pass

    @cli.command()
    @click.pass_context
    def show(ctx):
        click.echo(ctx.info_name)

    cli.add_alias("sh", "show")
    result = CliRunner().invoke(cli, ["SH"], token_normalize_func=str.lower)
    assert result.exit_code == 0
    assert result.output == "sh\n"


def test_alias_not_listed_as_command_or_in_help():
    @click.group()
    def cli():
        pass

    @cli.command()
    def checkout():
        """Check out a branch."""
        pass

    cli.add_alias("chk", "checkout")
    ctx = click.Context(cli)
    assert cli.list_commands(ctx) == ["checkout"]
    result = CliRunner().invoke(cli, ["--help"])
    assert result.exit_code == 0
    assert "checkout" in result.output
    assert "chk" not in result.output


def test_alias_absent_from_completion_and_info_dict():
    @click.group()
    def cli():
        pass

    @cli.command()
    def checkout():
        pass

    cli.add_alias("chk", "checkout")

    with click.Context(cli) as ctx:
        completions = {item.value for item in cli.shell_complete(ctx, "")}
        assert "checkout" in completions
        assert "chk" not in completions
        info = ctx.to_info_dict()

    assert "checkout" in info["command"]["commands"]
    assert "chk" not in info["command"]["commands"]


def test_alias_on_source_group_through_collection():
    @click.group()
    def source():
        pass

    @source.command()
    @click.argument("name")
    def hello(name):
        click.echo(f"hello {name}")

    source.add_alias("hi", "hello")
    collection = click.CommandCollection(sources=[source])
    result = CliRunner().invoke(collection, ["hi", "world"])
    assert result.exit_code == 0
    assert result.output == "hello world\n"


def test_aliases_are_local_to_their_group():
    @click.group()
    def parent():
        pass

    @parent.group()
    def child():
        pass

    @child.command()
    def task():
        pass

    child.add_alias("t", "task")
    parent_ctx = click.Context(parent)
    child_ctx = click.Context(child)
    sibling = click.Group("sibling")

    assert child.get_command(child_ctx, "t") is child.commands["task"]
    assert parent.get_command(parent_ctx, "t") is None
    assert sibling.get_command(parent_ctx, "t") is None

    parent.add_alias("p", "child")
    assert parent.get_command(parent_ctx, "p") is parent.commands["child"]
    assert child.get_command(child_ctx, "p") is None


def test_add_alias_requires_string_arguments():
    cli = _make_cli()
    with pytest.raises(TypeError):
        cli.add_alias(1, "checkout")
    with pytest.raises(TypeError):
        cli.add_alias("co", 1)


def test_add_alias_rejects_invalid_alias_tokens():
    cli = _make_cli()
    for alias in ["", "   ", "co de", " co", "co\tde", "-co", "--co"]:
        with pytest.raises(ValueError):
            cli.add_alias(alias, "checkout")


def test_add_alias_requires_existing_target():
    cli = _make_cli()
    with pytest.raises(ValueError):
        cli.add_alias("co", "missing")


def test_add_alias_rejects_command_name_collision():
    cli = _make_cli()
    with pytest.raises(ValueError):
        cli.add_alias("checkout", "checkout")


def test_add_alias_rejects_duplicate_alias():
    cli = _make_cli()
    cli.add_alias("co", "checkout")
    with pytest.raises(ValueError):
        cli.add_alias("co", "checkout")


def test_add_alias_cannot_target_another_alias():
    cli = _make_cli()
    cli.add_alias("co", "checkout")
    with pytest.raises(ValueError):
        cli.add_alias("c", "co")
