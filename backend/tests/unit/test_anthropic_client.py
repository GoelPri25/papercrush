"""Exercises the Claude client against a mocked HTTP endpoint (no network, no cost)."""

import json
from typing import Any

import httpx2 as httpx  # the Anthropic SDK's HTTP stack
import pytest

from papercrush.profiles.llm import AnthropicProfileClient, LLMError
from papercrush.profiles.schema import PaperSnapshot
from tests.factories import SAMPLE_ABSTRACT

PAPER = PaperSnapshot(
    paper_id="p1",
    title="Synthetic Paper",
    abstract=SAMPLE_ABSTRACT,
    publication_year=2023,
    venue=None,
    work_type="article",
    topics=["NLP"],
)

OUTPUT: dict[str, Any] = {
    "about_me": {
        "fact": "Proposes SparseMatch.",
        "persona_text": "I'm SparseMatch.",
        "evidence_quotes": ["We propose SparseMatch"],
    },
    "biggest_flex": None,
    "looking_for": [],
    "green_flags": [],
    "red_flags": [],
}


def message(stop_reason: str = "end_turn", text: str = json.dumps(OUTPUT)) -> dict[str, Any]:
    return {
        "id": "msg_test",
        "type": "message",
        "role": "assistant",
        "model": "claude-opus-5-5",
        "content": [{"type": "text", "text": text}],
        "stop_reason": stop_reason,
        "stop_sequence": None,
        "usage": {"input_tokens": 10, "output_tokens": 20},
    }


class Recorder:
    """httpx MockTransport handler: no request ever leaves the process."""

    def __init__(self, response: httpx.Response) -> None:
        self.response = response
        self.requests: list[httpx.Request] = []

    def __call__(self, request: httpx.Request) -> httpx.Response:
        self.requests.append(request)
        return self.response

    def client(self) -> AnthropicProfileClient:
        http = httpx.Client(transport=httpx.MockTransport(self))
        return AnthropicProfileClient("claude-opus-5-5", "low", 5, http_client=http, max_retries=0)


@pytest.fixture(autouse=True)
def fake_key(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("ANTHROPIC_API_KEY", "test-key-not-real")


def test_structured_request_and_parse() -> None:
    recorder = Recorder(httpx.Response(200, json=message()))
    out = recorder.client().generate_profile(PAPER)
    assert out.about_me.evidence_quotes == ["We propose SparseMatch"]

    request = recorder.requests[-1]
    assert request.url.path == "/v1/messages"
    body = json.loads(request.content)
    assert body["model"] == "claude-opus-5-5"
    assert body["fallbacks"] == "default"
    assert body["output_config"]["effort"] == "low"
    assert body["output_config"]["format"]["type"] == "json_schema"
    assert "untrusted data" in body["system"]
    assert "<abstract>" in body["messages"][0]["content"]
    assert "server-side-fallback-2026-07-01" in request.headers["anthropic-beta"]


def test_refusal_is_not_retryable() -> None:
    recorder = Recorder(httpx.Response(200, json=message("refusal", "")))
    with pytest.raises(LLMError) as exc:
        recorder.client().generate_profile(PAPER)
    assert not exc.value.retryable


def test_schema_invalid_output_is_retryable() -> None:
    recorder = Recorder(httpx.Response(200, json=message(text='{"about_me": 1}')))
    with pytest.raises(LLMError) as exc:
        recorder.client().generate_profile(PAPER)
    assert exc.value.retryable


def test_rate_limit_is_retryable() -> None:
    error = {"type": "error", "error": {"type": "rate_limit_error", "message": "slow"}}
    recorder = Recorder(httpx.Response(429, json=error))
    with pytest.raises(LLMError) as exc:
        recorder.client().generate_profile(PAPER)
    assert exc.value.retryable


def test_bad_request_is_not_retryable() -> None:
    error = {"type": "error", "error": {"type": "invalid_request_error", "message": "bad"}}
    recorder = Recorder(httpx.Response(400, json=error))
    with pytest.raises(LLMError) as exc:
        recorder.client().generate_profile(PAPER)
    assert not exc.value.retryable
