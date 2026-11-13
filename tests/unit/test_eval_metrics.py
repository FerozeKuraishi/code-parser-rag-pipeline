import pytest

from kb.evaluation.metrics import score_question, summarize


def test_first_relevant_rank_and_baseline_source_mapping():
    question = {"expect_any": ["java:A#f()"]}
    hits = [
        {"nkey": "java:B#g()", "citation": "demo@abc:B.java#L1-L3"},
        {
            "nkey": "baseline:part",
            "source_nkeys": ["java:A#f()"],
            "citation": "demo@abc:A.java#L4-L6",
        },
    ]
    assert score_question(question, hits) == (1.0, 0.5)


def test_path_patterns_and_top_ten_cutoff():
    question = {"expect_paths": ["src/main/**/Owner.java"]}
    hit = {"nkey": "other", "citation": "demo@abc:src/main/java/p/Owner.java#L2-L5"}
    assert score_question(question, [hit]) == (1.0, 1.0)
    assert score_question(question, [{}] * 10 + [hit]) == (0.0, 0.0)


def test_empty_question_is_an_error_not_a_silent_miss():
    with pytest.raises(ValueError):
        score_question({"question": "unlabeled"}, [])


def test_aggregate_metrics_and_percentiles():
    result = summarize([(1.0, 1.0, 10.0), (0.0, 0.0, 30.0)])
    assert result["recall_at_10"] == 0.5
    assert result["mrr"] == 0.5
    assert result["p50_ms"] == 20
    assert result["p95_ms"] == 29
    assert summarize([(1.0, 1.0, 7.0)])["p95_ms"] == 7
    with pytest.raises(ValueError):
        summarize([])


@pytest.mark.parametrize("latency", [-1.0, float("nan"), float("inf")])
def test_invalid_latency_is_not_silently_omitted(latency):
    with pytest.raises(ValueError):
        summarize([(1.0, 1.0, latency)])
