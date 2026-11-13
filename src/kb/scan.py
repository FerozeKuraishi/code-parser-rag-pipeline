"""Fail-closed secret gate; persist only sanitized files and non-secret scan metadata."""

import fnmatch
import hashlib
import json
import os
import subprocess
import tempfile
from pathlib import Path

DENY = ("*.pem", "*.jks", ".env*", "*.p12", "*.pfx")
EXCLUDED = {"target", "build", "dist", "node_modules", ".git"}


class ScanError(RuntimeError):
    pass


def fingerprint(tree: Path) -> str:
    digest = hashlib.sha256()
    for path in sorted(tree.rglob("*")):
        if path.is_symlink():
            raise ScanError("Snapshot contains a symlink")
        if path.is_file() and path != tree / "scan.json":
            digest.update(path.relative_to(tree).as_posix().encode() + b"\0")
            digest.update(hashlib.sha256(path.read_bytes()).digest())
    return digest.hexdigest()


def verify_scanned(tree: Path, scanner_config: Path):
    try:
        report = json.loads((tree / "scan.json").read_text())
        if (
            report["version"] != 1
            or report["tree_hash"] != fingerprint(tree)
            or report["config_hash"] != hashlib.sha256(scanner_config.read_bytes()).hexdigest()
        ):
            raise ValueError("Changed scan input")
    except (OSError, ValueError, KeyError, TypeError):
        raise ScanError(
            "Snapshot has no valid scan gate; scan before parsing or embedding"
        ) from None


def scan_snapshot(tree: Path, scanner: str, scanner_config: Path) -> dict:
    tree = tree.resolve()
    (tree / "scan.json").unlink(missing_ok=True)
    dropped = 0
    for path in tree.rglob("*"):
        if path.is_symlink():
            raise ScanError("Refusing a snapshot containing symlinks")
        if path.is_file() and (
            EXCLUDED.intersection(path.relative_to(tree).parts)
            or any(fnmatch.fnmatch(path.name.lower(), pattern) for pattern in DENY)
        ):
            path.unlink()
            dropped += 1

    def findings():
        with tempfile.TemporaryDirectory(prefix="kb-scan-") as temporary:
            report = Path(temporary) / "findings.json"
            ignore = Path(temporary) / "empty-ignore"
            ignore.write_text("")
            env = {k: v for k, v in os.environ.items() if not k.startswith("GITLEAKS_")}
            try:
                proc = subprocess.run(
                    [
                        scanner,
                        "dir",
                        str(tree),
                        "--config",
                        str(scanner_config.resolve()),
                        "--ignore-gitleaks-allow",
                        "--gitleaks-ignore-path",
                        str(ignore),
                        "--report-format",
                        "json",
                        "--report-path",
                        str(report),
                        "--exit-code",
                        "42",
                        "--no-banner",
                        "--log-level",
                        "error",
                    ],
                    env=env,
                    capture_output=True,
                    timeout=180,
                )
            except (OSError, subprocess.SubprocessError):
                raise ScanError("Secret scanner failed; nothing may be embedded") from None
            if proc.returncode not in (0, 42):
                raise ScanError("Secret scanner failed; nothing may be embedded")
            try:
                data = json.loads(report.read_text())
                if not isinstance(data, list) or (proc.returncode == 42 and not data):
                    raise ValueError("Invalid report")
                return data
            except (OSError, ValueError):
                raise ScanError("Secret scanner returned an invalid report") from None

    leaks = findings()
    redactions = 0
    for item in sorted(leaks, key=lambda item: len(item.get("Secret", "")), reverse=True):
        try:
            file = Path(item["File"])
            file = file.resolve() if file.is_absolute() else (tree / file).resolve()
            secret = item["Secret"]
            if not file.is_relative_to(tree) or not isinstance(secret, str) or not secret:
                raise ValueError("Invalid finding")
            content = file.read_text(encoding="utf-8")
            if secret not in content:
                # An overlapping/duplicate finding may already have been redacted.
                continue
            redactions += content.count(secret)
            file.write_text(
                content.replace(secret, "[REDACTED]" + "\n" * secret.count("\n")), encoding="utf-8"
            )
        except (OSError, ValueError, KeyError, TypeError):
            raise ScanError("Could not safely redact scanner finding") from None
    if leaks and findings():
        raise ScanError("Secrets remain after redaction; nothing may be embedded")
    result = {
        "version": 1,
        "tree_hash": fingerprint(tree),
        "dropped": dropped,
        "redactions": redactions,
        "findings": len(leaks),
        "config_hash": hashlib.sha256(scanner_config.read_bytes()).hexdigest(),
    }
    (tree / "scan.json").write_text(json.dumps(result, sort_keys=True) + "\n")
    return result
