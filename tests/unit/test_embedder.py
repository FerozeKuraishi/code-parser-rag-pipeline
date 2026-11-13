import json
from pathlib import Path

import httpx
import pytest

from kb.config import load_config
from kb.embed.ollama import EmbeddingError, OllamaEmbedder


@pytest.fixture
def cfg():
    return load_config(Path(__file__).parents[2] / "config/kb.yaml")


def test_batches_documents_without_query_instruction(cfg):
    seen = []

    def handler(request):
        payload = json.loads(request.content)
        seen.append(payload)
        assert payload["truncate"] is False
        assert payload["dimensions"] == 1024
        return httpx.Response(200, json={"embeddings": [[1.0] * 1024 for _ in payload["input"]]})

    with httpx.Client(base_url=cfg.ollama_url, transport=httpx.MockTransport(handler)) as client:
        embedder = OllamaEmbedder(cfg, client=client)
        vectors = embedder.embed_documents([f"document {i}" for i in range(42)])
        assert len(vectors) == 42
        assert sum(v * v for v in vectors[0]) == pytest.approx(1)
        assert [len(p["input"]) for p in seen] == [32, 10]
        assert seen[0]["input"][0] == "document 0"
        embedder.close()
        assert not client.is_closed


def test_query_instruction_is_only_added_to_queries(cfg):
    seen = []

    def handler(request):
        seen.append(json.loads(request.content))
        return httpx.Response(200, json={"embeddings": [[0.1] * 1024]})

    with httpx.Client(base_url=cfg.ollama_url, transport=httpx.MockTransport(handler)) as client:
        embedder = OllamaEmbedder(cfg, client=client)
        assert len(embedder.embed_query("Where are visits saved?")) == 1024
        assert seen[0]["input"][0].startswith("Instruct: ")
        assert "\nQuery: Where are visits saved?" in seen[0]["input"][0]


def test_http_failures_are_sanitized(cfg):
    def handler(request):
        return httpx.Response(500, text="private source and secret")

    with httpx.Client(base_url=cfg.ollama_url, transport=httpx.MockTransport(handler)) as client:
        with pytest.raises(EmbeddingError) as error:
            OllamaEmbedder(cfg, client=client).embed_documents(["document"])
        assert "private source" not in str(error.value)
        assert "secret" not in str(error.value)


def test_oversize_input_fails_without_http(cfg):
    def handler(request):
        raise AssertionError("Oversize input reached Ollama")

    cfg.embed.models[cfg.embed.active].max_tokens = 10
    with httpx.Client(base_url=cfg.ollama_url, transport=httpx.MockTransport(handler)) as client:
        with pytest.raises(EmbeddingError):
            OllamaEmbedder(cfg, client=client).embed_documents(["word " * 200])


def test_empty_batch_makes_no_request(cfg):
    def handler(request):
        raise AssertionError("Empty input reached Ollama")

    with httpx.Client(base_url=cfg.ollama_url, transport=httpx.MockTransport(handler)) as client:
        assert OllamaEmbedder(cfg, client=client).embed_documents([]) == []
