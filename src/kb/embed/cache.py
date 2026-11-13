"""Shared resumable vector preparation for ingestion and model changes."""

import hashlib
import json

import psycopg

from kb.embed.ollama import OllamaEmbedder
from kb.embed.vectors import normalize_embeddings


def prepare_vectors(config, repo, chunks, store, *, embedder=None):
    model = config.embed.active
    model_key = hashlib.sha256(model.encode()).hexdigest()[:24]
    vectors, missing = {}, []
    for chunk in chunks:
        try:
            cached = store.read_json(f"cache/embeddings/{model_key}/{chunk.content_hash}.json")
            if cached["model"] != model or cached["hash"] != chunk.content_hash:
                raise ValueError("Invalid cache key")
            vectors[chunk.chunk_id] = normalize_embeddings([cached["vector"]], count=1, dims=1024)[
                0
            ]
        except (OSError, ValueError, KeyError, TypeError):
            missing.append(chunk)
    if missing:
        with psycopg.connect(config.db_url, connect_timeout=20) as conn:
            saved = conn.execute(
                """SELECT e.chunk_id,e.content_hash,e.embedding::text
                FROM kb_embedding e JOIN kb_chunk c ON c.chunk_id=e.chunk_id
                WHERE c.repo=%s AND e.embed_model=%s AND e.chunk_id=ANY(%s)""",
                (repo, model, [chunk.chunk_id for chunk in missing]),
            ).fetchall()
        database_vectors = {(cid, bytes(digest).hex()): vector for cid, digest, vector in saved}
        pending = []
        for chunk in missing:
            cached = database_vectors.get((chunk.chunk_id, chunk.content_hash))
            if cached is None:
                pending.append(chunk)
            else:
                vector = normalize_embeddings([json.loads(cached)], count=1, dims=1024)[0]
                vectors[chunk.chunk_id] = vector
                store.write_json(
                    f"cache/embeddings/{model_key}/{chunk.content_hash}.json",
                    {"model": model, "hash": chunk.content_hash, "vector": vector},
                )
        missing = pending
    owned = embedder is None
    if missing and embedder is None:
        embedder = OllamaEmbedder(config)
    try:
        for offset in range(0, len(missing), 32):
            batch = missing[offset : offset + 32]
            generated = normalize_embeddings(
                embedder.embed_documents([chunk.embed_text for chunk in batch]),
                count=len(batch),
                dims=1024,
            )
            for chunk, vector in zip(batch, generated, strict=True):
                vectors[chunk.chunk_id] = vector
                store.write_json(
                    f"cache/embeddings/{model_key}/{chunk.content_hash}.json",
                    {"model": model, "hash": chunk.content_hash, "vector": vector},
                )
    finally:
        if owned and embedder is not None:
            embedder.close()
    return vectors, missing, model_key
