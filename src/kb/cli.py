"""The single public command-line entry point."""

import json
import os
import time
from pathlib import Path

import typer
from pydantic import ValidationError

from kb import __version__
from kb.config import load_config
from kb.db import MigrationError, migrate
from kb.doctor import run_doctor

app = typer.Typer(
    no_args_is_help=True, help="Local code knowledge base: Java ingestion and search."
)
repo_app = typer.Typer(help="Register public repositories.")
app.add_typer(repo_app, name="repo")


def _settings(path: Path):
    try:
        return load_config(path)
    except ValidationError as exc:
        # Pydantic's default rendering includes input values, possibly credentials.
        errors = [f"{'.'.join(map(str, e['loc']))}: {e['msg']}" for e in exc.errors()]
        typer.echo("Invalid configuration: " + "; ".join(errors), err=True)
    except (OSError, ValueError):
        typer.echo("Cannot load configuration; check its path and YAML syntax.", err=True)
    raise typer.Exit(2)


@app.command()
def version():
    """Print the package version."""
    typer.echo(__version__)


@app.command()
def init(config: Path = Path("config/kb.yaml")):
    """Apply numbered SQL migrations atomically; safe to repeat."""
    cfg = _settings(config)
    try:
        applied = migrate(cfg.db_url, cfg.project_root / "sql")
    except MigrationError as exc:
        typer.echo(str(exc), err=True)
        raise typer.Exit(1) from None
    except Exception:
        typer.echo(
            "Database initialization failed; check connectivity and owner privileges.", err=True
        )
        raise typer.Exit(1) from None
    typer.echo("Applied: " + ", ".join(applied) if applied else "Database is up to date.")


@app.command()
def doctor(
    config: Path = Path("config/kb.yaml"), json_output: bool = typer.Option(False, "--json")
):
    """Probe actual dependencies; any failed check returns exit code 1."""
    cfg = _settings(config)
    checks = run_doctor(cfg)
    if json_output:
        from dataclasses import asdict

        typer.echo(json.dumps([asdict(check) for check in checks], indent=2))
    else:
        for check in checks:
            typer.echo(f"{'PASS' if check.ok else 'FAIL'} {check.name}: {check.detail}")
    if not all(check.ok for check in checks):
        raise typer.Exit(1)


@repo_app.command("add")
def repo_add(
    url: str,
    name: str = typer.Option(..., "--name"),
    branch: str = "main",
    groups: str = "public",
    local: bool = typer.Option(False, "--local", help="URL is an absolute local repo path."),
    config: Path = Path("config/kb.yaml"),
):
    """Clone and register a public HTTPS repository, or a local one with --local."""
    from kb.ingest import register_repo

    cfg = _settings(config)
    try:
        register_repo(cfg, url, name, branch, groups.split(","), local=local)
    except Exception:
        typer.echo(
            "Repository registration failed; check the public URL, branch and database.", err=True
        )
        raise typer.Exit(1) from None
    typer.echo(f"Registered {name} ({branch}).")


@app.command()
def ingest(
    repo: str | None = None,
    config: Path = Path("config/kb.yaml"),
    json_output: bool = typer.Option(False, "--json"),
    enqueue: bool = False,
    stage: str = "all",
):
    """Snapshot, scan and index Java source; stages are idempotent."""
    if stage not in {"all", "enrich"}:
        raise typer.BadParameter("Use all or enrich")
    _update("enrich" if stage == "enrich" else "ingest", repo, config, json_output, enqueue)


@app.command()
def sync(
    repo: str | None = None,
    config: Path = Path("config/kb.yaml"),
    json_output: bool = typer.Option(False, "--json"),
    enqueue: bool = False,
):
    """Fetch and parse changed files; embed only changed chunks."""
    _update("sync", repo, config, json_output, enqueue)


@app.command()
def reconcile(
    repo: str | None = None,
    config: Path = Path("config/kb.yaml"),
    json_output: bool = typer.Option(False, "--json"),
    enqueue: bool = False,
):
    """Compare tree blob hashes and repair mismatched files."""
    _update("reconcile", repo, config, json_output, enqueue)


def _update(kind, repo, config, json_output, enqueue):
    from kb.ingest import repo_names
    from kb.jobs import PostgresJobQueue, run_one
    from kb.watch import handlers

    cfg = _settings(config)
    try:
        names = [repo] if repo else repo_names(cfg)
        if not names:
            raise ValueError("Register at least one repository")
        queue = PostgresJobQueue(cfg.db_url)
        for name in names:
            job_id = queue.enqueue(name, kind)
            outcome = (
                None
                if enqueue
                else run_one(
                    queue,
                    handlers(cfg, progress=lambda message: typer.echo(message, err=True)),
                    job_id=job_id,
                )
            )
            payload = {"job_id": job_id, "repo": name, "status": "queued"}
            if outcome is not None:
                payload.update(status=outcome["status"])
                if outcome.get("result") is not None:
                    payload.update(outcome["result"])
                if "error" in outcome:
                    payload["error"] = outcome["error"]
            if json_output:
                typer.echo(json.dumps(payload))
            else:
                typer.echo(json.dumps(payload))
            if outcome is not None and "error" in outcome:
                raise typer.Exit(1)
    except typer.Exit:
        raise
    except Exception:
        typer.echo(
            "Repository update failed; check tools, budgets and services. Scan gate enforced.",
            err=True,
        )
        raise typer.Exit(1) from None


@app.command()
def reembed(
    model: str = typer.Option(..., "--model"),
    repo: str | None = None,
    config: Path = Path("config/kb.yaml"),
    json_output: bool = typer.Option(False, "--json"),
    enqueue: bool = False,
):
    """Build another configured model's vectors without reparsing source."""
    cfg = _settings(config)
    if model not in cfg.embed.models or not cfg.embed.models[model].enabled:
        raise typer.BadParameter("Model must be configured and enabled")
    _update("reembed:" + model, repo, config, json_output, enqueue)


@app.command()
def worker(config: Path = Path("config/kb.yaml"), once: bool = False):
    """Run queued jobs; --once claims at most one job and exits."""
    from kb.jobs import PostgresJobQueue, run_one
    from kb.watch import handlers

    cfg = _settings(config)
    queue = PostgresJobQueue(cfg.db_url)
    try:
        while True:
            outcome = run_one(queue, handlers(cfg))
            if outcome is not None:
                typer.echo(json.dumps(outcome))
            if once:
                if outcome is None:
                    typer.echo(json.dumps({"status": "idle"}))
                elif "error" in outcome:
                    raise typer.Exit(1)
                return
            if outcome is None:
                time.sleep(1)
    except KeyboardInterrupt:
        return
    except typer.Exit:
        raise
    except Exception:
        typer.echo("Worker failed; check database and service connectivity.", err=True)
        raise typer.Exit(1) from None


@app.command()
def watch(config: Path = Path("config/kb.yaml"), once: bool = False):
    """Poll remote heads, enqueue updates and drain jobs; reconcile daily."""
    from kb.watch import watch as watch_repos

    cfg = _settings(config)
    failed = False

    def report(outcome):
        nonlocal failed
        failed |= outcome.get("status") == "failed" or "fetch_failed" in outcome
        typer.echo(json.dumps(outcome))

    try:
        watch_repos(cfg, once=once, progress=report)
    except KeyboardInterrupt:
        return
    except Exception:
        typer.echo("Watcher failed; check database and source connectivity.", err=True)
        raise typer.Exit(1) from None
    if failed:
        raise typer.Exit(1)


@app.command()
def search(
    query: str,
    mode: str = "vector",
    repo: str | None = None,
    k: int | None = None,
    as_group: str | None = typer.Option(None, "--as"),
    json_output: bool = typer.Option(False, "--json"),
    config: Path = Path("config/kb.yaml"),
):
    """Hybrid, vector or keyword search with commit/line citations."""
    from kb.retrieve.hybrid import search_code

    cfg = _settings(config)
    if mode not in {"vector", "hybrid", "keyword"}:
        raise typer.BadParameter("Use hybrid, vector or keyword")
    selected_groups = (
        as_group
        if as_group is not None
        else os.environ.get("KB_GROUPS", ",".join(cfg.acl.default_groups))
    )
    groups = selected_groups.split(",")
    try:
        hits = search_code(cfg, query, groups=groups, mode=mode, repo=repo, k=k)
    except Exception:
        typer.echo(
            "Search failed; check reader credentials, groups and the active embedding model.",
            err=True,
        )
        raise typer.Exit(1) from None
    if json_output:
        typer.echo(json.dumps([hit.model_dump() for hit in hits]))
    else:
        for rank, hit in enumerate(hits, 1):
            typer.echo(f"{rank}. {hit.nkey} ({hit.score:.4f})\n   {hit.citation}\n{hit.content}\n")


@app.command()
def impact(
    nkey: str,
    hops: int = 8,
    rels: str | None = None,
    direction: str = typer.Option(
        "dependents", help="dependents: what a change affects; both: every linked artifact."
    ),
    limit: int = typer.Option(500, min=1, max=500),
    as_group: str | None = typer.Option(None, "--as"),
    json_output: bool = typer.Option(False, "--json"),
    config: Path = Path("config/kb.yaml"),
):
    """Walk dependents across languages and return visible source citations."""
    from kb.retrieve.graph import impact as walk_impact

    cfg = _settings(config)
    selected = (
        as_group
        if as_group is not None
        else os.environ.get("KB_GROUPS", ",".join(cfg.acl.default_groups))
    )
    try:
        hits = walk_impact(
            cfg,
            nkey,
            groups=selected.split(","),
            hops=hops,
            rels=rels.split(",") if rels is not None else None,
            limit=limit,
            direction=direction,
        )
    except Exception:
        typer.echo("Impact lookup failed; check groups, source key and traversal limits.", err=True)
        raise typer.Exit(1) from None
    if len(hits) == limit:
        typer.echo(
            f"Showing the nearest {limit} results; deeper dependents may be omitted. "
            "Narrow --rels or --hops, or raise --limit.",
            err=True,
        )
    if json_output:
        typer.echo(json.dumps([hit.model_dump() for hit in hits]))
    else:
        for hit in hits:
            typer.echo(f"{hit.depth}: {hit.nkey} [{hit.rel or 'start'}]\n   {hit.citation}")


@app.command("context-pack")
def context_pack_command(
    domain: str = typer.Option(..., "--domain"),
    restale: bool = typer.Option(False, "--restale", help="List stale items with code diffs."),
    context_repo: str = typer.Option("kb-context", "--context-repo"),
    json_output: bool = typer.Option(False, "--json"),
    config: Path = Path("config/kb.yaml"),
):
    """Draft a domain's business rules onto a kb-context branch (merge to verify them)."""
    from kb import context_pack as pack

    cfg = _settings(config)
    try:
        if restale:
            report = pack.restale(cfg, domain, context_repo=context_repo)
        else:
            result = pack.context_pack(cfg, domain, context_repo=context_repo)
    except ValueError as exc:
        typer.echo(str(exc), err=True)
        raise typer.Exit(2) from None
    except Exception:
        typer.echo("Context pack failed; check the context repo, database and model.", err=True)
        raise typer.Exit(1) from None
    if restale:
        if json_output:
            typer.echo(json.dumps(report))
        for row in [] if json_output else report:
            typer.echo(f"{row['item']} ({row['path']}) cites {row['cited']}:")
            typer.echo(row["diff"] or "   (no diff available for this citation)")
        return
    payload = {key: getattr(result, key) for key in ("branch", "rules", "open_questions")}
    if json_output:
        typer.echo(json.dumps({**payload, "diff_command": result.diff_command}))
    else:
        typer.echo(
            f"Drafted {result.rules} rules and {result.open_questions} open questions on "
            f"{result.branch}.\nReview with: {result.diff_command}\n"
            "Merge the branch into main to verify the rules, then run kb sync --repo "
            f"{context_repo}."
        )


@app.command("serve-mcp")
def serve_mcp(config: Path = Path("config/kb.yaml")):
    """Serve the six read-only MCP tools over stdio; caller groups come from KB_GROUPS."""
    import logging
    import sys

    cfg = _settings(config)
    # stdout is the protocol channel: everything else goes to stderr.
    logging.basicConfig(stream=sys.stderr, level=logging.WARNING, format="%(name)s: %(message)s")
    groups = os.environ.get("KB_GROUPS", ",".join(cfg.acl.default_groups)).split(",")
    from kb.mcp_server import build_server

    try:
        server = build_server(cfg, groups)
    except ValueError:
        typer.echo("KB_GROUPS must list nonblank groups separated by commas.", err=True)
        raise typer.Exit(2) from None
    server.run("stdio")


@app.command("eval")
def evaluate(
    variant: str | None = None,
    golden: Path | None = None,
    as_group: str | None = typer.Option(None, "--as"),
    json_output: bool = typer.Option(False, "--json"),
    check: bool = typer.Option(False, "--check"),
    config: Path = Path("config/kb.yaml"),
):
    """Compare pinned retrieval variants; --check enforces the strict recall gate."""
    from kb.evaluation.run import VARIANTS, run_evaluation

    cfg = _settings(config)
    if variant is not None and variant not in VARIANTS:
        raise typer.BadParameter("Use one of: " + ", ".join(VARIANTS))
    if check and variant is not None:
        raise typer.BadParameter("Use --check with all variants")
    selected = (
        as_group
        if as_group is not None
        else os.environ.get("KB_GROUPS", ",".join(cfg.acl.default_groups))
    )
    try:
        reports = run_evaluation(
            cfg,
            variant=variant,
            golden=golden,
            groups=selected.split(","),
            progress=lambda message: typer.echo(message, err=True),
        )
    except Exception:
        typer.echo(
            "Evaluation failed; check the corpus lock, golden targets, groups and services.",
            err=True,
        )
        raise typer.Exit(1) from None
    if json_output:
        typer.echo(json.dumps(reports, indent=2))
    else:
        for report in reports:
            typer.echo(
                f"{report['variant']}: Recall@10={report['recall_at_10']:.3f}, "
                f"MRR@10={report['mrr']:.3f}, p50={report['p50_ms']:.0f}ms, "
                f"p95={report['p95_ms']:.0f}ms (run {report['id']})"
            )
    if check:
        recall = {report["variant"]: report["recall_at_10"] for report in reports}
        if not (
            recall["ast-hybrid"] > recall["ast-vector"]
            and recall["ast-hybrid"] > recall["baseline-fixed"]
        ):
            typer.echo(
                "Strict Recall@10 improvement gate not met; inspect the comparison.", err=True
            )
            raise typer.Exit(1)
