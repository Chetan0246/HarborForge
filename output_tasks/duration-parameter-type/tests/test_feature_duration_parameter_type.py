from datetime import timedelta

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
    assert runner.invoke(cli, ["--wait", "1h30m"]).output == "5400\n"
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
