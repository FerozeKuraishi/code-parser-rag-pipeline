"""Run a frozen development set against isolated fixed/vector/hybrid variants."""

import fnmatch
import hashlib
import time
from collections import Counter
from contextlib import ExitStack, contextmanager
from pathlib import Path

import psycopg
import yaml
from filelock import FileLock
from psycopg.types.json import Jsonb

from kb.embed.ollama import OllamaEmbedder
from kb.evaluation.baseline import FixedBaseline
from kb.evaluation.metrics import score_question, summarize
from kb.policy import publication_matches, source_policy
from kb.retrieve.hybrid import search_code
from kb.store.fs import FSObjectStore

BASE_VARIANTS = ("baseline-fixed", "ast-vector", "ast-hybrid", "ast-hybrid-symbols")
VARIANTS = BASE_VARIANTS + ("ast-hybrid-summary", "ast-hybrid-rerank")


def load_questions(config, golden: Path, groups: list[str]):
    golden_bytes = golden.read_bytes()
    questions = yaml.safe_load(golden_bytes)
    lock_path = golden.with_name("corpus-lock.yaml")
    lock_bytes = lock_path.read_bytes()
    corpus = yaml.safe_load(lock_bytes)
    if (
        not isinstance(questions, list)
        or not questions
        or not isinstance(corpus, dict)
        or not corpus
    ):
        raise ValueError("Evaluation needs questions and a corpus lock")
    ids = set()
    for q in questions:
        if (
            not isinstance(q, dict)
            or not q.get("id")
            or q["id"] in ids
            or not isinstance(q.get("question"), str)
            or not q["question"].strip()
            or q.get("repo") not in corpus
        ):
            raise ValueError("Invalid or duplicate golden question")
        ids.add(q["id"])
        score_question(q, [])  # Fail before inference if there is no ground truth.
    with psycopg.connect(config.reader_db_url, connect_timeout=20) as conn:
        conn.execute("SELECT set_config('kb.groups',%s,true)", (",".join(groups),))
        indexed = dict(
            conn.execute(
                "SELECT repo,last_indexed_sha FROM kb_repo WHERE repo=ANY(%s)", (list(corpus),)
            )
        )
        if any(indexed.get(repo) != sha for repo, sha in corpus.items()):
            raise ValueError("Indexed commits differ from the evaluation corpus lock")
        rows = conn.execute(
            "SELECT repo,nkey,path FROM kb_chunk WHERE is_current AND repo=ANY(%s)", (list(corpus),)
        ).fetchall()
    for question in questions:
        visible = [row for row in rows if row[0] == question["repo"]]
        keys = {row[1] for row in visible}
        paths = {row[2] for row in visible}
        if not any(key in keys for key in question.get("expect_any", [])) and not any(
            fnmatch.fnmatchcase(path, pattern)
            for path in paths
            for pattern in question.get("expect_paths", [])
        ):
            raise ValueError("Golden target is unavailable under the corpus lock and caller groups")
    digest = hashlib.sha256(golden_bytes + b"\0" + lock_bytes).hexdigest()
    return questions, corpus, digest


@contextmanager
def pinned_corpus(config, corpus):
    # Session locks block publication, while model calls run without a write transaction.
    with ExitStack() as stack:
        store = FSObjectStore(config.store.root)
        for repo in sorted(corpus):
            path = store.path(f".locks/{repo}.lock")
            path.parent.mkdir(parents=True, exist_ok=True)
            stack.enter_context(FileLock(path, timeout=30))
        guard = stack.enter_context(
            psycopg.connect(config.db_url, connect_timeout=20, autocommit=True)
        )
        guard.execute("SET statement_timeout='30s'")
        for repo in sorted(corpus):
            guard.execute("SELECT pg_advisory_lock(hashtext(%s))", (repo,))
        indexed = dict(
            guard.execute(
                "SELECT repo,last_indexed_sha FROM kb_repo WHERE repo=ANY(%s)", (list(corpus),)
            )
        )
        if any(indexed.get(repo) != sha for repo, sha in corpus.items()):
            raise ValueError("Indexed commits differ from the evaluation corpus lock")
        policy = source_policy(config)
        if any(not publication_matches(store, repo, sha, policy) for repo, sha in corpus.items()):
            raise ValueError("Source policy changed; run sync or ingest before evaluation")
        yield


def index_provenance(config, corpus, groups):
    with psycopg.connect(config.reader_db_url, connect_timeout=20) as conn:
        conn.execute("SELECT set_config('kb.groups',%s,true)", (",".join(groups),))
        rows = conn.execute(
            "SELECT chunk_id,content_hash,layer,generator_model,prompt_version "
            "FROM kb_chunk WHERE is_current AND repo=ANY(%s) ORDER BY chunk_id",
            (list(corpus),),
        ).fetchall()
    digest = hashlib.sha256()
    generators = Counter()
    for cid, content_hash, layer, model, prompt in rows:
        digest.update(cid.encode() + b"\0" + bytes(content_hash) + b"\0")
        digest.update(str((layer, model, prompt)).encode() + b"\0")
        if layer == 2:
            generators[model, prompt] += 1
    return {
        "index_sha256": digest.hexdigest(),
        "chunks": len(rows),
        "summary_generators": [
            {"model": model, "prompt_version": prompt, "count": count}
            for (model, prompt), count in sorted(
                generators.items(), key=lambda item: (item[0][0] or "", item[0][1] or "")
            )
        ],
    }


def run_evaluation(
    config,
    *,
    variant: str | None = None,
    golden: Path | None = None,
    groups: list[str] | None = None,
    progress=None,
) -> list[dict]:
    variants = [variant] if variant else list(BASE_VARIANTS)
    if any(name not in VARIANTS for name in variants):
        raise ValueError("Unsupported evaluation variant")
    groups = config.acl.default_groups if groups is None else groups
    if not groups or any(not g.strip() or "," in g for g in groups):
        raise ValueError("Evaluation needs valid caller groups")
    golden = golden or config.project_root / "eval/golden.yaml"
    questions, corpus, digest = load_questions(config, golden, groups)
    implementation = hashlib.sha256()
    for file in (
        Path(__file__),
        Path(__file__).with_name("baseline.py"),
        Path(__file__).with_name("metrics.py"),
        Path(__file__).parents[1] / "retrieve/hybrid.py",
        Path(__file__).parents[1] / "retrieve/keywords.py",
        Path(__file__).parents[1] / "retrieve/vector.py",
        Path(__file__).parents[1] / "retrieve/results.py",
        Path(__file__).parents[1] / "retrieve/rerank.py",
        Path(__file__).parents[1] / "enrich/summarize.py",
        Path(__file__).parents[1] / "embed/ollama.py",
        Path(__file__).parents[1] / "embed/vectors.py",
        Path(__file__).parents[1] / "policy.py",
        Path(__file__).parents[1] / "parse/java.py",
        Path(__file__).parents[1] / "models.py",
    ):
        implementation.update(file.read_bytes())
        implementation.update(b"\0")
    reports = []
    store = FSObjectStore(config.store.root)
    with pinned_corpus(config, corpus), OllamaEmbedder(config) as embedder:
        locked_questions, locked_corpus, locked_digest = load_questions(config, golden, groups)
        if locked_corpus != corpus or locked_digest != digest:
            raise ValueError("Golden inputs changed while acquiring corpus locks; retry")
        questions = locked_questions
        provenance = index_provenance(config, corpus, groups)
        fixed = None
        if "baseline-fixed" in variants:
            if progress:
                progress("Preparing isolated fixed-character baseline embeddings")
            fixed = FixedBaseline(config, corpus, groups, embedder)
        # All variants start with the local embedding model warm. Document-build time is separate.
        embedder.embed_query("code retrieval evaluation warmup")
        for name in variants:
            variant_config = config.model_copy(deep=True)
            variant_config.search.include_summaries = name == "ast-hybrid-summary"
            variant_config.rerank.enabled = name == "ast-hybrid-rerank"
            reranker = None
            if variant_config.search.include_summaries:
                with psycopg.connect(config.reader_db_url, connect_timeout=20) as conn:
                    conn.execute("SELECT set_config('kb.groups',%s,true)", (",".join(groups),))
                    if (
                        conn.execute(
                            "SELECT 1 FROM kb_chunk WHERE is_current AND layer=2 "
                            "AND repo=ANY(%s) LIMIT 1",
                            (list(corpus),),
                        ).fetchone()
                        is None
                    ):
                        raise ValueError("Summary evaluation requires enriched source chunks")
            if variant_config.rerank.enabled:
                from kb.retrieve.rerank import CrossEncoderReranker

                reranker = CrossEncoderReranker(variant_config)
            if name == "ast-hybrid":
                variant_config.search.keyword_gate = "always"
            elif name == "ast-hybrid-symbols":
                variant_config.search.keyword_gate = "exact_symbol"
            results, details = [], []
            for index, question in enumerate(questions, 1):
                start = time.perf_counter()
                if name == "baseline-fixed":
                    hits = fixed.search(question["question"], repo=question["repo"], k=10)
                else:
                    mode = "vector" if name == "ast-vector" else "hybrid"
                    hits = [
                        hit.model_dump(exclude={"content", "summary"})
                        for hit in search_code(
                            variant_config,
                            question["question"],
                            groups=groups,
                            mode=mode,
                            repo=question["repo"],
                            k=10,
                            embedder=embedder,
                            reranker=reranker,
                        )
                    ]
                elapsed = (time.perf_counter() - start) * 1000
                recall, rr = score_question(question, hits)
                results.append((recall, rr, elapsed))
                details.append(
                    {
                        "id": question["id"],
                        "type": question["type"],
                        "hit_at_10": recall,
                        "reciprocal_rank": rr,
                        "latency_ms": elapsed,
                        "hits": hits,
                    }
                )
                if progress:
                    progress(f"{name}: {index}/{len(questions)}")
            metrics = summarize(results)
            metadata = {
                "pipeline_sha256": implementation.hexdigest(),
                "corpus": corpus,
                "golden_sha256": digest,
                "questions": len(questions),
                "search": variant_config.search.model_dump(),
                "index": provenance,
                "embed": config.embed.models[config.embed.active].model_dump(),
                "summaries": {
                    "included": variant_config.search.include_summaries,
                    "indexed_generators": provenance["summary_generators"],
                    "relevance": "summary hits resolve to source code through parent_id",
                },
                "rerank": {
                    "enabled": variant_config.rerank.enabled,
                    "model": variant_config.rerank.model,
                    "top_n": variant_config.rerank.top_n,
                    "device": "cpu",
                    "revision": "953dc6f6f85a1b2dbfca4c34a2796e7dde08d41e",
                },
                "corpus_locked": True,
                "cutoff": 10,
                "warm_model": True,
                "query_embedding_cached": False,
                "ast_context_headers": True,
                "baseline_engine": "exact in-memory cosine; source-overlap credit",
                "latency_note": "WSL loopback bridge included for PostgreSQL variants",
            }
            with psycopg.connect(config.db_url, connect_timeout=20) as conn:
                run_id = conn.execute(
                    """INSERT INTO kb_eval_run
                    (variant,embed_model,config,recall_at_10,mrr,p50_ms,p95_ms)
                    VALUES (%s,%s,%s,%s,%s,%s,%s) RETURNING id
                """,
                    (
                        name,
                        config.embed.active,
                        Jsonb(metadata),
                        metrics["recall_at_10"],
                        metrics["mrr"],
                        round(metrics["p50_ms"]),
                        round(metrics["p95_ms"]),
                    ),
                ).fetchone()[0]
            report = {
                "id": run_id,
                "variant": name,
                "embed_model": config.embed.active,
                "config": metadata,
                **metrics,
                "questions": details,
            }
            store.write_json(f"eval/{run_id}/{name}.json", report)
            reports.append({key: value for key, value in report.items() if key != "questions"})
    return reports
