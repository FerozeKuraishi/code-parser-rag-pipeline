"""Shared resumable vector preparation for ingestion and model changes."""

import hashlib
import json

import psycopg

from kb.embed.ollama import OllamaEmbedder
from kb.embed.vectors import normalize_embeddings
from kb.providers import create_embedder


def prepare_vectors(config, repo, chunks, store, *, embedder=None):
    model = config.embed.active
    dims = config.embed.models[model].dims
    model_key = hashlib.sha256(model.encode()).hexdigest()[:24]
    vectors, missing = {}, []
    if chunks:
        unique_hashes = list({bytes.fromhex(chunk.content_hash) for chunk in chunks})
        with psycopg.connect(config.db_url, connect_timeout=20) as conn:
            saved = conn.execute(
                """SELECT DISTINCT ON (e.content_hash) e.content_hash, e.embedding::text
                FROM kb_embedding e
                WHERE e.embed_model=%s AND e.content_hash=ANY(%s)
                ORDER BY e.content_hash, e.is_current DESC""",
                (model, unique_hashes),
            ).fetchall()
        db_by_hash = {
            bytes(digest).hex(): normalize_embeddings([json.loads(vec)], count=1, dims=dims)[0]
            for digest, vec in saved
        }
        for chunk in chunks:
            found = db_by_hash.get(chunk.content_hash)
            if found is not None:
                vectors[chunk.chunk_id] = found
            else:
                missing.append(chunk)
    if missing and config.store.kind == "fs":
        pending = []
        for chunk in missing:
            try:
                cached = store.read_json(f"cache/embeddings/{model_key}/{chunk.content_hash}.json")
                if cached["model"] != model or cached["hash"] != chunk.content_hash:
                    raise ValueError("Invalid cache key")
                vectors[chunk.chunk_id] = normalize_embeddings(
                    [cached["vector"]], count=1, dims=dims
                )[0]
            except (OSError, ValueError, KeyError, TypeError):
                pending.append(chunk)
        missing = pending
    owned = embedder is None
    if missing and embedder is None:
        if config.embed.models[model].provider == "ollama":
            embedder = OllamaEmbedder(config)
        else:
            embedder = create_embedder(config)
    try:
        for offset in range(0, len(missing), 32):
            batch = missing[offset : offset + 32]
            generated = normalize_embeddings(
                embedder.embed_documents([chunk.embed_text for chunk in batch]),
                count=len(batch),
                dims=dims,
            )
            for chunk, vector in zip(batch, generated, strict=True):
                vectors[chunk.chunk_id] = vector
                if config.store.kind == "fs":
                    store.write_json(
                        f"cache/embeddings/{model_key}/{chunk.content_hash}.json",
                        {"model": model, "hash": chunk.content_hash, "vector": vector},
                    )
    finally:
        if owned and embedder is not None:
            embedder.close()
    return vectors, missing, model_key
