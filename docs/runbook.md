# Runbook: rerun and resume

This runbook is for whoever resumes this build, person or agent, on the original Windows 11 workstation with WSL Ubuntu and Docker Desktop.

To recreate the system at work, use `docs/workplace-rebuild-guide.md` and its current shareable PDF at `output/pdf/Workplace Code Knowledge Base Rebuild Guide.pdf`. That guide covers independent implementation contracts, the complete milestone sequence, tests, operating steps, and measured limitations. Older Word exports are not the current handoff. This runbook assumes the existing implementation and helper scripts are already present.

Milestones M0–M7 are built; the strict M2 recall-improvement gate remains open. Read `docs/learnings.md` first, then the latest continuation section of `docs/build-status.md` for test counts and limitations. The private GitHub repo is `FerozeKuraishi/code-parser-rag-pipeline`; local continuation changes may be uncommitted.

## Start services

1. **Postgres and the app containers.** Run from PowerShell or WSL in the project folder:

   ```bash
   docker compose up -d                          # Postgres only (WSL workflow)
   docker compose --profile app up -d --build    # adds kb_app DB, migrations, watcher
   ```

2. **WSL loopback bridge.** The WSL workflow needs it. Run it in its own Ubuntu terminal and leave it running:

   ```bash
   python3 scripts/wsl-loopback.py
   ```

3. **Ollama.** Run it on Windows. The models it needs are `qwen3-embedding:0.6b`, `qwen2.5-coder:14b` and `gpt-oss:20b` (the local MCP agent). Check them with:

   ```bash
   bash scripts/kb-wsl.sh kb doctor
   ```

## Verify everything (WSL)

Create the disposable database once on a fresh installation: `docker exec kb-local-postgres-1 createdb -U kb kb_test`. The fixtures require a database name ending in `_test` and create/drop isolated schemas there.

```bash
bash scripts/kb-wsl.sh ruff check src tests scripts && bash scripts/kb-wsl.sh ruff format --check src tests scripts
KB_TEST_DB_URL=postgresql://kb:kb@127.0.0.1:15432/kb_test bash scripts/test-wsl.sh
```

If `.build/` or the venv is missing, for example on a fresh clone, bootstrap first:

```bash
bash scripts/bootstrap-wsl.sh
```

## Rebuild the indexes

### WSL index (database `kb`, data in `~/.local/share/kb-local/data`)

```bash
bash scripts/kb-wsl.sh kb repo add https://github.com/spring-petclinic/spring-petclinic-rest.git --name petclinic-rest --branch master --groups public
bash scripts/kb-wsl.sh kb repo add https://github.com/spring-petclinic/spring-petclinic-angular.git --name petclinic-angular --branch master --groups public
bash scripts/kb-wsl.sh kb repo add --local "/mnt/e/Code Parser-RAG Pipeline" --name kb-corpus --branch main --groups public
bash scripts/kb-wsl.sh kb repo add --local ~/kb-context --name kb-context --branch main --groups public
for r in petclinic-rest petclinic-angular kb-corpus kb-context; do bash scripts/kb-wsl.sh kb ingest --repo $r --json; done
```

These repos are already registered and indexed on this workstation. `kb repo add` is idempotent, and `kb sync --repo <name>` updates an index incrementally.

The public Terraform and Oracle measurement checkouts are also registered locally:

```bash
bash scripts/kb-wsl.sh kb repo add --local ~/kb-measure/terraform-aws-vpc --name terraform-aws-vpc --branch master --groups public
bash scripts/kb-wsl.sh kb repo add --local ~/kb-measure/db-sample-schemas --name oracle-ddl --branch main --groups public
for r in terraform-aws-vpc oracle-ddl; do bash scripts/kb-wsl.sh kb ingest --repo "$r" --json; done
```

On a new machine, clone the public URLs listed in `corpus/repos.yaml` into those paths first. The manifest deliberately limits Terraform to five root-module files and Oracle to Customer Orders definitions. Broader examples, installers and unsupported Oracle DDL are measured separately, not silently dropped from a purported full ingestion. None of the public repositories is built or executed. A manifest or parser edit invalidates publication markers for all repos; run `kb sync` for each registered repo before `kb eval`.

### Docker index (database `kb_app`, volume `kb-local_kb-data`)

Compose mounts this checkout read-only at `/sources/kb-local` and a separate context checkout at `/sources/kb-context`. The latter defaults to ignored `.build/docker-kb-context`; set `KB_DOCKER_CONTEXT_DIR` to select another checkout. Both must be Git repositories before registration. The image trusts these exact worktree and `.git` paths to handle Windows bind-mount ownership.

```bash
docker exec kb-local-kb-watch-1 kb repo add --local /sources/kb-local --name kb-corpus --branch main --groups public
docker exec kb-local-kb-watch-1 kb repo add --local /sources/kb-context --name kb-context --branch main --groups public
```

The watcher ingests registered repos automatically. On this workstation both are indexed. Docker's context checkout contains only the audited public README and Petclinic domain configuration; it has no draft rules. The unreviewed `owners` branch remains solely in `~/kb-context`. Review and merge rules deliberately in the checkout you intend to publish.

### Inspect distributable artifacts

```bash
.build/tools/uv build --offline
bash scripts/kb-wsl.sh python scripts/check-artifacts.py
```

The check covers all implementation modules, generated-parser license notices, migrations, public fixtures, and Docker/MCP launch inputs. Credentials, runtime data and worker transcripts must remain excluded.

## Acceptance checks

| Milestone | Command | Expected result |
| --- | --- | --- |
| M5 | `kb impact 'table:PUBLIC.OWNERS'` | Owner entity, repository, controller, `api:GET /owners/{ownerId}` and the Angular `OwnerService.getOwnerById` |
| M6 | `bash scripts/kb-wsl.sh python scripts/local-mcp-agent.py --model gpt-oss:20b "<golden question>"` | An answer with a citation taken from a tool result |
| M6 | VS Code or Claude Code, through the checked-in `.vscode/mcp.json` and `.mcp.json` | The same, interactively |
| M7 | `kb search "How do we charge a card with acme-pay and which error codes can it return?" --mode hybrid` | v2 documents only |
| M7 | `kb context-pack --domain owners`, then review, merge and `kb sync --repo kb-context` | Merged rules load as `verified` layer 4 items; changing their cited code makes them `stale` |
| Retrieval | `kb eval --json` | Post-M5 numbers recorded in the build status |

## Waiting for your decision

1. **Search routing.** API and config chunks outrank Java code for "find the code" questions; recall fell from 1.0 to 0.967 after M5. Options: route by question intent or source type, or relabel the golden answers that are now legitimately correct and validate on held-out questions. See the M5 section of the build status.
2. **The `owners` context pack.** The branch `pack/owners/2026-11-12` in `~/kb-context` holds 18 drafts from `qwen2.5-coder:14b`. Review them, fix or remove over-claims (for example BR-OWNERS-001, about pets being deleted with their owner), then merge.

## Remaining work

- Improve broad-corpus parser coverage: utPLSQL has 23 failures out of 259 attempts, Terraform has 2 oversized blocks out of 77 attempts, and Oracle has 16 failures out of 88 decoded SQL files after rejecting unsupported syntax explicitly. One non-UTF-8 Oracle file is skipped and reported. These are file-level exception rates, not proof of complete semantic coverage.
- Improve retrieval quality against a separate held-out set before changing search defaults.
- Review the context-pack drafts before merging them.
