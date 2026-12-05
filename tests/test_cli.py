from __future__ import annotations

from harborforge.cli import build_parser


def test_cli_exposes_required_commands() -> None:
    parser = build_parser()
    args = parser.parse_args(["generate", "--count", "1", "--slot", "param_types", "--output", "output_tasks/"])
    assert args.func.__name__ == "_generate"
    assert args.count == 1
    assert args.slot == "param_types"
    assert parser.parse_args(["validate", "task"]).func.__name__ == "_validate"
    assert parser.parse_args(["mutate", "task"]).func.__name__ == "_mutate"
    assert parser.parse_args(["report"]).func.__name__ == "_report"
