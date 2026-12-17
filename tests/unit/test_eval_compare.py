"""Paired evaluation diagnostics: recomputed metrics, allowlisted output, strict provenance.

Drafted by the local qwen3.6:27b-coding worker from a written contract; review isolated the
baseline-side validation check and added the dropped-question and provenance cases.
"""

import copy
import json

import pytest

from kb.evaluation.compare import compare_reports

GOLDEN, INDEX, PIPE_A, PIPE_B = "a" * 64, "b" * 64, "c" * 64, "d" * 64


def row(qid, kind, rr, latency):
    return {
        "id": qid,
        "type": kind,
        "hit_at_10": 1.0 if rr else 0.0,
        "reciprocal_rank": rr,
        "latency_ms": latency,
        "hits": [{"content": "DO NOT COPY", "citation": "demo@sha:secret.py#L1-L2", "nkey": "k"}],
    }


def report(rows, *, run=1, variant="ast-vector", pipeline=PIPE_A):
    return {
        "id": run,
        "variant": variant,
        "embed_model": "local-embedder",
        "config": {
            "golden_sha256": GOLDEN,
            "corpus": {"demo": "f" * 40},
            "index": {"index_sha256": INDEX, "chunks": 10},
            "embed": {"provider": "ollama", "dims": 1024},
            "pipeline_sha256": pipeline,
            "cutoff": 10,
            "corpus_locked": True,
            "questions": len(rows),
            "search": {"password": "hunter2"},
        },
        "questions": copy.deepcopy(rows),
        "recall_at_10": 0.123,
        "mrr": 0.456,
        "p50_ms": 1,
        "p95_ms": 2,
    }


BASE = [
    row("q1", "find_code", 1.0, 10.0),
    row("q2", "find_code", 0.5, 20.0),
    row("q3", "find_code", 0.0, 30.0),
    row("q4", "exact_name", 0.25, 40.0),
    row("q5", "exact_name", 0.0, 50.0),
    row("q6", "exact_name", 1.0, 60.0),
]
CAND = [
    row("q1", "find_code", 0.5, 11.0),
    row("q2", "find_code", 1.0, 21.0),
    row("q3", "find_code", 0.2, 31.0),
    row("q4", "exact_name", 0.0, 41.0),
    row("q5", "exact_name", 0.0, 51.0),
    row("q6", "exact_name", 1.0, 61.0),
]


def pair():
    return report(BASE), report(CAND, run=2, variant="ast-hybrid", pipeline=PIPE_B)


def test_classifies_gains_losses_and_rank_changes():
    baseline, candidate = pair()
    result = compare_reports(baseline, candidate)
    assert result["gained"] == ["q3"]
    assert result["lost"] == ["q4"]
    assert result["rank_improved"] == ["q2"]
    assert result["rank_regressed"] == ["q1"]
    assert result["unchanged_misses"] == ["q5"]
    assert result["questions"] == 6


def test_metrics_are_recomputed_from_rows():
    baseline, candidate = pair()
    result = compare_reports(baseline, candidate)
    assert result["baseline"]["metrics"]["recall_at_10"] == pytest.approx(4 / 6)
    assert result["baseline"]["metrics"]["mrr"] == pytest.approx(2.75 / 6)
    assert result["candidate"]["metrics"]["recall_at_10"] == pytest.approx(4 / 6)
    assert result["candidate"]["metrics"]["mrr"] == pytest.approx(2.7 / 6)
    assert result["delta"]["recall_at_10"] == pytest.approx(0)
    assert result["delta"]["mrr"] == pytest.approx((2.7 - 2.75) / 6)
    assert result["delta"]["p50_ms"] == pytest.approx(1.0)
    assert result["baseline"]["metrics"]["recall_at_10"] != 0.123
    assert result["baseline"]["metrics"]["mrr"] != 0.456


def test_by_type_breakdown():
    baseline, candidate = pair()
    result = compare_reports(baseline, candidate)
    assert list(result["by_type"]) == ["exact_name", "find_code"]
    assert result["by_type"]["find_code"]["count"] == 3
    assert result["by_type"]["exact_name"]["count"] == 3
    assert result["by_type"]["find_code"]["baseline"]["recall_at_10"] == pytest.approx(2 / 3)
    assert result["by_type"]["find_code"]["baseline"]["mrr"] == pytest.approx(1.5 / 3)
    assert result["by_type"]["find_code"]["candidate"]["recall_at_10"] == pytest.approx(3 / 3)
    assert result["by_type"]["find_code"]["candidate"]["mrr"] == pytest.approx(1.7 / 3)
    assert result["by_type"]["find_code"]["delta"]["recall_at_10"] == pytest.approx(1 / 3)
    assert result["by_type"]["exact_name"]["baseline"]["recall_at_10"] == pytest.approx(2 / 3)
    assert result["by_type"]["exact_name"]["baseline"]["mrr"] == pytest.approx(1.25 / 3)
    assert result["by_type"]["exact_name"]["candidate"]["recall_at_10"] == pytest.approx(1 / 3)
    assert result["by_type"]["exact_name"]["candidate"]["mrr"] == pytest.approx(1.0 / 3)
    assert result["by_type"]["exact_name"]["delta"]["mrr"] == pytest.approx(-0.25 / 3)


def test_pairing_is_independent_of_row_order():
    baseline, candidate = pair()
    result_orig = compare_reports(baseline, candidate)
    baseline["questions"].reverse()
    candidate["questions"].reverse()
    result_rev = compare_reports(baseline, candidate)
    assert result_orig == result_rev


def test_identity_fields_may_differ():
    baseline, candidate = pair()
    result = compare_reports(baseline, candidate)
    assert result["baseline"]["id"] == 1
    assert result["baseline"]["variant"] == "ast-vector"
    assert result["baseline"]["pipeline_sha256"] == PIPE_A
    assert result["candidate"]["id"] == 2
    assert result["candidate"]["variant"] == "ast-hybrid"
    assert result["candidate"]["pipeline_sha256"] == PIPE_B


def test_output_never_leaks_hits_or_configuration():
    baseline, candidate = pair()
    result = compare_reports(baseline, candidate)
    dumped = json.dumps(result)
    assert "DO NOT COPY" not in dumped
    assert "secret.py" not in dumped
    assert "hunter2" not in dumped
    assert "hits" not in dumped
    assert set(result) == {
        "baseline",
        "candidate",
        "delta",
        "by_type",
        "gained",
        "lost",
        "rank_improved",
        "rank_regressed",
        "unchanged_misses",
        "questions",
        "provenance",
    }
    assert result["provenance"] == {
        "golden_sha256": GOLDEN,
        "corpus": {"demo": "f" * 40},
        "index_sha256": INDEX,
        "embed_model": "local-embedder",
        "cutoff": 10,
    }


@pytest.mark.parametrize("rank", range(1, 11))
def test_every_reciprocal_rank_within_the_cutoff_is_accepted(rank):
    baseline, candidate = pair()
    candidate["questions"][0]["reciprocal_rank"] = 1 / rank
    result = compare_reports(baseline, candidate)
    assert result["candidate"]["metrics"]["mrr"] == pytest.approx((2.2 + 1 / rank) / 6)


def drop_last_question(r):
    r["questions"].pop()
    r["config"]["questions"] -= 1


@pytest.mark.parametrize(
    "mutation",
    [
        lambda r: r["config"].update({"golden_sha256": "e" * 64}),
        lambda r: r["config"].update({"corpus": {"demo": "0" * 40}}),
        lambda r: r["config"]["index"].update({"index_sha256": "e" * 64}),
        lambda r: r.update({"embed_model": "other-model"}),
        lambda r: r["config"]["embed"].update({"dims": 512}),
        lambda r: r["config"].update({"model_digest": "sha256:abc"}),
        lambda r: r["questions"][0].update({"type": "explain"}),
        lambda r: r["questions"][5].update({"id": "q7"}),
        # A report that silently drops a hard question is a different question set.
        drop_last_question,
    ],
)
def test_incomparable_reports_are_rejected(mutation):
    baseline, candidate = pair()
    mutation(candidate)
    with pytest.raises(ValueError, match="not comparable"):
        compare_reports(baseline, candidate)


@pytest.mark.parametrize(
    "mutation",
    [
        lambda r: (r.update({"questions": []}), r["config"].update({"questions": 0})),
        lambda r: r["config"].pop("index"),
        lambda r: r["config"].update({"index": "not a mapping"}),
        lambda r: r["config"].update({"cutoff": 5}),
        lambda r: r["config"].update({"cutoff": True}),
        lambda r: r["config"].update({"cutoff": 10.0}),
        lambda r: r["config"].update({"corpus_locked": False}),
        lambda r: r["config"].update({"corpus_locked": 1}),
        lambda r: r["config"].update({"corpus": {}}),
        lambda r: r["config"].update({"corpus": {"demo": " "}}),
        lambda r: r["config"].update({"golden_sha256": "A" * 64}),
        lambda r: r["config"].update({"golden_sha256": "abc"}),
        lambda r: r["config"].update({"pipeline_sha256": "g" * 64}),
        lambda r: r["config"].update({"model_digest": None}),
        lambda r: r["config"].update({"model_digest": 7}),
        lambda r: r.update({"id": 0}),
        lambda r: r.update({"id": True}),
        lambda r: r.update({"variant": " "}),
        lambda r: r.update({"embed_model": ""}),
        lambda r: r["config"].update({"questions": 99}),
        lambda r: r["questions"][1].update({"id": "q1"}),
        lambda r: r["questions"][0].update({"type": 3}),
        lambda r: r["questions"][0].update({"hit_at_10": True}),
        lambda r: r["questions"][0].update({"hit_at_10": 0.5}),
        lambda r: r["questions"][0].update({"reciprocal_rank": float("nan")}),
        lambda r: r["questions"][1].update({"reciprocal_rank": 0.3}),
        lambda r: (
            r["questions"][2].update({"reciprocal_rank": 0.5}),
            r["questions"][2].update({"hit_at_10": 0.0}),
        ),
        lambda r: r["questions"][0].update({"latency_ms": -1}),
        lambda r: r["questions"][0].update({"latency_ms": float("inf")}),
        lambda r: r["questions"][0].update({"latency_ms": True}),
        lambda r: r["questions"][0].pop("latency_ms"),
        lambda r: r["questions"].__setitem__(0, "not a row"),
        lambda r: r.update({"questions": "not a list"}),
        lambda r: r.update({"config": None}),
        lambda r: r["config"].update({"embed": {}}),
    ],
)
def test_malformed_reports_are_rejected(mutation):
    baseline, candidate = pair()
    mutation(candidate)
    with pytest.raises(ValueError, match="malformed"):
        compare_reports(baseline, candidate)
    # Validate the baseline side on its own, against an untouched candidate.
    baseline, candidate = pair()
    mutation(baseline)
    with pytest.raises(ValueError, match="malformed"):
        compare_reports(baseline, candidate)


def test_non_mapping_reports_are_rejected():
    baseline, candidate = pair()
    with pytest.raises(ValueError, match="malformed"):
        compare_reports([], candidate)
    with pytest.raises(ValueError, match="malformed"):
        compare_reports(baseline, None)


def test_errors_never_echo_report_values():
    baseline, candidate = pair()
    candidate["embed_model"] = "SECRET-MODEL"
    with pytest.raises(ValueError) as exc_info:
        compare_reports(baseline, candidate)
    assert "SECRET-MODEL" not in str(exc_info.value)
    baseline, candidate = pair()
    candidate["variant"] = "SECRET-VARIANT"
    candidate["config"]["cutoff"] = 5
    with pytest.raises(ValueError) as exc_info:
        compare_reports(baseline, candidate)
    assert "SECRET-VARIANT" not in str(exc_info.value)


def test_matching_model_digest_is_accepted_and_reported_nowhere():
    baseline, candidate = pair()
    baseline["config"]["model_digest"] = "sha256:abc"
    candidate["config"]["model_digest"] = "sha256:abc"
    result = compare_reports(baseline, candidate)
    assert "sha256:abc" not in json.dumps(result)
    candidate["config"]["model_digest"] = "sha256:def"
    with pytest.raises(ValueError, match="not comparable"):
        compare_reports(baseline, candidate)
