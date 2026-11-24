"""Text embeddings for recommendations.

Default: a local Ollama server running ``nomic-embed-text`` (open weights, free, no
account). Embeddings are cached per paper in ``paper_embeddings`` (pgvector). If the
embedder is unavailable, callers fall back to lexical ranking; nothing blocks on it.
"""

import hashlib
import logging
import math
from collections.abc import Sequence
from typing import Literal, Protocol

import httpx

from papercrush.config import Settings

logger = logging.getLogger(__name__)

EmbedKind = Literal["query", "document"]
# nomic-embed-text is trained with task prefixes.
_PREFIX: dict[str, dict[EmbedKind, str]] = {
    "nomic-embed-text": {"query": "search_query: ", "document": "search_document: "},
}
MAX_DOC_CHARS = 2000
BATCH_SIZE = 32


class EmbeddingUnavailable(Exception):
    """The embedder could not produce vectors (down, timeout, bad response)."""


class Embedder(Protocol):
    model: str
    dim: int

    def embed(self, texts: Sequence[str], kind: EmbedKind) -> list[list[float]]: ...


class OllamaEmbedder:
    def __init__(
        self,
        base_url: str,
        model: str,
        dim: int,
        timeout_s: float = 20.0,
        http_client: httpx.Client | None = None,
    ) -> None:
        self.model = model
        self.dim = dim
        self._url = base_url.rstrip("/") + "/api/embed"
        self._http = http_client or httpx.Client(timeout=httpx.Timeout(timeout_s, connect=2.0))

    def embed(self, texts: Sequence[str], kind: EmbedKind) -> list[list[float]]:
        prefix = _PREFIX.get(self.model, {}).get(kind, "")
        out: list[list[float]] = []
        for i in range(0, len(texts), BATCH_SIZE):
            batch = [prefix + t[:MAX_DOC_CHARS] for t in texts[i : i + BATCH_SIZE]]
            try:
                resp = self._http.post(self._url, json={"model": self.model, "input": batch})
            except httpx.HTTPError as exc:
                raise EmbeddingUnavailable(f"ollama unreachable: {type(exc).__name__}") from exc
            if resp.status_code != 200:
                raise EmbeddingUnavailable(f"ollama returned {resp.status_code}")
            vectors = resp.json().get("embeddings")
            if not isinstance(vectors, list) or len(vectors) != len(batch):
                raise EmbeddingUnavailable("ollama returned an unexpected payload")
            for v in vectors:
                if not isinstance(v, list) or len(v) != self.dim:
                    raise EmbeddingUnavailable(f"expected {self.dim}-d vectors from {self.model}")
                out.append([float(x) for x in v])
        return out

    def close(self) -> None:
        self._http.close()


class DisabledEmbedder:
    model = "none"
    dim = 0

    def embed(self, texts: Sequence[str], kind: EmbedKind) -> list[list[float]]:
        raise EmbeddingUnavailable("embeddings disabled")


def embedder_from_settings(settings: Settings) -> Embedder:
    if settings.embedding_provider == "none":
        return DisabledEmbedder()
    return OllamaEmbedder(
        settings.ollama_url,
        settings.embedding_model,
        settings.embedding_dim,
        settings.embedding_timeout_s,
    )


def document_text(title: str, abstract: str | None, topics: Sequence[str]) -> str:
    parts = [title]
    if topics:
        parts.append("Topics: " + ", ".join(topics[:5]))
    if abstract:
        parts.append(abstract)
    return "\n".join(parts)


def text_hash(model: str, text: str) -> str:
    return hashlib.sha256(f"{model}\n{text}".encode()).hexdigest()


def cosine(a: Sequence[float], b: Sequence[float]) -> float:
    dot = math.sumprod(a, b)  # C-speed dot product (Python 3.12+); raises on length mismatch
    na = math.sqrt(math.sumprod(a, a))
    nb = math.sqrt(math.sumprod(b, b))
    return dot / (na * nb) if na and nb else 0.0
