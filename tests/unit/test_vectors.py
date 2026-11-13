import math

import pytest

from kb.embed.vectors import normalize_embeddings


def test_normalization_retains_direction_and_batch_order():
    assert normalize_embeddings([[3, 4], [0, -2]], count=2, dims=2) == [[0.6, 0.8], [0.0, -1.0]]


@pytest.mark.parametrize(
    "payload",
    [
        None,
        {},
        [],
        [[1, 0], [1, 0]],
        [[1]],
        [[0, 0]],
        [[True, 1]],
        [["1", 0]],
        [[math.nan, 1]],
        [[math.inf, 0]],
    ],
)
def test_invalid_vectors_fail_before_database_write(payload):
    with pytest.raises(ValueError):
        normalize_embeddings(payload, count=1, dims=2)


def test_small_and_large_finite_vectors_are_supported():
    for scale in (1e-308, 1e308):
        vector = normalize_embeddings([[scale, scale]], count=1, dims=2)[0]
        assert math.hypot(*vector) == pytest.approx(1)
