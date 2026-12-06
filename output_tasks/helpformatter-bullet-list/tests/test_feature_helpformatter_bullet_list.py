import pytest

import click


def test_write_bullet_list_basic():
    formatter = click.HelpFormatter(width=20)
    assert formatter.write_bullet_list(['alpha beta gamma delta', 'second']) is None
    assert formatter.getvalue() == '- alpha beta gamma\n  delta\n- second\n'


def test_write_bullet_list_inside_indentation():
    formatter = click.HelpFormatter(width=20)
    with formatter.indentation():
        formatter.write_bullet_list(['alpha beta gamma delta'])
        assert formatter.current_indent == 2
    assert formatter.current_indent == 0
    assert formatter.getvalue() == '  - alpha beta\n    gamma delta\n'


def test_write_bullet_list_skips_whitespace_items():
    formatter = click.HelpFormatter(width=40)
    formatter.write_bullet_list(['', '   ', '\t\n ', 'kept'])
    assert formatter.getvalue() == '- kept\n'


def test_write_bullet_list_empty_iterable():
    formatter = click.HelpFormatter(width=20)
    assert formatter.write_bullet_list([]) is None
    assert formatter.getvalue() == ''


def test_write_bullet_list_only_whitespace_items():
    formatter = click.HelpFormatter(width=20)
    formatter.write_bullet_list(['', ' \t ', '\n'])
    assert formatter.getvalue() == ''


def test_write_bullet_list_collapses_whitespace():
    formatter = click.HelpFormatter(width=40)
    formatter.write_bullet_list(['one\ttwo\nthree   four'])
    assert formatter.getvalue() == '- one two three four\n'


def test_write_bullet_list_multichar_bullet():
    formatter = click.HelpFormatter(width=20)
    formatter.write_bullet_list(['alpha beta gamma delta'], bullet='**')
    assert formatter.getvalue() == '** alpha beta gamma\n   delta\n'


def test_write_bullet_list_empty_bullet_raises():
    formatter = click.HelpFormatter(width=20)
    with pytest.raises(ValueError):
        formatter.write_bullet_list(['item'], bullet='')


def test_write_bullet_list_newline_bullet_raises():
    formatter = click.HelpFormatter(width=20)
    with pytest.raises(ValueError):
        formatter.write_bullet_list(['item'], bullet='-\n')


def test_write_bullet_list_carriage_return_bullet_raises():
    formatter = click.HelpFormatter(width=20)
    with pytest.raises(ValueError):
        formatter.write_bullet_list(['item'], bullet='-\r')


def test_write_bullet_list_appends_to_buffer():
    formatter = click.HelpFormatter(width=30)
    formatter.write('before\n')
    formatter.write_bullet_list(['a b'])
    assert formatter.getvalue() == 'before\n- a b\n'


def test_write_bullet_list_accepts_generator():
    formatter = click.HelpFormatter(width=40)
    formatter.write_bullet_list(item for item in ['first', 'second'])
    assert formatter.getvalue() == '- first\n- second\n'
