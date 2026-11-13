"""Local-worker vector helper, with reviewed type and shape guards."""

import math


def normalize_embeddings(vectors: object, *, count: int, dims: int) -> list[list[float]]:
    if type(count) is not int or type(dims) is not int or count <= 0 or dims <= 0:
        raise ValueError("count and dims must be positive integers")
    if not isinstance(vectors, list) or len(vectors) != count:
        raise ValueError("Invalid vector batch")
    result = []
    for row in vectors:
        if not isinstance(row, list) or len(row) != dims:
            raise ValueError("Invalid vector shape")
        if any(type(value) not in (int, float) or not math.isfinite(value) for value in row):
            raise ValueError("Invalid vector values")
        norm = math.hypot(*row)
        if not math.isfinite(norm) or norm == 0:
            raise ValueError("Invalid vector norm")
        result.append([float(value / norm) for value in row])
    return result
