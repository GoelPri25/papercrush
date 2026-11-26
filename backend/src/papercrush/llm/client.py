"""A small OpenAI-compatible chat client: one code path for Groq, the Hugging Face router
and local Ollama (`/v1`). No SDK, so the request/response handling is explicit and testable.

Errors are typed so callers can fall back: ``LLMRateLimited`` (free-tier quota hit) and
``LLMUnavailable`` (timeout, 5xx, malformed reply). A request never waits long: the search
LLM is an enhancement, and the deck ships without it.
"""

import json
import logging
import time
from dataclasses import dataclass, field
from typing import Any, Protocol

import httpx

from papercrush.config import Settings

logger = logging.getLogger(__name__)

MAX_INLINE_WAIT_S = 2.0  # a 429 asking us to wait longer than this is treated as "over quota"


class LLMUnavailable(Exception):
    """The model could not answer in time (network, 5xx, bad payload)."""


class LLMRateLimited(LLMUnavailable):
    def __init__(self, retry_after_s: float | None) -> None:
        super().__init__(f"rate limited (retry after {retry_after_s}s)")
        self.retry_after_s = retry_after_s


@dataclass
class ToolCall:
    id: str
    name: str
    arguments: dict[str, Any] | None  # None when the model sent invalid JSON
    raw_arguments: str


@dataclass
class ChatResult:
    content: str | None
    tool_calls: list[ToolCall]
    message: dict[str, Any]  # the assistant message, to replay in the next turn
    prompt_tokens: int = 0
    completion_tokens: int = 0
    ms: int = 0


@dataclass
class Usage:
    calls: int = 0
    prompt_tokens: int = 0
    completion_tokens: int = 0
    ms: int = 0
    errors: list[str] = field(default_factory=list)

    def add(self, r: ChatResult) -> None:
        self.calls += 1
        self.prompt_tokens += r.prompt_tokens
        self.completion_tokens += r.completion_tokens
        self.ms += r.ms

    def as_dict(self) -> dict[str, Any]:
        return {
            "calls": self.calls,
            "prompt_tokens": self.prompt_tokens,
            "completion_tokens": self.completion_tokens,
            "ms": self.ms,
            "errors": self.errors,
        }


class ChatClient(Protocol):
    model: str

    def chat(
        self,
        messages: list[dict[str, Any]],
        *,
        tools: list[dict[str, Any]] | None = None,
        json_mode: bool = False,
        max_tokens: int = 1024,
        force_tool: str | None = None,
        model: str | None = None,
        reasoning_effort: str | None = None,
    ) -> ChatResult: ...


def _seconds(value: str | None) -> float | None:
    if not value:
        return None
    try:
        return float(value.rstrip("s"))
    except ValueError:
        return None


class OpenAICompatClient:
    def __init__(
        self,
        base_url: str,
        model: str,
        *,
        api_key: str | None = None,
        timeout_s: float = 12.0,
        reasoning_effort: str | None = None,
        max_retries: int = 1,
        http_client: httpx.Client | None = None,
        sleep: Any = time.sleep,
        max_inline_wait_s: float = MAX_INLINE_WAIT_S,
    ) -> None:
        self.model = model
        self._max_wait = max_inline_wait_s
        self._url = base_url.rstrip("/") + "/chat/completions"
        self._retries = max_retries
        self._reasoning_effort = reasoning_effort
        self._sleep = sleep
        headers = {"Authorization": f"Bearer {api_key}"} if api_key else {}
        self._http = http_client or httpx.Client(
            timeout=httpx.Timeout(timeout_s, connect=min(5.0, timeout_s)), headers=headers
        )

    def close(self) -> None:
        self._http.close()

    def chat(
        self,
        messages: list[dict[str, Any]],
        *,
        tools: list[dict[str, Any]] | None = None,
        json_mode: bool = False,
        max_tokens: int = 1024,
        force_tool: str | None = None,
        model: str | None = None,
        reasoning_effort: str | None = None,
    ) -> ChatResult:
        body: dict[str, Any] = {
            "model": model or self.model,
            "messages": messages,
            "temperature": 0,
            "max_tokens": max_tokens,
        }
        if tools:
            body["tools"] = tools
            body["tool_choice"] = (
                {"type": "function", "function": {"name": force_tool}} if force_tool else "auto"
            )
        effort = reasoning_effort or self._reasoning_effort
        if effort:
            body["reasoning_effort"] = effort
        if json_mode:
            body["response_format"] = {"type": "json_object"}
        last = "unknown"
        for attempt in range(self._retries + 1):
            started = time.monotonic()
            try:
                resp = self._http.post(self._url, json=body)
            except httpx.HTTPError as exc:
                last = type(exc).__name__
            else:
                ms = round((time.monotonic() - started) * 1000)
                if resp.status_code == 200:
                    return self._parse(resp, ms)
                last = f"http_{resp.status_code}"
                # 413 on free tiers = "this request exceeds the tokens left this minute".
                if resp.status_code in (413, 429):
                    wait = _seconds(resp.headers.get("retry-after"))
                    if wait is None or wait > self._max_wait or attempt == self._retries:
                        raise LLMRateLimited(wait)
                    self._sleep(wait)
                    continue
                if resp.status_code < 500:
                    raise LLMUnavailable(f"rejected ({resp.status_code}): {resp.text[:200]}")
            if attempt < self._retries:
                self._sleep(0.3)
        raise LLMUnavailable(last)

    @staticmethod
    def _parse(resp: httpx.Response, ms: int) -> ChatResult:
        try:
            data = resp.json()
            message = data["choices"][0]["message"]
        except (ValueError, KeyError, IndexError, TypeError) as exc:
            raise LLMUnavailable("malformed reply") from exc
        calls = []
        for c in message.get("tool_calls") or []:
            fn = c.get("function") or {}
            raw = fn.get("arguments") or "{}"
            try:
                args = json.loads(raw) if isinstance(raw, str) else raw
            except ValueError:
                args = None
            calls.append(
                ToolCall(
                    id=str(c.get("id") or ""),
                    name=str(fn.get("name") or ""),
                    arguments=args if isinstance(args, dict) else None,
                    raw_arguments=raw if isinstance(raw, str) else json.dumps(raw),
                )
            )
        usage = data.get("usage") or {}
        replay: dict[str, Any] = {"role": "assistant", "content": message.get("content") or ""}
        if message.get("tool_calls"):
            replay["tool_calls"] = message["tool_calls"]
        return ChatResult(
            content=message.get("content"),
            tool_calls=calls,
            message=replay,
            prompt_tokens=int(usage.get("prompt_tokens") or 0),
            completion_tokens=int(usage.get("completion_tokens") or 0),
            ms=ms,
        )


def search_llm_from_settings(
    settings: Settings, *, max_inline_wait_s: float = MAX_INLINE_WAIT_S
) -> OpenAICompatClient | None:
    if not settings.search_llm_base_url:
        return None
    key = settings.search_llm_api_key.get_secret_value() if settings.search_llm_api_key else None
    return OpenAICompatClient(
        settings.search_llm_base_url,
        settings.search_llm_model,
        api_key=key,
        timeout_s=settings.search_llm_timeout_s,
        reasoning_effort=settings.search_llm_reasoning_effort,
        max_inline_wait_s=max_inline_wait_s,
    )
