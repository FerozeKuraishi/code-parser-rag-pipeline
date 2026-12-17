"""Provider factories keeping local services as the default and cloud adapters behind config."""

from kb.config import Config
from kb.embed.ollama import EmbeddingError, OllamaEmbedder
from kb.generate.ollama import OllamaGenerator
from kb.store.fs import FSObjectStore


def create_store(config: Config):
    if getattr(config.store, "kind", "fs") == "fs":
        return FSObjectStore(config.store.root)
    raise ValueError("Only the local filesystem store is enabled in this runtime")


def create_embedder(config: Config, *, http_client=None, bedrock_client=None):
    active = config.embed.active
    if active not in config.embed.models:
        raise ValueError("Unconfigured embedding model")
    settings = config.embed.models[active]
    if not settings.enabled:
        raise EmbeddingError("Active embedding model is disabled")
    if settings.provider == "ollama":
        return OllamaEmbedder(config, client=http_client)
    if settings.provider == "bedrock":
        from kb.embed.bedrock import BedrockEmbedder

        return BedrockEmbedder(config, client=bedrock_client)
    raise ValueError("Unsupported embedding provider")


def create_generator(config: Config):
    if config.generate.provider == "ollama":
        return OllamaGenerator(config)
    raise ValueError("Unsupported generation provider")


def create_reranker(config: Config):
    from kb.retrieve.rerank import CrossEncoderReranker

    return CrossEncoderReranker(config)
