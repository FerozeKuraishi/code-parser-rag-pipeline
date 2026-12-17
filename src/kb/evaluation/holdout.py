"""Held-out benchmark split validation (local worker qwen3.6:27b-coding, reviewed)."""

from __future__ import annotations

import sys
import unicodedata
from pathlib import Path
from typing import Any

import yaml


def _normalize(text: str) -> str:
    """NFKC normalize, casefold, and collapse whitespace."""
    normalized = unicodedata.normalize("NFKC", text)
    folded = normalized.casefold()
    collapsed = " ".join(folded.split())
    return collapsed


def _validate_lock(lock: Any) -> None:
    """Validate the lock mapping structure and contents."""
    if not isinstance(lock, dict):
        raise ValueError("lock must be a dict")
    if not lock:
        raise ValueError("lock must not be empty")
    for key, value in lock.items():
        if not isinstance(key, str) or not key.strip():
            raise ValueError("lock keys must be nonblank strings")
        if not isinstance(value, str) or not value.strip():
            raise ValueError("lock values must be nonblank strings")


def _validate_row(
    row: Any, seen_ids: set[str], seen_questions: set[str], lock_keys: set[str]
) -> None:
    """Validate a single row dict and update seen sets."""
    if not isinstance(row, dict):
        raise ValueError("each row must be a dict")

    required_keys = ["id", "type", "question", "repo", "expect_any"]
    for key in required_keys:
        if key not in row:
            raise ValueError(f"missing required key: {key}")

    row_id = row["id"]
    row_type = row["type"]
    row_question = row["question"]
    row_repo = row["repo"]
    row_expect_any = row["expect_any"]

    # Validate id
    if not isinstance(row_id, str) or not row_id.strip():
        raise ValueError("id must be a nonblank string")

    # Validate type
    if not isinstance(row_type, str) or not row_type.strip():
        raise ValueError("type must be a nonblank string")

    # Validate question
    if not isinstance(row_question, str) or not row_question.strip():
        raise ValueError("question must be a nonblank string")

    # Validate repo
    if not isinstance(row_repo, str) or not row_repo.strip():
        raise ValueError("repo must be a nonblank string")
    if row_repo not in lock_keys:
        raise ValueError("repo not found in lock")

    # Validate expect_any
    if not isinstance(row_expect_any, list):
        raise ValueError("expect_any must be a list")
    if len(row_expect_any) == 0:
        raise ValueError("expect_any must not be empty")
    for item in row_expect_any:
        if not isinstance(item, str):
            raise ValueError("expect_any items must be strings")
        if not item.strip():
            raise ValueError("expect_any items must be nonblank strings")

    # Check duplicates
    norm_id = _normalize(row_id)
    if norm_id in seen_ids:
        raise ValueError("duplicate id detected")
    seen_ids.add(norm_id)

    norm_question = _normalize(row_question)
    if norm_question in seen_questions:
        raise ValueError("duplicate question detected")
    seen_questions.add(norm_question)


def validate_split(development: Any, heldout: Any, lock: Any) -> None:
    """Validate development and heldout splits against a lock mapping.

    Args:
        development: List of dicts representing development split rows.
        heldout: List of dicts representing heldout split rows.
        lock: Dict mapping repo names to commit hashes.

    Raises:
        ValueError: If any validation fails.
    """
    # Validate lock
    _validate_lock(lock)
    lock_keys = set(lock.keys())

    # Validate development is a nonempty list
    if not isinstance(development, list):
        raise ValueError("development must be a list")
    if len(development) == 0:
        raise ValueError("development must not be empty")

    # Validate heldout is a nonempty list
    if not isinstance(heldout, list):
        raise ValueError("heldout must be a list")
    if len(heldout) == 0:
        raise ValueError("heldout must not be empty")

    seen_ids: set[str] = set()
    seen_questions: set[str] = set()

    # Validate all rows in development
    for row in development:
        _validate_row(row, seen_ids, seen_questions, lock_keys)

    # Validate all rows in heldout
    for row in heldout:
        _validate_row(row, seen_ids, seen_questions, lock_keys)


def main() -> int:
    """Entry point for command-line validation."""
    try:
        base_path = Path.cwd()
        golden_path = base_path / "eval" / "golden.yaml"
        heldout_path = base_path / "eval" / "heldout.yaml"
        lock_path = base_path / "eval" / "corpus-lock.yaml"

        with open(golden_path, encoding="utf-8") as f:
            development = yaml.safe_load(f)
        with open(heldout_path, encoding="utf-8") as f:
            heldout = yaml.safe_load(f)
        with open(lock_path, encoding="utf-8") as f:
            lock = yaml.safe_load(f)

        validate_split(development, heldout, lock)

        print(f"development={len(development)} heldout={len(heldout)} repos={len(lock)}")
        return 0

    except ValueError as exc:
        # Messages are fixed strings naming only the failed rule.
        print(f"validation failed: {exc}", file=sys.stderr)
        return 1
    except (OSError, yaml.YAMLError):
        # YAML errors can quote file lines, so report without the exception text.
        print("validation failed: cannot read eval YAML files", file=sys.stderr)
        return 1


if __name__ == "__main__":
    raise SystemExit(main())
