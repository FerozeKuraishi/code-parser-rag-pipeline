"""Split validation for the held-out benchmark (local worker qwen3.6:27b-coding, reviewed)."""

import copy

import pytest

from kb.evaluation.holdout import validate_split

LOCK = {"demo": "abc123"}


def row(i: int, **changes) -> dict:
    """Create a valid row dict with index i, optionally overriding fields."""
    base = {
        "id": f"x{i}",
        "type": "find_code",
        "question": f"Where is behaviour {i} handled?",
        "repo": "demo",
        "expect_any": [f"java:demo.C{i}#m()"],
    }
    base.update(changes)
    return base


def splits(*held: dict) -> tuple[list, list]:
    """Return development and heldout lists.

    Development always contains row(1) and row(2).
    Heldout contains the provided rows, or row(3) if none provided.
    """
    development = [row(1), row(2)]
    heldout = list(held) if held else [row(3)]
    return development, heldout


def test_valid_independent_splits_pass() -> None:
    """Valid independent splits should return None."""
    result = validate_split(*splits(row(3), row(4)), LOCK)
    assert result is None


def test_shared_target_is_allowed() -> None:
    """Two different questions may share the same expect_any target."""
    target = "java:demo.Shared#m()"
    held_1 = row(3, question="Question A", expect_any=[target])
    held_2 = row(4, question="Question B", expect_any=[target])
    result = validate_split(*splits(held_1, held_2), LOCK)
    assert result is None


@pytest.mark.parametrize(
    "changes",
    [
        # Duplicate ID across splits
        {"id": "x1"},
        # Duplicate question across splits (exact match)
        {"question": "Where is behaviour 1 handled?"},
        # Duplicate question across splits (case and whitespace normalization)
        {"question": "  WHERE is   behaviour 1 HANDLED? "},
        # Duplicate question across splits (NFKC normalization: no-break space)
        {"question": "Where is behaviour\u00a01 handled?"},
        # expect_any is a string instead of a list
        {"expect_any": "java:demo.C3#m()"},
        # expect_any is an empty list
        {"expect_any": []},
        # expect_any contains an empty string
        {"expect_any": [""]},
        # expect_any contains a whitespace-only string
        {"expect_any": ["  "]},
        # expect_any contains a non-string item
        {"expect_any": [7]},
        # expect_any is None
        {"expect_any": None},
        # repo is not in lock
        {"repo": "other"},
        # id is not a string
        {"id": 3},
        # question is whitespace-only
        {"question": "   "},
        # type is empty string
        {"type": ""},
        # question is None
        {"question": None},
    ],
)
def test_invalid_held_rows_raise_value_error(changes: dict) -> None:
    """Invalid held rows should raise ValueError with safe messages."""
    held = row(3, **changes)
    with pytest.raises(ValueError) as err:
        validate_split(*splits(held), LOCK)
    msg = str(err.value)
    # Ensure no leakage of input data
    assert "behaviour" not in msg.lower()
    assert "x3" not in msg
    assert "x1" not in msg
    assert "java:demo" not in msg


def test_missing_key() -> None:
    """Missing required keys should raise ValueError."""
    for key in ["id", "type", "question", "repo", "expect_any"]:
        held = row(3)
        del held[key]
        with pytest.raises(ValueError):
            validate_split(*splits(held), LOCK)


def test_duplicate_within_heldout() -> None:
    """Duplicates within heldout should raise ValueError."""
    # Same question
    held_same_question = [row(3), row(3, id="x9")]
    with pytest.raises(ValueError):
        validate_split(*splits(*held_same_question), LOCK)

    # Same ID
    held_same_id = [row(3), row(4, id="x3")]
    with pytest.raises(ValueError):
        validate_split(*splits(*held_same_id), LOCK)


@pytest.mark.parametrize(
    "development,heldout,lock",
    [
        # Empty development
        ([], [row(3)], LOCK),
        # Empty heldout
        ([row(1)], [], LOCK),
        # Development is not a list
        ({"a": 1}, [row(3)], LOCK),
        # Heldout contains non-dict
        ([row(1)], ["text"], LOCK),
        # Lock is empty
        ([row(1)], [row(3)], {}),
        # Lock is not a dict
        ([row(1)], [row(3)], ["demo"]),
        # Development contains None
        ([None], [row(3)], LOCK),
    ],
)
def test_malformed_containers_raise_value_error(
    development: list, heldout: list, lock: dict
) -> None:
    """Malformed containers should raise ValueError."""
    with pytest.raises(ValueError):
        validate_split(development, heldout, lock)


def test_does_not_mutate_inputs() -> None:
    """Inputs should not be mutated."""
    development = [row(1), row(2)]
    heldout = [row(3)]
    lock = dict(LOCK)

    dev_copy = copy.deepcopy(development)
    held_copy = copy.deepcopy(heldout)
    lock_copy = copy.deepcopy(lock)

    validate_split(development, heldout, lock)

    assert development == dev_copy
    assert heldout == held_copy
    assert lock == lock_copy
