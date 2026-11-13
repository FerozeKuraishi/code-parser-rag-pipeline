"""Local-worker embedding client with reviewed ownership, config and batch handling."""

import httpx

from kb.config import Config
from kb.embed.vectors import normalize_embeddings
from kb.tokens import token_count


class EmbeddingError(RuntimeError):
    pass


class OllamaEmbedder:
    def __init__(self, config: Config, client: httpx.Client | None = None):
        self.model = config.embed.active
        self.settings = config.embed.models[self.model]
        if self.settings.provider != "ollama":
            raise EmbeddingError("This provider implements local Ollama embeddings only")
        self._owned = client is None
        self._client = client or httpx.Client(
            base_url=config.ollama_url, timeout=httpx.Timeout(180, connect=20), trust_env=False
        )

    def close(self):
        if self._owned:
            self._client.close()

    def __enter__(self):
        return self

    def __exit__(self, *exc):
        self.close()

    def embed_documents(self, texts: list[str]) -> list[list[float]]:
        for text in texts:
            if not isinstance(text, str) or not text.strip():
                raise EmbeddingError("Document text must be nonempty")
            if token_count(text) > self.settings.max_tokens:
                raise EmbeddingError("Embedding input exceeds configured token budget")
        vectors = []
        for offset in range(0, len(texts), 32):
            batch = texts[offset : offset + 32]
            try:
                response = self._client.post(
                    "/api/embed",
                    json={
                        "model": self.model,
                        "input": batch,
                        "truncate": False,
                        "dimensions": self.settings.dims,
                        "options": {"num_ctx": self.settings.max_tokens},
                        "keep_alive": "5m",
                    },
                )
                response.raise_for_status()
                vectors.extend(
                    normalize_embeddings(
                        response.json()["embeddings"], count=len(batch), dims=self.settings.dims
                    )
                )
            except (httpx.HTTPError, ValueError, KeyError, TypeError, OverflowError):
                raise EmbeddingError(
                    "Embedding request failed or returned invalid vectors"
                ) from None
        return vectors

    def embed_query(self, query: str) -> list[float]:
        if not isinstance(query, str) or not query.strip():
            raise EmbeddingError("Query must not be empty")
        instruction = self.settings.query_instruction
        prepared = f"Instruct: {instruction}\nQuery: {query}" if instruction else query
        return self.embed_documents([prepared])[0]
