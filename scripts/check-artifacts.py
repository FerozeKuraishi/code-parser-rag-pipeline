"""Check distributable contents without printing any file contents."""

import tarfile
import zipfile
from pathlib import Path


def main():
    root = Path(__file__).resolve().parent.parent
    wheel = root / "dist/kb_local-0.1.0-py3-none-any.whl"
    sdist = root / "dist/kb_local-0.1.0.tar.gz"
    with zipfile.ZipFile(wheel) as archive:
        wheel_names = archive.namelist()
    with tarfile.open(sdist) as archive:
        source_names = archive.getnames()
    forbidden = {".build", ".venv", ".env", "data", "__pycache__"}
    for name in wheel_names + source_names:
        path = Path(name)
        if forbidden.intersection(path.parts) or name.endswith(".local.yaml"):
            raise SystemExit(f"Unexpected private/generated artifact path: {name}")
    required_modules = {
        f"kb/{module}.py"
        for module in (
            "cli",
            "config",
            "db",
            "doctor",
            "models",
            "source",
            "scan",
            "ingest",
            "sync",
            "jobs",
            "watch",
            "gitdiff",
            "citations",
            "policy",
            "generate/ollama",
            "enrich/summarize",
            "embed/cache",
            "reembed",
            "retrieve/rerank",
            "retrieve/results",
            "load",
            "parse/java",
            "embed/ollama",
            "embed/vectors",
            "retrieve/vector",
            "retrieve/hybrid",
            "retrieve/keywords",
            "evaluation/run",
            "evaluation/baseline",
            "evaluation/metrics",
            "store/fs",
            "tokens",
        )
    }
    if not required_modules <= set(wheel_names):
        raise SystemExit("Wheel is missing implementation modules")
    for name in (
        "sql/001_schema.sql",
        "sql/002_rls.sql",
        "config/kb.yaml",
        "config/gitleaks.toml",
        "corpus/repos.yaml",
        "tests/fixtures/java/chunks.jsonl",
        "eval/golden.yaml",
        "eval/corpus-lock.yaml",
        "uv.lock",
    ):
        if not any(path.endswith("/" + name) for path in source_names):
            raise SystemExit(f"Source distribution is missing {name}")
    print(
        f"Artifacts verified: wheel {wheel.stat().st_size} bytes, "
        f"sdist {sdist.stat().st_size} bytes"
    )


if __name__ == "__main__":
    main()
