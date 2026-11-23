import json

import httpx
import pytest
import respx

from papercrush.embeddings import (
    DisabledEmbedder,
    EmbeddingUnavailable,
    OllamaEmbedder,
    cosine,
    document_text,
)

URL = "http://ollama.test"


@respx.mock
def test_ollama_embedder_batches_and_prefixes() -> None:
    seen: list[list[str]] = []

    def handler(request: httpx.Request) -> httpx.Response:
        body = json.loads(request.content)
        assert body["model"] == "nomic-embed-text"
        seen.append(body["input"])
        return httpx.Response(200, json={"embeddings": [[0.1, 0.2, 0.3]] * len(body["input"])})

    respx.post(f"{URL}/api/embed").mock(side_effect=handler)
    emb = OllamaEmbedder(URL, "nomic-embed-text", 3)
    out = emb.embed([f"doc {i}" for i in range(40)], "document")
    assert len(out) == 40
    assert [len(b) for b in seen] == [32, 8]
    assert seen[0][0] == "search_document: doc 0"
    emb.embed(["what"], "query")
    assert seen[-1] == ["search_query: what"]


@respx.mock
def test_ollama_failures_raise_embedding_unavailable() -> None:
    emb = OllamaEmbedder(URL, "nomic-embed-text", 3)
    respx.post(f"{URL}/api/embed").mock(side_effect=httpx.ConnectError("down"))
    with pytest.raises(EmbeddingUnavailable):
        emb.embed(["x"], "query")
    respx.post(f"{URL}/api/embed").mock(
        return_value=httpx.Response(200, json={"embeddings": [[1.0]]})
    )
    with pytest.raises(EmbeddingUnavailable, match="3-d"):
        emb.embed(["x"], "query")
    respx.post(f"{URL}/api/embed").mock(
        return_value=httpx.Response(404, json={"error": "model not found"})
    )
    with pytest.raises(EmbeddingUnavailable):
        emb.embed(["x"], "query")


def test_disabled_embedder_and_helpers() -> None:
    with pytest.raises(EmbeddingUnavailable):
        DisabledEmbedder().embed(["x"], "query")
    assert cosine([1, 0], [1, 0]) == pytest.approx(1.0)
    assert cosine([1, 0], [0, 1]) == pytest.approx(0.0)
    assert cosine([0, 0], [1, 0]) == 0.0
    assert document_text("T", None, ["A", "B"]) == "T\nTopics: A, B"
