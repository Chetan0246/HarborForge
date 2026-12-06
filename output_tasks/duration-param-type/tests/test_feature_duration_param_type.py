import datetime

import click
import pytest
from click.testing import CliRunner


@pytest.mark.parametrize(
    ("source", "expected"),
    [
        ("90s", datetime.timedelta(seconds=90)),
        ("1h30m", datetime.timedelta(hours=1, minutes=30)),
        ("1d 2h 3m 4s", datetime.timedelta(days=1, hours=2, minutes=3, seconds=4)),
        ("45", datetime.timedelta(seconds=45)),
        ("0", datetime.timedelta()),
        ("0s", datetime.timedelta()),
    ],
)
def test_convert_accepted_values(source, expected):
    assert click.Duration().convert(source, None, None) == expected


def test_public_api():
    assert issubclass(click.Duration, click.ParamType)
    assert click.Duration().name == "duration"


def test_convert_timedelta_returns_unchanged():
    value = datetime.timedelta(days=2, seconds=5)
    assert click.Duration().convert(value, None, None) is value


def test_case_insensitive_and_whitespace():
    duration = click.Duration().convert("  1D 2H 3M 4S  ", None, None)
    assert duration == datetime.timedelta(days=1, hours=2, minutes=3, seconds=4)


def test_whitespace_between_number_and_unit():
    duration = click.Duration().convert("1 h 30 m", None, None)
    assert duration == datetime.timedelta(hours=1, minutes=30)


@pytest.mark.parametrize(
    "source",
    [
        "",
        "   ",
        "-1h",
        "1.5h",
        "10x",
        "10 hours",
        "1h2h",
        "1m2h",
        "1h30",
        "abc",
        "1h-30m",
        "1h 30m extra",
    ],
)
def test_convert_rejects_invalid(source):
    with pytest.raises(click.BadParameter):
        click.Duration().convert(source, None, None)


def test_error_message_names_duration_and_value():
    with pytest.raises(click.BadParameter) as excinfo:
        click.Duration().convert("1h30", None, None)

    message = str(excinfo.value)
    assert "Invalid duration" in message
    assert "1h30" in message


def test_cli_argument_receives_timedelta():
    @click.command()
    @click.argument("span", type=click.Duration())
    def cli(span):
        click.echo(span.total_seconds())

    result = CliRunner().invoke(cli, ["1h30m"])
    assert result.exit_code == 0
    assert result.output.strip() == "5400.0"


def test_cli_invalid_argument_is_usage_error():
    @click.command()
    @click.argument("span", type=click.Duration())
    def cli(span):
        click.echo(span.total_seconds())

    result = CliRunner().invoke(cli, ["1h30"])
    output = result.output + (result.stderr or "")
    assert result.exit_code == 2
    assert "Invalid duration" in output
    assert "1h30" in output


def test_cli_option_duration():
    @click.command()
    @click.option("--span", type=click.Duration(), required=True)
    def cli(span):
        click.echo(span.total_seconds())

    result = CliRunner().invoke(cli, ["--span", "2m"])
    assert result.exit_code == 0
    assert result.output.strip() == "120.0"


def test_to_info_dict():
    info = click.Duration().to_info_dict()
    assert info["param_type"] == "Duration"
    assert info["name"] == "duration"
