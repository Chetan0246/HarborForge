import click
import pytest
from click.testing import CliRunner


runner = CliRunner()


def test_single_occurrence():
    @click.command()
    @click.key_value_option('--define')
    def cli(define):
        click.echo(repr(define))

    result = runner.invoke(cli, ['--define', 'a=1'])

    assert result.exit_code == 0
    assert result.output.strip() == repr({'a': '1'})


def test_long_and_short_aliases():
    @click.command()
    @click.key_value_option('--define', '-D')
    def cli(define):
        click.echo(repr(define))

    result = runner.invoke(cli, ['--define', 'a=1', '-D', 'b=two'])

    assert result.exit_code == 0
    assert result.output.strip() == repr({'a': '1', 'b': 'two'})


def test_duplicate_key_keeps_last_value():
    @click.command()
    @click.key_value_option('--define', '-D')
    def cli(define):
        click.echo(repr(define))

    result = runner.invoke(cli, ['--define', 'a=1', '-D', 'a=2'])

    assert result.exit_code == 0
    assert result.output.strip() == repr({'a': '2'})


def test_omitted_option_is_empty_dict():
    @click.command()
    @click.key_value_option('--define')
    def cli(define):
        click.echo(repr(define))

    result = runner.invoke(cli, [])

    assert result.exit_code == 0
    assert result.output.strip() == repr({})


def test_empty_value_is_allowed():
    @click.command()
    @click.key_value_option('--define')
    def cli(define):
        click.echo(repr(define))

    result = runner.invoke(cli, ['--define', 'name='])

    assert result.exit_code == 0
    assert result.output.strip() == repr({'name': ''})


def test_value_may_contain_equals_signs():
    @click.command()
    @click.key_value_option('--define')
    def cli(define):
        click.echo(repr(define))

    result = runner.invoke(cli, ['--define', 'path=/tmp/x=y'])

    assert result.exit_code == 0
    assert result.output.strip() == repr({'path': '/tmp/x=y'})


def test_keys_and_values_are_preserved_exactly():
    @click.command()
    @click.key_value_option('--define')
    def cli(define):
        click.echo(repr(define))

    result = runner.invoke(cli, ['--define', ' Mixed =Value '])

    assert result.exit_code == 0
    assert result.output.strip() == repr({' Mixed ': 'Value '})


def test_invalid_without_equals_is_bad_parameter():
    @click.command()
    @click.key_value_option('--define')
    def cli(define):
        raise AssertionError('callback should not run')

    result = runner.invoke(cli, ['--define', 'broken'])

    assert result.exit_code == 2
    assert 'KEY=VALUE' in result.output
    assert 'broken' in result.output


def test_invalid_empty_key_is_bad_parameter():
    @click.command()
    @click.key_value_option('--define')
    def cli(define):
        raise AssertionError('callback should not run')

    result = runner.invoke(cli, ['--define', '=value'])

    assert result.exit_code == 2
    assert 'KEY=VALUE' in result.output
    assert '=value' in result.output


def test_managed_keywords_raise_type_error():
    managed = {
        'multiple': True,
        'callback': lambda ctx, param, value: value,
        'type': str,
        'default': {},
    }

    for name, value in managed.items():
        with pytest.raises(TypeError):
            click.key_value_option('--define', **{name: value})


def test_option_declaration_is_required():
    with pytest.raises(TypeError):
        click.key_value_option()


def test_required_keyword_is_forwarded():
    @click.command()
    @click.key_value_option('--define', required=True)
    def cli(define):
        click.echo(repr(define))

    missing = runner.invoke(cli, [])
    assert missing.exit_code == 2
    assert 'Missing option' in missing.output

    provided = runner.invoke(cli, ['--define', 'a=1'])
    assert provided.exit_code == 0
    assert provided.output.strip() == repr({'a': '1'})


def test_forwarded_keywords_affect_option():
    @click.command()
    @click.key_value_option(
        '--define', metavar='PAIR', help='Set a value.', prompt='Define'
    )
    def cli(define):
        click.echo(repr(define))

    option = cli.params[0]
    assert option.prompt == 'Define'

    result = runner.invoke(cli, ['--help'])
    assert result.exit_code == 0
    assert 'PAIR' in result.output
    assert 'Set a value.' in result.output
