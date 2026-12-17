"""Bedrock Titan Text Embeddings V2 adapter (`amazon.titan-embed-text-v2:0`).

Remains disabled unless explicitly enabled in configuration. Uses single-text synchronous
InvokeModel with bounded thread concurrency and adaptive retries, or an injected client in tests.
"""

import json
from concurrent.futures import ThreadPoolExecutor

from kb.config import Config
from kb.embed.ollama import EmbeddingError
from kb.embed.vectors import normalize_embeddings
from kb.tokens import token_count

MAX_TITAN_CHARS = 45_000


class BedrockEmbedder:
    def __init__(self, config: Config, *, client=None, max_workers: int = 8):
        self.model = config.embed.active
        self.settings = config.embed.models[self.model]
        if self.settings.provider != "bedrock" or not self.settings.enabled:
            raise EmbeddingError("Bedrock embedder requires an enabled bedrock model")
        if not self.settings.model_id:
            raise EmbeddingError("Bedrock embedder requires model_id")
        self.max_workers = max(1, min(max_workers, 32))
        if client is None:
            try:
                import boto3
                from botocore.config import Config as BotoConfig
            except ImportError:
                raise EmbeddingError(
                    "boto3 is required when Bedrock embeddings are enabled"
                ) from None
            client = boto3.client(
                "bedrock-runtime",
                config=BotoConfig(
                    connect_timeout=20,
                    read_timeout=120,
                    retries={"max_attempts": 8, "mode": "adaptive"},
                ),
            )
        self._client = client

    def close(self):
        pass

    def __enter__(self):
        return self

    def __exit__(self, *exc):
        self.close()

    def _invoke_one(self, text: str) -> list[float]:
        payload = {
            "inputText": text,
            "dimensions": self.settings.dims,
            "normalize": True,
        }
        try:
            response = self._client.invoke_model(
                modelId=self.settings.model_id,
                contentType="application/json",
                accept="application/json",
                body=json.dumps(payload).encode("utf-8"),
            )
            raw = response["body"].read()
            parsed = json.loads(raw)
            return normalize_embeddings([parsed["embedding"]], count=1, dims=self.settings.dims)[0]
        except Exception:
            # Never propagate SDK exception details that could echo source or credentials.
            raise EmbeddingError(
                "Bedrock embedding request failed or returned invalid vectors"
            ) from None

    def embed_documents(self, texts: list[str]) -> list[list[float]]:
        if not texts:
            return []
        for text in texts:
            if not isinstance(text, str) or not text.strip():
                raise EmbeddingError("Document text must be nonempty")
            if len(text) > MAX_TITAN_CHARS:
                raise EmbeddingError("Embedding input exceeds Titan character budget")
            if token_count(text) > self.settings.max_tokens:
                raise EmbeddingError("Embedding input exceeds configured token budget")
        if len(texts) == 1 or self.max_workers == 1:
            return [self._invoke_one(t) for t in texts]
        with ThreadPoolExecutor(max_workers=min(self.max_workers, len(texts))) as pool:
            return list(pool.map(self._invoke_one, texts))

    def embed_query(self, query: str) -> list[float]:
        if not isinstance(query, str) or not query.strip():
            raise EmbeddingError("Query must not be empty")
        instruction = self.settings.query_instruction
        prepared = f"Instruct: {instruction}\nQuery: {query}" if instruction else query
        return self.embed_documents([prepared])[0]
