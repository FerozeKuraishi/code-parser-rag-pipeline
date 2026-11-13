"""Probe dependencies with real requests and fail closed on malformed responses."""

import math
import subprocess
import sys
from dataclasses import dataclass

import httpx
import psycopg
from packaging.version import Version

from kb.config import Config


@dataclass(frozen=True)
class Check:
    name: str
    ok: bool
    detail: str


def check_database(config: Config) -> list[Check]:
    try:
        with psycopg.connect(config.db_url, connect_timeout=20) as conn:
            extensions = dict(conn.execute("SELECT extname, extversion FROM pg_extension"))
            vector_version = extensions.get("vector")
            schema_present = conn.execute("SELECT to_regclass('kb_schema_migration')").fetchone()[0]
            migrations = (
                {row[0] for row in conn.execute("SELECT name FROM kb_schema_migration")}
                if schema_present
                else set()
            )
            return [
                Check(
                    "database",
                    conn.info.server_version >= 170000,
                    f"PostgreSQL server version {conn.info.server_version}; require >=17",
                ),
                Check(
                    "pgvector",
                    bool(vector_version and Version(vector_version) >= Version("0.8")),
                    f"Version {vector_version}"
                    if vector_version
                    else "Run kb init to install vector",
                ),
                Check(
                    "pg_trgm",
                    "pg_trgm" in extensions,
                    "Installed" if "pg_trgm" in extensions else "Run kb init to install pg_trgm",
                ),
                Check(
                    "migrations",
                    {"001_schema.sql", "002_rls.sql"} <= migrations,
                    "Numbered migrations applied"
                    if {"001_schema.sql", "002_rls.sql"} <= migrations
                    else "Run kb init",
                ),
            ]
    except Exception:
        # Connection errors can contain the DSN/password; do not expose their text.
        return [Check("database", False, "Check Postgres connectivity and owner privileges")]


def _check_models(config: Config, client: httpx.Client) -> list[Check]:
    try:
        response = client.get("/api/tags")
        response.raise_for_status()
        manifest = response.json()
        if not isinstance(manifest, dict) or not isinstance(manifest.get("models"), list):
            raise ValueError("Invalid model manifest")
        names = set()
        for model in manifest["models"]:
            if not isinstance(model, dict):
                raise ValueError("Invalid model entry")
            for field in ("name", "model"):
                if isinstance(model.get(field), str):
                    names.add(model[field])
    except Exception:
        return [Check("ollama", False, "Check Ollama endpoint connectivity and model manifest")]

    def available(name: str) -> bool:
        return name in names or (":" not in name and f"{name}:latest" in names)

    checks = [Check("ollama", True, "Local model manifest responds")]
    active = config.embed.active
    embedding = config.embed.models[active]
    if embedding.provider != "ollama":
        checks.append(Check("embedding", False, "M0 doctor supports local Ollama embeddings only"))
    elif not available(active):
        checks.append(Check("embedding", False, f"Model missing: {active}; pull it explicitly"))
    else:
        try:
            response = client.post(
                "/api/embed",
                json={
                    "model": active,
                    "input": ["local code search health check"],
                    "truncate": False,
                    "dimensions": embedding.dims,
                    "options": {"num_ctx": embedding.max_tokens},
                    "keep_alive": "0s",
                },
            )
            response.raise_for_status()
            vectors = response.json()["embeddings"]
            if not isinstance(vectors, list) or len(vectors) != 1:
                raise ValueError("Expected one vector")
            vector = vectors[0]
            if not isinstance(vector, list) or len(vector) != embedding.dims:
                raise ValueError("Dimension mismatch")
            if any(type(v) not in (int, float) or not math.isfinite(v) for v in vector):
                raise ValueError("Invalid vector values")
            norm = math.hypot(*vector)
            if not math.isfinite(norm) or norm == 0:
                raise ValueError("Invalid vector norm")
            checks.append(Check("embedding", True, f"{active}: {len(vector)} finite dimensions"))
        except Exception:
            checks.append(
                Check("embedding", False, "Embedding request failed or returned an invalid vector")
            )

    generator = config.generate.model
    if not available(generator):
        checks.append(Check("generator", False, f"Model missing: {generator}; pull it explicitly"))
    else:
        try:
            response = client.post(
                "/api/generate",
                json={
                    "model": generator,
                    "prompt": "Reply with OK.",
                    "stream": False,
                    "options": {
                        "num_ctx": config.generate.num_ctx,
                        "num_predict": 8,
                        "temperature": 0,
                    },
                    "keep_alive": "0s",
                },
            )
            response.raise_for_status()
            result = response.json()
            if (
                result.get("done") is not True
                or not isinstance(result.get("response"), str)
                or not result["response"].strip()
            ):
                raise ValueError("Incomplete generation")
            checks.append(Check("generator", True, f"{generator}: generation responds"))
        except Exception:
            checks.append(
                Check("generator", False, "Generation failed or returned an incomplete response")
            )
    return checks


def run_doctor(config: Config, *, http_client: httpx.Client | None = None) -> list[Check]:
    checks = [
        Check("python", sys.version_info >= (3, 12), f"Python {sys.version.split()[0]}"),
        Check("config", True, "Configuration validated"),
    ]
    try:
        version = subprocess.run(
            [config.gitleaks_path, "version"],
            check=True,
            capture_output=True,
            text=True,
            timeout=20,
        ).stdout.strip()[:100]
        checks.append(Check("gitleaks", bool(version), version or "Scanner returned no version"))
    except subprocess.TimeoutExpired:
        checks.append(Check("gitleaks", False, "Scanner timed out; check workstation load"))
    except (OSError, subprocess.SubprocessError):
        checks.append(Check("gitleaks", False, "Install gitleaks or set KB_GITLEAKS_PATH"))
    checks.extend(check_database(config))
    if http_client is not None:
        checks.extend(_check_models(config, http_client))
    else:
        with httpx.Client(
            base_url=config.ollama_url,
            timeout=httpx.Timeout(180, connect=5),
            trust_env=False,
        ) as client:
            checks.extend(_check_models(config, client))
    return checks
