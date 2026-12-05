# Add ranked shell completion results

Extend Click's shell-completion API with ranked results.

Add an integer `priority` field to `CompletionItem`, defaulting to zero, and a
public `click.rank_completions(items, incomplete)` helper. Both
`CompletionItem` and `rank_completions` must be importable from top-level
`click`.

Ranking rules:

- Discard items whose value does not start with `incomplete`, comparing case
  insensitively when no case-sensitive prefix matches.
- Rank exact matches first, then case-sensitive prefixes, then
  case-insensitive prefixes.
- Within a tier, higher `priority` wins; then shorter values; then original
  order.
- Deduplicate equal values, retaining the highest-ranked item and its metadata.
- An empty `incomplete` value considers every item.
- Empty input returns an empty list.
- Non-integer priority values raise `TypeError`.
