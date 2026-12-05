import click


def test_basic_table_rendering():
    text = click.format_table([["a", "bb"], ["ccc", "d"]], headers=["X", "Y"])
    assert text == "X   | Y\n----+---\na   | bb\nccc | d"


def test_right_alignment():
    text = click.format_table([["a", "bb"]], align="right")
    assert text == "a | bb"


def test_per_column_alignment():
    text = click.format_table([["a", "bb"], ["ccc", "d"]], align=["right", "left"])
    assert text == "  a | bb\nccc | d"


def test_wrapping_long_cells():
    text = click.format_table([["alpha beta gamma", "x"]], max_col_width=5)
    assert text == "alpha | x\nbeta  |\ngamma |"


def test_headers_only():
    assert click.format_table([], headers=["Name", "Value"]) == "Name | Value\n-----+------"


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
