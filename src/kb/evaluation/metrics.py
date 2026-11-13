"""Local-worker scorer, reviewed for citation parsing and invalid latency rejection."""

import fnmatch
import math


def score_question(question: dict, hits: list[dict]) -> tuple[float, float]:
    expected = question.get("expect_any", [])
    patterns = question.get("expect_paths", [])
    if not expected and not patterns:
        raise ValueError("Question needs expected keys or paths")
    for rank, hit in enumerate(hits[:10], 1):
        if hit.get("nkey") in expected or any(
            key in expected for key in hit.get("source_nkeys", [])
        ):
            return 1.0, 1.0 / rank
        citation = hit.get("citation", "")
        path = (
            citation.split(":", 1)[1].rsplit("#L", 1)[0]
            if ":" in citation and "#L" in citation
            else ""
        )
        if path and any(fnmatch.fnmatchcase(path, pattern) for pattern in patterns):
            return 1.0, 1.0 / rank
    return 0.0, 0.0


def summarize(results: list[tuple[float, float, float]]) -> dict:
    if not results:
        raise ValueError("Cannot summarize an empty run")
    latencies = sorted(result[2] for result in results)
    if any(not math.isfinite(value) or value < 0 for value in latencies):
        raise ValueError("Latencies must be finite and nonnegative")

    def percentile(p):
        index = (len(latencies) - 1) * p
        low, high = math.floor(index), math.ceil(index)
        return latencies[low] + (index - low) * (latencies[high] - latencies[low])

    return {
        "recall_at_10": sum(r[0] for r in results) / len(results),
        "mrr": sum(r[1] for r in results) / len(results),
        "p50_ms": percentile(0.5),
        "p95_ms": percentile(0.95),
    }
