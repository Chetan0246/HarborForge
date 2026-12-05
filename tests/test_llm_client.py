from __future__ import annotations

import io
import json

from harborforge.llm_client import LLMClient


class _Response:
    def __init__(self, payload: dict) -> None:
        self._body = io.BytesIO(json.dumps(payload).encode())

    def __enter__(self):
        return self._body

    def __exit__(self, *args):
        return None


def test_complete_json_records_usage(monkeypatch) -> None:
    calls = []
    telemetry = []

    def fake_urlopen(request, timeout):
        calls.append((request, timeout))
        return _Response(
            {
                "id": "resp-1",
                "model": "test-model",
                "choices": [{"message": {"content": '{"slug": "ok"}'}}],
                "usage": {
                    "prompt_tokens": 10,
                    "completion_tokens": 4,
                    "total_tokens": 14,
                    "prompt_tokens_details": {"cached_tokens": 3},
                },
            }
        )

    monkeypatch.setattr("urllib.request.urlopen", fake_urlopen)
    client = LLMClient(base_url="http://model/v1", api_key="test", model="test-model", telemetry=telemetry.append)
    result = client.complete_json(system="static", user="variable", stage="generate")
    assert result.data == {"slug": "ok"}
    assert result.usage.cached_tokens == 3
    assert telemetry[0]["status"] == "succeeded"
    assert telemetry[0]["prompt_tokens"] == 10
    assert calls[0][1] == 180


def test_parse_error_retries_and_then_succeeds(monkeypatch) -> None:
    responses = iter(
        [
            _Response({"choices": [{"message": {"content": "not json"}}]}),
            _Response({"choices": [{"message": {"content": '{"ok": true}'}}]}),
        ]
    )
    monkeypatch.setattr("urllib.request.urlopen", lambda request, timeout: next(responses))
    monkeypatch.setattr("time.sleep", lambda _seconds: None)
    client = LLMClient(base_url="http://model/v1", api_key="test", model="test-model", max_retries=2)
    assert client.complete_json(system="static", user="same", stage="generate").data == {"ok": True}
