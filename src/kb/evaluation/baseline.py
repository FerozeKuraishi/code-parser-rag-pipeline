"""Naive 1000-character vector baseline, isolated from the production index."""

import hashlib

import psycopg

from kb.embed.vectors import normalize_embeddings
from kb.scan import verify_scanned
from kb.store.fs import FSObjectStore


def fixed_documents(repo: str, sha: str, path: str, text: str, source_rows) -> list[dict]:
    documents = []
    for offset in range(0, len(text), 1000):
        content = text[offset : offset + 1000]
        if not content.strip():
            continue
        start = text[:offset].count("\n") + 1
        end = text[: offset + len(content)].count("\n") + int(not content.endswith("\n"))
        end = max(start, end)
        documents.append(
            {
                "nkey": f"baseline:{repo}:{path}:{offset}",
                "citation": f"{repo}@{sha}:{path}#L{start}-L{end}",
                "content": content,
                "source_nkeys": sorted(
                    {key for key, first, last in source_rows if first <= end and last >= start}
                ),
            }
        )
    return documents


class FixedBaseline:
    def __init__(self, config, corpus: dict[str, str], groups: list[str], embedder):
        self.embedder = embedder
        store = FSObjectStore(config.store.root)
        with psycopg.connect(config.reader_db_url, connect_timeout=20) as conn:
            conn.execute("SELECT set_config('kb.groups',%s,true)", (",".join(groups),))
            rows = conn.execute(
                """
                SELECT repo,commit_sha,path,nkey,start_line,end_line FROM kb_chunk
                WHERE is_current AND layer=1 AND source_type='code' AND repo=ANY(%s)
                ORDER BY repo,path,start_line,nkey
            """,
                (list(corpus),),
            ).fetchall()
        grouped = {}
        for repo, sha, path, key, start, end in rows:
            if corpus[repo] != sha:
                raise ValueError("Index does not match the evaluation corpus lock")
            grouped.setdefault((repo, sha, path), []).append((key, start, end))
        for repo, sha in corpus.items():
            verify_scanned(
                store.path(f"raw/{repo}/{sha}"), config.project_root / "config/gitleaks.toml"
            )
        self.documents = []
        self.vectors = []
        missing = []
        for (repo, sha, path), source_rows in grouped.items():
            text = store.path(f"raw/{repo}/{sha}/{path}").read_text(encoding="utf-8")
            for doc in fixed_documents(repo, sha, path, text, source_rows):
                digest = hashlib.sha256(
                    (config.embed.active + "\0" + doc["content"]).encode()
                ).hexdigest()
                key = f"eval-cache/fixed/{digest}.json"
                self.documents.append(doc)
                self.vectors.append(None)
                try:
                    record = store.read_json(key)
                    if record["digest"] != digest:
                        raise ValueError("Cache key mismatch")
                    self.vectors[-1] = normalize_embeddings([record["vector"]], count=1, dims=1024)[
                        0
                    ]
                except (OSError, ValueError, KeyError, TypeError):
                    missing.append((len(self.documents) - 1, key, digest))
        for offset in range(0, len(missing), 32):
            batch = missing[offset : offset + 32]
            vectors = embedder.embed_documents([self.documents[i]["content"] for i, _, _ in batch])
            vectors = normalize_embeddings(vectors, count=len(batch), dims=1024)
            for (index, key, digest), vector in zip(batch, vectors, strict=True):
                self.vectors[index] = vector
                store.write_json(key, {"digest": digest, "vector": vector})

    def search(self, question: str, *, repo: str, k=10) -> list[dict]:
        vector = self.embedder.embed_query(question)
        ranked = []
        for index, (doc, doc_vector) in enumerate(zip(self.documents, self.vectors, strict=True)):
            if doc["citation"].split("@", 1)[0] != repo:
                continue
            score = sum(a * b for a, b in zip(vector, doc_vector, strict=True))
            ranked.append((score, index))
        ranked.sort(key=lambda item: (-item[0], item[1]))
        return [
            {key: value for key, value in self.documents[index].items() if key != "content"}
            for _, index in ranked[:k]
        ]
