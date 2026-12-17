"""Offline paired comparison of two saved evaluation reports.

Aggregate recall and MRR hide which questions a variant gains or loses. This pairs two reports
question by question, but only when they share the labels, corpus, index and embedding model.
It reads no hits, source text or free-form configuration, and it makes no statement about the
acceptance gate or statistical significance.

Drafted by the local qwen3.6:27b-coding worker from a written contract. Review fixed an
undefined helper name and the handling of a null model digest.
"""

import math
import re

from kb.evaluation.metrics import summarize

MALFORMED = "Evaluation report is malformed"
INCOMPARABLE = "Evaluation reports are not comparable"
_MATCHED = ("golden_sha256", "corpus", "index_sha256", "embed_model", "embed", "cutoff")
_HEX64 = re.compile(r"[0-9a-f]{64}")
_TOLERANCE = 1e-9


def _text(value):
    return isinstance(value, str) and value.strip() != ""


def _number(value):
    # bool is an int subclass; a true/false score or latency is never valid.
    return not isinstance(value, bool) and isinstance(value, (int, float)) and math.isfinite(value)


def _count(value):
    return isinstance(value, int) and not isinstance(value, bool)


def _validated(report):
    """Allowlisted fields of one report, or a fixed error that echoes none of its values."""
    if not isinstance(report, dict):
        raise ValueError(MALFORMED)
    config, questions = report.get("config"), report.get("questions")
    if not isinstance(config, dict) or not isinstance(questions, list) or not questions:
        raise ValueError(MALFORMED)
    index, corpus, embed = config.get("index"), config.get("corpus"), config.get("embed")
    hashes = (
        config.get("golden_sha256"),
        config.get("pipeline_sha256"),
        index.get("index_sha256") if isinstance(index, dict) else None,
    )
    if (
        not _count(report.get("id"))
        or report["id"] <= 0
        or not _text(report.get("variant"))
        or not _text(report.get("embed_model"))
        or any(not isinstance(value, str) or not _HEX64.fullmatch(value) for value in hashes)
        or not _count(config.get("cutoff"))
        or config["cutoff"] != 10
        or config.get("corpus_locked") is not True
        or not isinstance(corpus, dict)
        or not corpus
        or any(not _text(repo) or not _text(sha) for repo, sha in corpus.items())
        or not isinstance(embed, dict)
        or not embed
        or not _count(config.get("questions"))
        or config["questions"] != len(questions)
        or ("model_digest" in config and not _text(config["model_digest"]))
    ):
        raise ValueError(MALFORMED)
    rows = {}
    for row in questions:
        if not isinstance(row, dict):
            raise ValueError(MALFORMED)
        qid, kind = row.get("id"), row.get("type")
        hit, rr, latency = row.get("hit_at_10"), row.get("reciprocal_rank"), row.get("latency_ms")
        if (
            not _text(qid)
            or not _text(kind)
            or qid in rows
            or not _number(hit)
            or not _number(rr)
            or not _number(latency)
            or hit not in (0, 1)
            or latency < 0
        ):
            raise ValueError(MALFORMED)
        # A score must be consistent with a rank inside the cutoff.
        if (hit == 0 and rr != 0) or (
            hit == 1 and not any(abs(rr - 1 / rank) <= _TOLERANCE for rank in range(1, 11))
        ):
            raise ValueError(MALFORMED)
        rows[qid] = (kind, hit, rr, latency)
    return {
        "id": report["id"],
        "variant": report["variant"],
        "pipeline_sha256": hashes[1],
        "golden_sha256": hashes[0],
        "index_sha256": hashes[2],
        "embed_model": report["embed_model"],
        "corpus": corpus,
        "embed": embed,
        "cutoff": config["cutoff"],
        "model_digest": config.get("model_digest"),
        "rows": rows,
    }


def _delta(after, before):
    return {name: after[name] - before[name] for name in after}


def _side(report, metrics):
    return {
        "id": report["id"],
        "variant": report["variant"],
        "pipeline_sha256": report["pipeline_sha256"],
        "metrics": metrics,
    }


def compare_reports(baseline: dict, candidate: dict) -> dict:
    old, new = _validated(baseline), _validated(candidate)
    if any(old[name] != new[name] for name in (*_MATCHED, "model_digest")) or {
        qid: row[0] for qid, row in old["rows"].items()
    } != {qid: row[0] for qid, row in new["rows"].items()}:
        raise ValueError(INCOMPARABLE)
    ids = sorted(old["rows"])

    def metrics(side, kind=None):
        # Recomputed from the rows; a report's own summary numbers are never trusted.
        return summarize([side["rows"][q][1:] for q in ids if kind in (None, side["rows"][q][0])])

    before, after = metrics(old), metrics(new)
    by_type = {}
    for kind in sorted({row[0] for row in old["rows"].values()}):
        was, now = metrics(old, kind), metrics(new, kind)
        by_type[kind] = {
            "count": sum(old["rows"][q][0] == kind for q in ids),
            "baseline": was,
            "candidate": now,
            "delta": _delta(now, was),
        }
    changes = {
        name: []
        for name in ("gained", "lost", "rank_improved", "rank_regressed", "unchanged_misses")
    }
    for qid in ids:
        (_, old_hit, old_rr, _), (_, new_hit, new_rr, _) = old["rows"][qid], new["rows"][qid]
        if not old_hit and not new_hit:
            changes["unchanged_misses"].append(qid)
        elif not old_hit:
            changes["gained"].append(qid)
        elif not new_hit:
            changes["lost"].append(qid)
        elif new_rr > old_rr + _TOLERANCE:
            changes["rank_improved"].append(qid)
        elif new_rr < old_rr - _TOLERANCE:
            changes["rank_regressed"].append(qid)
    return {
        "baseline": _side(old, before),
        "candidate": _side(new, after),
        "delta": _delta(after, before),
        "by_type": by_type,
        **changes,
        "questions": len(ids),
        "provenance": {
            "golden_sha256": old["golden_sha256"],
            "corpus": dict(old["corpus"]),
            "index_sha256": old["index_sha256"],
            "embed_model": old["embed_model"],
            "cutoff": old["cutoff"],
        },
    }
