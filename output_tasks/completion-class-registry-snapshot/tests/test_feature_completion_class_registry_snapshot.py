from __future__ import annotations

import pytest

import click.shell_completion as shell_completion
from click.shell_completion import BashComplete
from click.shell_completion import FishComplete
from click.shell_completion import PowerShellComplete
from click.shell_completion import ShellComplete
from click.shell_completion import ZshComplete
from click.shell_completion import add_completion_class
from click.shell_completion import get_completion_class
from click.shell_completion import get_completion_classes


_BUILTIN_CLASSES = {
    'bash': BashComplete,
    'fish': FishComplete,
    'powershell': PowerShellComplete,
    'zsh': ZshComplete,
}


@pytest.fixture(autouse=True)
def isolated_registry(monkeypatch):
    monkeypatch.setattr(
        shell_completion, '_available_shells', dict(_BUILTIN_CLASSES)
    )


def _make_completion_class(name: str) -> type[ShellComplete]:
    return type(name, (ShellComplete,), {'name': name})


def test_builtin_completion_classes_are_present():
    classes = get_completion_classes()
    assert classes == _BUILTIN_CLASSES


def test_each_call_returns_a_new_snapshot():
    first = get_completion_classes()
    second = get_completion_classes()
    assert first == second
    assert first is not second


def test_register_with_explicit_name():
    custom = _make_completion_class('class-name')
    add_completion_class(custom, 'explicit')

    classes = get_completion_classes()
    assert classes['explicit'] is custom
    assert 'class-name' not in classes
    assert get_completion_class('explicit') is custom


def test_register_uses_class_name_by_default():
    custom = _make_completion_class('default-name')
    add_completion_class(custom)

    assert get_completion_classes()['default-name'] is custom
    assert get_completion_class('default-name') is custom


def test_reregistering_name_replaces_existing_class():
    first = _make_completion_class('replaced')
    second = _make_completion_class('replaced')
    add_completion_class(first)
    add_completion_class(second)

    assert get_completion_classes()['replaced'] is second
    assert get_completion_class('replaced') is second


def test_mutating_snapshot_does_not_affect_registry():
    snapshot = get_completion_classes()
    snapshot.clear()
    snapshot['bash'] = ZshComplete
    snapshot['injected'] = BashComplete

    assert get_completion_class('bash') is BashComplete
    assert get_completion_class('injected') is None

    fresh = get_completion_classes()
    assert fresh['bash'] is BashComplete
    assert 'injected' not in fresh


def test_snapshot_is_a_point_in_time_copy():
    before = get_completion_classes()
    custom = _make_completion_class('later')
    add_completion_class(custom)
    after = get_completion_classes()

    assert 'later' not in before
    assert after['later'] is custom


def test_call_has_no_side_effects_on_lookups():
    before = get_completion_classes()
    get_completion_classes()

    assert get_completion_classes() == before
    assert get_completion_class('bash') is BashComplete
    assert get_completion_class('unknown-shell') is None


def test_takes_no_arguments():
    with pytest.raises(TypeError):
        get_completion_classes('bash')


def test_registering_builtin_name_overrides_it():
    custom = _make_completion_class('override')
    add_completion_class(custom, 'bash')

    classes = get_completion_classes()
    assert classes['bash'] is custom
    assert 'override' not in classes
    assert get_completion_class('bash') is custom
    assert get_completion_class('zsh') is ZshComplete


def test_values_are_shell_complete_subclasses():
    classes = get_completion_classes()

    assert all(isinstance(cls, type) for cls in classes.values())
    assert all(issubclass(cls, ShellComplete) for cls in classes.values())
