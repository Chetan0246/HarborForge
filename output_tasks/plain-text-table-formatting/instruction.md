# Add reusable plain-text table formatting

Add a public `click.format_table` helper for deterministic plain-text tables.

Signature:

```python
format_table(rows, headers=None, *, align="left", max_col_width=30) -> str
```

Requirements:

- Every row must have the same column count; headers define the count when
  supplied.
- Cells are converted to strings and aligned left or right. `align` may be one
  string or one alignment per column.
- Column widths follow the widest rendered cell, capped by `max_col_width`.
- Long cells wrap through Click's existing `wrap_text` behavior; wrapped rows
  remain aligned.
- Header rows are followed by a `-+-`-joined separator.
- Trailing whitespace is removed from every output line.
- Empty rows without headers return an empty string.
- Inconsistent widths, unsupported alignment, or a non-positive maximum width
  raise `ValueError`.
