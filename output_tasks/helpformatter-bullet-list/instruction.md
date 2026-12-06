# Bullet list formatting for HelpFormatter

Extend `click.HelpFormatter` with a public method that renders a bulleted list using the formatter's existing width and indentation state.

## API

Add `HelpFormatter.write_bullet_list(self, items, bullet='-')`.

- `items` is an iterable of strings.
- `bullet` is the marker placed before each item and defaults to `'-'`.
- The method writes to the formatter buffer and returns `None`.

## Behavior

- Iterate over `items` in order. Skip items whose text is empty or contains only whitespace.
- Treat each item's text as one paragraph: collapse any run of whitespace, including embedded newlines and tabs, to a single space.
- Write each item at the formatter's current indentation as `bullet`, one space, then the text.
- Wrap text to the formatter's available width. The current indentation reduces the available width.
- Align wrapped continuation lines with the first character of the item text. Their indentation is the current indentation plus the length of `bullet` plus one space.
- Do not insert blank lines between items.
- End the output with exactly one newline after the last written item.
- If no items are written, write nothing.
- Preserve the formatter's current indentation when the method returns.

## Errors

Raise `ValueError` when `bullet` is empty or contains a line break (`\n` or `\r`). Whitespace-only items are skipped, not treated as errors.

## Examples

With a width of 20:

```python
import click

formatter = click.HelpFormatter(width=20)
formatter.write_bullet_list(['alpha beta gamma delta', 'second'])
print(formatter.getvalue(), end='')
```

The output is:

```
- alpha beta gamma
  delta
- second
```

Inside an indentation context, both the bullet and wrapped lines are indented:

```python
formatter = click.HelpFormatter(width=20)
with formatter.indentation():
    formatter.write_bullet_list(['alpha beta gamma delta'])
print(formatter.getvalue(), end='')
```

The output is:

```
  - alpha beta
    gamma delta
```

Multi-character bullets are used verbatim for the marker; continuation lines align with the text after the marker.
