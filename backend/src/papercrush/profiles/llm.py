"""Pluggable profile generators ("LLM clients").

- ``ExtractiveProfileClient``: deterministic, offline, free. Picks abstract sentences by
  simple cues. Grounded by construction. Default for local dev and CI.
- ``AnthropicProfileClient``: calls Claude with a structured-output schema. Opt-in via
  PAPERCRUSH_LLM_PROVIDER=anthropic and ANTHROPIC_API_KEY (paid usage).

Both return ``LLMProfileOutput``, which is always grounded afterwards by the generator.
"""

import logging
import re
from typing import Literal, Protocol

import anthropic
import httpx2
from pydantic import ValidationError

from papercrush.config import Settings
from papercrush.profiles.prompt import SYSTEM_PROMPT, build_user_message
from papercrush.profiles.schema import LLMClaim, LLMProfileOutput, PaperSnapshot

logger = logging.getLogger(__name__)


class LLMError(Exception):
    def __init__(self, message: str, *, retryable: bool) -> None:
        super().__init__(message)
        self.retryable = retryable


class ProfileLLMClient(Protocol):
    provider: str
    model: str

    def generate_profile(self, paper: PaperSnapshot) -> LLMProfileOutput: ...


_SENTENCE_SPLIT = re.compile(r"(?<=[.!?])\s+(?=[A-Z0-9\"'(])")
_CONTRIBUTION = re.compile(
    r"\b(we (propose|present|introduce|develop|describe)|(this|the present) (paper|work|study))\b",
    re.I,
)
_METHOD = re.compile(r"\b(method|approach|framework|architecture|algorithm|using|based on)\b", re.I)
_RESULT = re.compile(
    r"\b(outperform\w*|improv\w*|achiev\w*|state-of-the-art|surpass\w*|reduc\w*)\b", re.I
)
_LIMITATION = re.compile(
    r"\b(limitation\w*|however|future work|remain\w* (an )?(open|challeng)\w*|fail\w*)\b", re.I
)


def split_sentences(text: str) -> list[str]:
    return [s.strip() for s in _SENTENCE_SPLIT.split(text) if len(s.split()) >= 3]


class ExtractiveProfileClient:
    provider = "extractive"
    model = "extractive-v1"

    def generate_profile(self, paper: PaperSnapshot) -> LLMProfileOutput:
        sentences = split_sentences(paper.abstract or "")
        if not sentences:
            raise LLMError("abstract has no usable sentences", retryable=False)

        used: set[str] = set()

        def take(pattern: re.Pattern[str], *, needs_digit: bool = False) -> LLMClaim | None:
            # Each sentence is used for at most one field, so cards don't repeat themselves.
            for s in sentences:
                if s in used or not pattern.search(s):
                    continue
                if needs_digit and not re.search(r"\d", s):
                    continue
                used.add(s)
                return LLMClaim(text=s, evidence_quotes=[s])
            return None

        contribution = take(_CONTRIBUTION)
        opening = sentences[0]
        about = LLMClaim(text=opening, evidence_quotes=[opening])
        used.add(opening)
        method = take(_METHOD)
        flex = take(_RESULT, needs_digit=True)
        flags = [c for _ in range(2) if (c := take(_LIMITATION))]
        return LLMProfileOutput(
            about_me=about,
            main_contribution=contribution,
            method=method,
            biggest_flex=flex,
            red_flags=flags,
        )


# JSON schema the API constrains output to (structured outputs); validated again locally.
_OUTPUT_SCHEMA = anthropic.transform_schema(LLMProfileOutput)


class AnthropicProfileClient:
    provider = "anthropic"

    def __init__(
        self,
        model: str,
        effort: Literal["low", "medium", "high"],
        timeout_s: float,
        *,
        http_client: httpx2.Client | None = None,  # the SDK's HTTP stack (tests inject a mock)
        max_retries: int = 2,
    ) -> None:
        # Credentials resolve from ANTHROPIC_API_KEY (or an `ant auth login` profile).
        self._client = anthropic.Anthropic(
            timeout=timeout_s, max_retries=max_retries, http_client=http_client
        )
        self.model = model
        self._effort = effort

    def generate_profile(self, paper: PaperSnapshot) -> LLMProfileOutput:
        try:
            response = self._client.beta.messages.create(
                model=self.model,
                max_tokens=4000,
                system=SYSTEM_PROMPT,
                messages=[{"role": "user", "content": build_user_message(paper)}],
                output_config={
                    "effort": self._effort,
                    "format": {"type": "json_schema", "schema": _OUTPUT_SCHEMA},
                },
                # Server-side fallback: if the model declines, the API retries on a
                # fallback model within the same call.
                betas=["server-side-fallback-2026-07-01"],
                fallbacks="default",
            )
        except (anthropic.RateLimitError, anthropic.InternalServerError) as exc:
            raise LLMError(
                f"anthropic transient error: {type(exc).__name__}", retryable=True
            ) from exc
        except anthropic.APIConnectionError as exc:
            raise LLMError("anthropic connection error", retryable=True) from exc
        except anthropic.APIStatusError as exc:
            raise LLMError(f"anthropic API error {exc.status_code}", retryable=False) from exc

        logger.info(
            "llm.response",
            extra={
                "provider": self.provider,
                "model": response.model,
                "stop_reason": response.stop_reason,
                "input_tokens": response.usage.input_tokens,
                "output_tokens": response.usage.output_tokens,
                "anthropic_request_id": response._request_id,
            },
        )
        # Check stop_reason before reading content.
        if response.stop_reason == "refusal":
            raise LLMError("model declined to generate a profile", retryable=False)
        if response.stop_reason == "max_tokens":
            raise LLMError("model output truncated", retryable=True)
        text = next((b.text for b in response.content if b.type == "text"), "")
        try:
            return LLMProfileOutput.model_validate_json(text)
        except ValidationError as exc:
            raise LLMError("model output failed schema validation", retryable=True) from exc


def build_llm_client(settings: Settings) -> ProfileLLMClient:
    if settings.llm_provider == "anthropic":
        return AnthropicProfileClient(
            settings.llm_model, settings.llm_effort, settings.llm_timeout_s
        )
    return ExtractiveProfileClient()


def provider_identity(settings: Settings) -> tuple[str, str]:
    """(provider, model) without constructing a client; part of the profile cache key."""
    if settings.llm_provider == "anthropic":
        return "anthropic", settings.llm_model
    return ExtractiveProfileClient.provider, ExtractiveProfileClient.model
