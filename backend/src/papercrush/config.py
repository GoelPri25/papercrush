from functools import lru_cache
from typing import Literal

from pydantic import SecretStr
from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    """Runtime configuration. Every field can be set via a PAPERCRUSH_* env var."""

    model_config = SettingsConfigDict(env_prefix="PAPERCRUSH_", env_file=".env", extra="ignore")

    database_url: str = "postgresql+psycopg://papercrush:papercrush@localhost:5433/papercrush"

    # OpenAlex (free, no account required). mailto/api_key are optional politeness/quota settings.
    openalex_base_url: str = "https://api.openalex.org"
    openalex_mailto: str | None = None
    openalex_api_key: SecretStr | None = None
    openalex_timeout_s: float = 10.0
    openalex_max_retries: int = 3
    openalex_requests_per_second: float = 5.0

    # Profile generation. "extractive" is deterministic, offline and free (default);
    # "anthropic" calls the Claude API and needs ANTHROPIC_API_KEY (opt-in, paid).
    llm_provider: Literal["extractive", "anthropic"] = "extractive"
    llm_model: str = "claude-opus-5-5"
    llm_effort: Literal["low", "medium", "high"] = "low"
    llm_timeout_s: float = 90.0

    # Recommendations. Embeddings come from a local Ollama server (free, no account);
    # "none" (or Ollama being down) falls back to lexical ranking.
    embedding_provider: Literal["ollama", "none"] = "ollama"
    ollama_url: str = "http://localhost:11434"
    embedding_model: str = "nomic-embed-text"
    embedding_dim: int = 768
    embedding_timeout_s: float = 20.0

    # Search LLM (query planning with tool calls + relevance reranking). Any
    # OpenAI-compatible endpoint: Groq / Hugging Face router (free tiers, need a key) or a
    # local Ollama (http://localhost:11434/v1, no key). Unset = off; decks work without it.
    search_llm_base_url: str | None = None
    search_llm_api_key: SecretStr | None = None
    # Plans searches. On Groq, qwen3.8-27b makes several parallel tool calls in one turn;
    # gpt-oss models tend to make a single call.
    search_llm_model: str = "qwen/qwen3.8-27b"
    # Grades candidates. A different model than the planner also doubles the free tier,
    # since Groq counts tokens per model. Unset = same model as the planner.
    search_llm_judge_model: str | None = "openai/gpt-oss-120b"
    search_llm_timeout_s: float = 12.0
    # Hidden "thinking" per call: fewer tokens = faster. On Groq, qwen accepts "none" and
    # gpt-oss "low"/"medium"/"high". Unset = the provider's default (sent nothing).
    search_llm_reasoning_effort: str | None = None
    search_llm_judge_reasoning_effort: str | None = None
    search_llm_max_rounds: int = 1
    search_llm_rerank_top: int = 30
    # Card fact sheets (task / method / data / beats...), written by the search LLM endpoint
    # in the background and verified against the abstract. Its own model = its own free-tier
    # token quota; ~700 tokens a paper, so about 9 papers a minute on Groq's free tier.
    profile_facts_model: str | None = "openai/gpt-oss-20b"
    profile_facts_reasoning_effort: str | None = "low"
    profile_facts_per_minute: float = 9.0
    # Longest "rate limited, retry in N s" the search agent / judge will wait out once.
    search_llm_max_wait_s: float = 20.0
    # Used in turn when the model above is over its free daily quota (same checks).
    profile_facts_fallback_models: list[str] = ["openai/gpt-oss-120b", "qwen/qwen3.8-27b"]
    profile_facts_max_attempts: int = 3
    # Missing abstracts: look them up on Semantic Scholar (free, no account; a free key
    # raises the shared rate limit) or read them from the open-access PDF.
    abstract_rescue_enabled: bool = True
    semantic_scholar_api_key: SecretStr | None = None
    semantic_scholar_requests_per_second: float = 1.0
    abstract_rescue_timeout_s: float = 10.0
    abstract_rescue_max_attempts: int = 3
    # Browser origins allowed to call the API (Expo web dev server). The phone app is not a
    # browser and needs no CORS. JSON list in the env var, e.g. '["https://app.example"]'.
    cors_origins: list[str] = [
        "http://localhost:8081",
        "http://localhost:8082",
        "http://localhost:19006",
        "http://127.0.0.1:8081",
        "http://127.0.0.1:8082",
    ]

    worker_poll_interval_s: float = 2.0
    worker_batch_size: int = 8
    # Jobs run in parallel: each waits mostly on OpenAlex (family tree), not on CPU.
    worker_concurrency: int = 4
    worker_max_attempts: int = 3
    worker_stale_after_s: int = 600

    log_level: str = "INFO"
    log_json: bool = True


@lru_cache
def get_settings() -> Settings:
    return Settings()
