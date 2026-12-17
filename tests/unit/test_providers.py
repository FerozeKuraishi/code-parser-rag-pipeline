import io
import json
from pathlib import Path

import pytest

from kb.config import load_config
from kb.embed.bedrock import BedrockEmbedder
from kb.embed.ollama import EmbeddingError, OllamaEmbedder
from kb.generate.ollama import OllamaGenerator
from kb.providers import create_embedder, create_generator, create_store
from kb.store.fs import FSObjectStore


@pytest.fixture
def cfg():
    return load_config(Path(__file__).parents[2] / "config/kb.yaml")


def test_default_providers_stay_local_and_bedrock_remains_disabled(cfg):
    assert cfg.embed.models["titan-v2"].enabled is False
    embedder = create_embedder(cfg)
    try:
        assert isinstance(embedder, OllamaEmbedder)
    finally:
        embedder.close()
    store = create_store(cfg)
    assert isinstance(store, FSObjectStore)
    gen = create_generator(cfg)
    try:
        assert isinstance(gen, OllamaGenerator)
    finally:
        gen.close()


def test_s3_store_rejected_until_explicitly_configured_and_enabled(cfg):
    cfg.store.kind = "s3"
    cfg.store.bucket = "demo-bucket"
    with pytest.raises(ValueError, match="local filesystem store"):
        create_store(cfg)


def test_bedrock_titan_v2_embedder_enforces_contracts_with_injected_client(cfg):
    cfg.embed.models["titan-v2"].enabled = True
    cfg.embed.active = "titan-v2"
    calls = []

    class FakeBedrockRuntime:
        def invoke_model(self, **kwargs):
            payload = json.loads(kwargs["body"])
            calls.append((kwargs["modelId"], payload))
            assert kwargs["accept"] == "application/json"
            assert kwargs["contentType"] == "application/json"
            assert payload["dimensions"] == 1024
            assert payload["normalize"] is True
            # Titan V2 must never receive Instruct: prefixes when query_instruction is None.
            assert not payload["inputText"].startswith("Instruct:")
            body = json.dumps({"embedding": [1.0] + [0.0] * 1023}).encode("utf-8")
            return {"body": io.BytesIO(body)}

    embedder = create_embedder(cfg, bedrock_client=FakeBedrockRuntime())
    assert isinstance(embedder, BedrockEmbedder)
    docs = embedder.embed_documents(["class A {}", "class B {}"])
    assert len(docs) == 2
    assert len(docs[0]) == 1024
    query_vec = embedder.embed_query("Where are owners validated?")
    assert len(query_vec) == 1024
    assert calls[-1] == (
        "amazon.titan-embed-text-v2:0",
        {"inputText": "Where are owners validated?", "dimensions": 1024, "normalize": True},
    )


def test_bedrock_embedder_rejects_oversize_or_sanitizes_remote_errors(cfg):
    cfg.embed.models["titan-v2"].enabled = True
    cfg.embed.active = "titan-v2"

    class FailingClient:
        def invoke_model(self, **kwargs):
            raise RuntimeError("aws-secret-access-key-leak source-code-snippet")

    embedder = BedrockEmbedder(cfg, client=FailingClient())
    with pytest.raises(EmbeddingError) as exc:
        embedder.embed_documents(["valid text"])
    assert "secret" not in str(exc.value)
    assert "source-code" not in str(exc.value)

    # Character limit guard (45,000 chars) rejects dense input before calling Bedrock.
    cfg.embed.models["titan-v2"].max_tokens = 100_000
    with pytest.raises(EmbeddingError, match="character|budget"):
        embedder.embed_documents(["x" * 45_001])
