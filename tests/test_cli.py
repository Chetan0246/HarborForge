from __future__ import annotations

from harborforge.cli import _clients
from harborforge.cli import build_parser


class _Ledger:
    def record_llm_call(self, **_kwargs):
        pass


def test_cli_exposes_required_commands() -> None:
    parser = build_parser()
    args = parser.parse_args(["generate", "--count", "1", "--slot", "param_types", "--output", "output_tasks/"])
    assert args.func.__name__ == "_generate"
    assert args.count == 1
    assert args.slot == "param_types"
    assert parser.parse_args(["generate", "--offline-fixture"]).offline_fixture is True
    assert parser.parse_args(["validate", "task"]).func.__name__ == "_validate"
    assert parser.parse_args(["mutate", "task"]).func.__name__ == "_mutate"
    assert parser.parse_args(["report"]).func.__name__ == "_report"


def test_clients_select_primary_and_fallback(monkeypatch) -> None:
    monkeypatch.setattr("shutil.which", lambda _name: "/usr/bin/opencode")
    monkeypatch.setenv("HARBORFORGE_PROVIDER", "opencode")
    monkeypatch.setenv("HARBORFORGE_MODEL", "opencode-go/deepseek-v4.1-flash")
    monkeypatch.setenv("HARBORFORGE_FALLBACK_MODEL", "opencode-go/glm-5.3")
    clients = _clients(_Ledger(), "run", {"id": None}, [])
    assert [client.model for client in clients] == [
        "opencode-go/deepseek-v4.1-flash",
        "opencode-go/glm-5.3",
    ]
