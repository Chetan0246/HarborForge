# Add a registry snapshot API for shell completion

Click lets users register shell completion backends with
`click.shell_completion.add_completion_class` and look them up with
`click.shell_completion.get_completion_class`. Add a new public function in
`click.shell_completion`:

```python
def get_completion_classes() -> dict[str, type[ShellComplete]]:
    ...
```

## Behavior

- The function takes no arguments.
- It returns a plain `dict` whose keys are registered shell names and whose values are the corresponding `ShellComplete` subclasses.
- The built-in backends are always present: `"bash"` maps to `BashComplete`, `"zsh"` to `ZshComplete`, `"fish"` to `FishComplete`, and `"powershell"` to `PowerShellComplete`.
- Any class registered through `add_completion_class` must appear under its registered name. If no explicit name was given, the class's `name` attribute is used as the key.
- Re-registering an existing name replaces the class associated with that name.
- The returned mapping is a snapshot. Adding, removing, or replacing entries in the returned dictionary must not change the registry used by `get_completion_class` or by later calls to `get_completion_classes`.
- Calling `get_completion_classes` has no side effects on the registry.
- The ordering of keys in the returned dictionary is not part of the contract.

## Example

```python
from click.shell_completion import (
    BashComplete,
    ShellComplete,
    add_completion_class,
    get_completion_class,
    get_completion_classes,
)

classes = get_completion_classes()
assert classes["bash"] is BashComplete

class MyComplete(ShellComplete):
    name = "my"

add_completion_class(MyComplete)
assert get_completion_classes()["my"] is MyComplete
assert get_completion_class("my") is MyComplete

snapshot = get_completion_classes()
snapshot.clear()
assert "bash" in get_completion_classes()
```

## Constraints

- The new API must work offline and deterministically.
- It must not change the behavior of `get_completion_class` or the built-in shell backends.
- It must not require credentials, environment variables, or filesystem access.
