"""Bind published source chunks to the scanner and transformation policy."""

import hashlib
import shutil
from pathlib import Path

from kb import scan, span_redact


def source_policy(config):
    from kb.parse.registry import registry_version

    scanner = Path(shutil.which(config.gitleaks_path) or config.gitleaks_path)
    directory = Path(__file__).parent / "parse"
    manifest = config.project_root / "corpus/repos.yaml"
    digest = hashlib.sha256()
    for file in sorted(directory.glob("*.py")) + [directory / "_plsql/manifest.json"]:
        digest.update(file.name.encode() + b"\0" + file.read_bytes())
    scan_digest = hashlib.sha256()
    for mod in (scan, span_redact):
        scan_digest.update(Path(mod.__file__).read_bytes() + b"\0")
    return {
        "scanner_sha256": hashlib.sha256(scanner.read_bytes()).hexdigest(),
        "scan_code_sha256": scan_digest.hexdigest(),
        "scan_config_sha256": hashlib.sha256(
            (config.project_root / "config/gitleaks.toml").read_bytes()
        ).hexdigest(),
        "parser_sha256": digest.hexdigest(),
        "chunker_version": registry_version(),
        "corpus_policy_sha256": hashlib.sha256(manifest.read_bytes()).hexdigest()
        if manifest.is_file()
        else None,
        "budgets": {
            name: getattr(config.chunking, name)
            for name in ("target_min", "target_max", "hard_max")
        },
    }


def publication_key(repo, sha):
    return f"chunks/{repo}/{sha}/publication.json"


def publication_matches(store, repo, sha, policy):
    if sha is None:
        return False
    try:
        record = store.read_json(publication_key(repo, sha))
        return record.get("policy", record) == policy
    except (OSError, ValueError, TypeError):
        return False
