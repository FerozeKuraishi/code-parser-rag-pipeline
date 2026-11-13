"""Measure chunker parse success on a checked-out corpus (no database, model or network).

    bash scripts/kb-wsl.sh python scripts/measure-parse.py <checkout> <label> [--suffix .pks ...]

Runs every supported file through the real ParserRegistry and prints one JSON report: files,
chunks, failures by exception type, the slowest files and the parse-error rate. Use it to
check a chunker against a public corpus before relying on it (spec open questions).
"""

import argparse
import json
import time
from collections import Counter
from pathlib import Path

from kb.parse.registry import ParserRegistry, snapshot_documents


def main():
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("checkout", type=Path)
    parser.add_argument("label")
    parser.add_argument("--suffix", action="append", default=None)
    args = parser.parse_args()
    skipped = []
    documents = snapshot_documents(args.checkout, skipped=skipped)
    if args.suffix:
        documents = {p: t for p, t in documents.items() if p.lower().endswith(tuple(args.suffix))}
    registry = ParserRegistry(documents=documents)
    parsed, chunks, kinds, failures, timings = 0, 0, Counter(), {}, []
    for path, text in sorted(documents.items()):
        started = time.monotonic()
        try:
            found, _, matched = registry.parse(args.label, path, text, "0" * 40)
        except Exception as exc:  # Measured, not hidden: every failure is reported by type.
            failures[path] = type(exc).__name__
            found, matched = [], True
        timings.append((round(time.monotonic() - started, 2), path))
        parsed += int(matched)
        chunks += len(found)
        kinds.update(chunk.artifact_kind for chunk in found)
    report = {
        "corpus": args.label,
        "documents": len(documents),
        "skipped_not_utf8": skipped,
        "parsed": parsed,  # Legacy report field: matched attempts, including failures.
        "attempted": parsed,
        "succeeded": parsed - len(failures),
        "unmatched": len(documents) - parsed,
        "chunks": chunks,
        "kinds": dict(kinds.most_common()),
        "failed": len(failures),
        "error_rate": round(len(failures) / parsed, 4) if parsed else None,
        "failures_by_type": dict(Counter(failures.values())),
        "failed_files": dict(sorted(failures.items())[:25]),
        "slowest": sorted(timings, reverse=True)[:5],
        "seconds": round(sum(t for t, _ in timings), 1),
    }
    print(json.dumps(report, indent=2))


if __name__ == "__main__":
    main()
