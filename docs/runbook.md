# Runbook: rerun and resume

This runbook is for whoever resumes this build, person or agent, on the original Windows 11 workstation with WSL Ubuntu and Docker Desktop.

As of November 12, 2026, milestones M0–M7 are built, 380 tests pass, and the latest commit is on the private GitHub repo `FerozeKuraishi/code-parser-rag-pipeline`. Read `docs/learnings.md` first, then `docs/build-status.md`.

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

```bash
bash scripts/kb-wsl.sh ruff check src tests scripts && bash scripts/kb-wsl.sh ruff format --check src tests scripts
bash .build/test-m1.sh            # full suite against kb_test (about 5 minutes; expect 380 passed)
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

### Docker index (database `kb_app`, volume `kb-local_kb-data`)

Register repos with `docker compose --profile app run --rm kb repo add …`. The `kb-watch` service then ingests them on its own. Local repos such as `kb-corpus` and `kb-context` are not visible to the containers unless they are mounted.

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

- Measure the spec's open question about the utPLSQL parse-error rate.
- Ingest the public Terraform and Oracle DDL corpora.
- Make the local repositories visible to the Docker deployment by mounting them.
