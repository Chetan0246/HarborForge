import click
from click.shell_completion import CompletionItem


def _values(items):
    return [item.value for item in items]


def test_exact_match_ranks_before_prefixes():
    items = [
        CompletionItem("builder", priority=100),
        CompletionItem("build"),
        CompletionItem("b"),
    ]
    assert _values(click.rank_completions(items, "b")) == ["b", "builder", "build"]


def test_priority_breaks_ties_within_match_tier():
    items = [CompletionItem("build", priority=1), CompletionItem("builder", priority=9)]
    assert _values(click.rank_completions(items, "bu")) == ["builder", "build"]


def test_case_sensitive_prefix_beats_case_insensitive():
    items = [CompletionItem("Build"), CompletionItem("builder")]
    assert _values(click.rank_completions(items, "bu")) == ["builder", "Build"]


def test_duplicate_values_keep_highest_priority_item():
    low = CompletionItem("build", priority=1, help="low")
    high = CompletionItem("build", priority=5, help="high")
    ranked = click.rank_completions([low, high], "bu")
    assert ranked == [high]


def test_non_matches_are_filtered():
    items = [CompletionItem("build"), CompletionItem("deploy")]
    assert _values(click.rank_completions(items, "bu")) == ["build"]


def test_empty_incomplete_keeps_all_items():
    items = [CompletionItem("b"), CompletionItem("a", priority=2)]
    assert _values(click.rank_completions(items, "")) == ["a", "b"]


def test_empty_input_returns_empty_list():
    assert click.rank_completions([], "anything") == []


def test_metadata_is_preserved():
    item = CompletionItem("build", type="dir", help="help", custom="value")
    ranked = click.rank_completions([item], "b")[0]
    assert ranked.type == "dir"
    assert ranked.help == "help"
    assert ranked.custom == "value"


def test_equal_scores_keep_insertion_order():
    items = [CompletionItem("aa"), CompletionItem("ab")]
    assert _values(click.rank_completions(items, "a")) == ["aa", "ab"]


def test_priority_must_be_an_integer():
    try:
        CompletionItem("build", priority="high")
    except TypeError as exc:
        assert "integer" in str(exc)
    else:
        raise AssertionError("expected TypeError")
