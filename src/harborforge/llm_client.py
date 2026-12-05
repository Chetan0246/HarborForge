"""Small OpenAI-compatible JSON client with retry and usage telemetry."""

from __future__ import annotations

import json
import hashlib
import os
import time
import urllib.error
import urllib.request
from dataclasses import dataclass, field
from typing import Any, Callable


class LLMError(RuntimeError):
    pass


@dataclass(frozen=True)
class Usage:
    prompt_tokens: int | None = None
    completion_tokens: int | None = None
    cached_tokens: int | None = None
    total_tokens: int | None = None
    cost_usd: float | None = None
    raw: dict[str, Any] = field(default_factory=dict)


@dataclass(frozen=True)
class LLMResult:
    data: dict[str, Any]
    usage: Usage
    response_id: str | None
    model: str


class LLMClient:
    """Call an OpenAI-compatible chat-completions endpoint."""

    def __init__(
        self,
        *,
        base_url: str | None = None,
        api_key: str | None = None,
        model: str | None = None,
        timeout: int = 180,
        max_retries: int = 3,
        telemetry: Callable[[dict[str, Any]], None] | None = None,
    ) -> None:
        self.base_url = (
            base_url
            or os.environ.get("OPENAI_BASE_URL")
            or os.environ.get("OPENAI_API_BASE")
            or "https://api.openai.com/v1"
        ).rstrip("/")
        self.api_key = api_key or os.environ.get("OPENAI_API_KEY", "")
        self.model = model or os.environ.get("HARBORFORGE_MODEL", "")
        if not self.model:
            raise LLMError("HARBORFORGE_MODEL is not set")
        if not self.api_key:
            raise LLMError("OPENAI_API_KEY is not set")
        self.timeout = timeout
        self.max_retries = max_retries
        self.telemetry = telemetry

    def complete_json(
        self,
        *,
        system: str,
        user: str,
        stage: str,
    ) -> LLMResult:
        payload = {
            "model": self.model,
            "messages": [
                {"role": "system", "content": system},
                {"role": "user", "content": user},
            ],
            "response_format": {"type": "json_object"},
            "temperature": 0.2,
        }
        request_sha256 = hashlib.sha256(
            json.dumps(payload, sort_keys=True).encode()
        ).hexdigest()
        last_error: Exception | None = None
        for attempt in range(1, self.max_retries + 1):
            started = time.monotonic()
            try:
                raw = self._post(payload)
                content = raw["choices"][0]["message"]["content"]
                data = _parse_json_object(content)
                usage = _parse_usage(raw.get("usage") or {})
                result = LLMResult(
                    data=data,
                    usage=usage,
                    response_id=raw.get("id"),
                    model=raw.get("model") or self.model,
                )
                self._record(stage, result, attempt, int((time.monotonic() - started) * 1000), request_sha256)
                return result
            except (KeyError, IndexError, TypeError, ValueError, LLMError, urllib.error.URLError) as exc:
                last_error = exc
                if attempt < self.max_retries:
                    time.sleep(min(2 ** (attempt - 1), 4))
        self._record_error(stage, last_error, request_sha256)
        raise LLMError(f"structured generation failed after {self.max_retries} attempts: {last_error}") from last_error

    def _post(self, payload: dict[str, Any]) -> dict[str, Any]:
        request = urllib.request.Request(
            f"{self.base_url}/chat/completions",
            data=json.dumps(payload).encode(),
            headers={
                "Authorization": f"Bearer {self.api_key}",
                "Content-Type": "application/json",
            },
            method="POST",
        )
        try:
            with urllib.request.urlopen(request, timeout=self.timeout) as response:
                return json.load(response)
        except urllib.error.HTTPError as exc:
            body = exc.read().decode("utf-8", "replace")[:1000]
            raise LLMError(f"HTTP {exc.code}: {body}") from exc

    def _record(self, stage: str, result: LLMResult, attempts: int, latency_ms: int, request_sha256: str) -> None:
        if self.telemetry is None:
            return
        usage = result.usage
        self.telemetry(
            {
                "stage": stage,
                "provider": "openai-compatible",
                "model": result.model,
                "response_id": result.response_id,
                "status": "succeeded",
                "request_sha256": request_sha256,
                "prompt_tokens": usage.prompt_tokens,
                "completion_tokens": usage.completion_tokens,
                "cached_tokens": usage.cached_tokens,
                "total_tokens": usage.total_tokens,
                "cost_usd": usage.cost_usd,
                "latency_ms": latency_ms,
                "attempts": attempts,
                "usage_json": json.dumps(usage.raw, sort_keys=True),
            }
        )

    def _record_error(self, stage: str, error: Exception | None, request_sha256: str) -> None:
        if self.telemetry is None:
            return
        self.telemetry(
            {
                "stage": stage,
                "provider": "openai-compatible",
                "model": self.model,
                "response_id": None,
                "status": "error",
                "request_sha256": request_sha256,
                "prompt_tokens": None,
                "completion_tokens": None,
                "cached_tokens": None,
                "total_tokens": None,
                "cost_usd": None,
                "latency_ms": 0,
                "attempts": self.max_retries,
                "usage_json": None,
                "error": str(error),
            }
        )


def _parse_json_object(content: Any) -> dict[str, Any]:
    if isinstance(content, dict):
        return content
    if not isinstance(content, str):
        raise LLMError("response content is not text")
    text = content.strip()
    if text.startswith("```"):
        text = text.removeprefix("```json").removeprefix("```").strip()
        if text.endswith("```"):
            text = text[:-3].strip()
    try:
        value = json.loads(text)
    except json.JSONDecodeError as exc:
        raise LLMError(f"invalid JSON response: {exc}") from exc
    if not isinstance(value, dict):
        raise LLMError("response JSON must be an object")
    return value


def _parse_usage(raw: dict[str, Any]) -> Usage:
    details = raw.get("prompt_tokens_details") or {}
    return Usage(
        prompt_tokens=raw.get("prompt_tokens"),
        completion_tokens=raw.get("completion_tokens"),
        cached_tokens=details.get("cached_tokens"),
        total_tokens=raw.get("total_tokens"),
        cost_usd=raw.get("cost") or raw.get("cost_usd"),
        raw=raw,
    )
