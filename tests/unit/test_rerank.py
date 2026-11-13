import pytest

from kb.models import SearchHit
from kb.retrieve.rerank import CrossEncoderReranker


def test_cross_encoder_reorders_only_supplied_hits_with_stable_ties():
    class Scorer:
        def predict(self, pairs, **kwargs):
            assert pairs[0][0] == "question"
            return [0.1, 0.8, 0.8]

    hits = [
        SearchHit(nkey=str(i), citation="c", content="evidence", layer=1, score=1) for i in range(3)
    ]
    result = CrossEncoderReranker(None, model=Scorer()).rerank("question", hits)
    assert [hit.nkey for hit in result] == ["1", "2", "0"]
    assert hits[0].score == 1


@pytest.mark.parametrize("scores", [[float("nan")], [], [1, 2]])
def test_invalid_scores_fail_closed(scores):
    class Scorer:
        def predict(self, *args, **kwargs):
            return scores

    hit = SearchHit(nkey="a", citation="c", content="evidence", layer=1, score=1)
    with pytest.raises(ValueError):
        CrossEncoderReranker(None, model=Scorer()).rerank("question", [hit])
