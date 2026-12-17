# Usage and operations

[← Repository overview](../README.md) · [Visual guide](visual-guide.md)

Implementation of milestones M0–M7 in `spec/`: structure-aware ingestion, incremental sync, vector/keyword/hybrid search, cross-language impact, a six-tool MCP server, vendor version pinning and reviewed context packs. Python, Postgres and models run locally. The strict hybrid-recall improvement gate remains unmet; vector search remains the default, and summaries and reranking remain disabled after evaluation. Context-pack drafts require human review before merging. See `docs/build-status.md` for measured results and remaining limitations, and `docs/runbook.md` for local commands.

Python runs in WSL2, Postgres in Docker Desktop, and models in Windows Ollama. The existing Ubuntu 22.04 distro is supported with managed Python 3.12; the target distro in the spec is Ubuntu 24.04.

For an independent workplace rebuild where this code cannot be imported, see [the reconstruction guide](workplace-rebuild-guide.md). It includes implementation history, contracts, validation steps, and unresolved acceptance work without pipeline source code.

## Bootstrap

Run `bash scripts/bootstrap-wsl.sh` in Ubuntu. This downloads checksum-verified uv 0.13.7, gitleaks 8.30.1, Python 3.12, and the locked Python dependencies. Run `docker compose up -d --wait` from a Docker-enabled terminal. The stack is named `kb-local`, and its database binds only to localhost.

Pull the configured models from a Windows terminal:

```powershell
ollama pull qwen3-embedding:0.6b
ollama pull qwen2.5-coder:14b
```

Configuration is in `config/kb.yaml`. Copy `.env.example` to `.env` for local overrides. Relevant environment variables are `KB_DB_URL`, `KB_READER_DB_URL`, `KB_OLLAMA_URL`, `KB_GITLEAKS_PATH` and `KB_DATA_ROOT`. Environment variables take precedence over `.env`, then YAML. Paths in YAML resolve from the project root (the parent of `config/`). Bootstrap also prewarms the Java grammar and token encoding; runtime fails before fetching missing token data.

After bootstrap, run `python3 scripts/configure-runtime.py` in Ubuntu to put the scanner and corpus data under `~/.local/share/kb-local/`. This has been done on the current workstation. It preserves existing database settings and leaves the shared source checkout in place.

### WSL NAT networking on this workstation

The installed WSL distro uses NAT, so Linux localhost does not reach Windows Ollama. An existing Linux service also occupies port 5432. Run the project bridge in a separate Ubuntu terminal:

```bash
python3 scripts/wsl-loopback.py
```

The bridge binds only WSL loopback: port 15432 forwards to Windows Postgres port 5432; port 11434 forwards to Windows Ollama port 11434. It uses a fixed Windows PowerShell byte relay through WSL interop. It does not modify WSL configuration, the firewall, or existing services. Stop with Ctrl-C. The ignored local `.env` already selects these endpoints and the downloaded gitleaks binary.

For integration tests on this workstation, use port **15432** in `KB_TEST_DB_URL`. If mirrored networking is enabled later, the bridge can be removed and the default localhost URLs restored. The bridge adds development overhead; do not use its latency as a retrieval benchmark.

## Run

From Ubuntu, in the checkout:

```bash
bash scripts/kb-wsl.sh kb init
bash scripts/kb-wsl.sh kb doctor
bash scripts/kb-wsl.sh kb doctor --json
bash scripts/kb-wsl.sh pytest tests/unit -q
```

## Index and search Java

```bash
bash scripts/kb-wsl.sh kb repo add \
  https://github.com/spring-petclinic/spring-petclinic-rest.git \
  --name petclinic-rest --branch master --groups public
bash scripts/kb-wsl.sh kb ingest --repo petclinic-rest --json
bash scripts/kb-wsl.sh kb search \
  'Where is an owner telephone number validated?' \
  --mode vector --repo petclinic-rest --k 5
```

`kb ingest` snapshots the fetched commit rather than the working tree, drops denied files, runs gitleaks, redacts findings, verifies the scan gate, parses Java, embeds uncached chunks, and publishes one database transaction. A per-repo filesystem lock protects staging; database publication also checks the previous watermark. Model calls happen before the write transaction. Failed embeddings preserve the previous generation; retries reuse saved vectors. The clone is never built or executed.

Java methods and class outlines have stable keys. Context headers omit commit IDs and line numbers, so line shifts do not invalidate embeddings. Whitespace normalization preserves string literals. Oversized methods split between AST children; a child that cannot fit fails loudly. Tiny methods currently retain individual natural keys rather than being merged. Checked-in golden chunk output makes parser changes reviewable.

Search connects using `kb_reader`, sets caller groups transaction-locally, and returns commit/line citations. Select groups with `--as public` or `KB_GROUPS`; an explicitly empty group value fails closed. Vector search remains the default. The local bridge adds latency, so its timings are not an engine-performance benchmark.

## Hybrid search and evaluation

Incremental updates and polling use the same persistent job queue:

```bash
bash scripts/kb-wsl.sh kb sync --repo petclinic-rest --json
bash scripts/kb-wsl.sh kb reconcile --repo petclinic-rest --json
bash scripts/kb-wsl.sh kb sync --repo petclinic-rest --enqueue --json
bash scripts/kb-wsl.sh kb worker --once
bash scripts/kb-wsl.sh kb watch --once
bash scripts/kb-wsl.sh kb watch
```

Sync parses only Git-changed files and embeds only changed chunk hashes. Reconcile compares stored blob SHAs, including after a force push. Both publish chunks, vector retirement, per-file links, stale citations and the watermark atomically. Snapshot scanning still checks the complete pinned tree; incremental parsing does not skip the secret gate. A chunker version change triggers a full parse.

Ingest, sync and reconcile enqueue jobs and normally execute their job immediately. If another worker owns the repo, the command reports `queued`; run `worker` or `watch` to process it. `--enqueue` always leaves execution to a worker. Claims use `FOR UPDATE SKIP LOCKED`; a session advisory lock owns each repo while the short claim transaction commits before model work. A terminated worker releases ownership automatically, allowing immediate recovery. Each job gets at most three attempts. Only exception types are stored. Polling isolates fetch failures by repo and reconciles on startup and daily. Ctrl-C stops the worker or watcher.

```bash
bash scripts/kb-wsl.sh kb search 'OwnerMapper.toOwner' --mode hybrid --repo petclinic-rest
bash scripts/kb-wsl.sh kb search 'telephone validation' --mode keyword --repo petclinic-rest --source-type code
bash scripts/kb-wsl.sh kb repo pin --name petclinic-rest --sha a4cb2c86272265c2916023074a771463f7114104
bash scripts/kb-wsl.sh kb eval --json
bash scripts/kb-wsl.sh kb eval --variant ast-hybrid-symbols --json
bash scripts/kb-wsl.sh kb eval --check
```

`kb repo add --pin-sha <40-hex>` and `kb repo pin --name <repo> --sha <40-hex>` (or `--clear`) lock a repository to an exact commit so `kb sync`, `kb reconcile` and `kb watch` never advance evaluation corpora past `eval/corpus-lock.yaml`. `--source-type` filters CLI searches to specific artifact types (for example `--source-type code`).

Keyword queries split identifiers, drop stop words and join safe terms with OR. Exact symbols rank before general text matches; trigrams provide approximate symbol matches. Hybrid uses vector and keyword candidate lists with reciprocal rank fusion in one reader-role SQL statement. `search.keyword_gate: exact_symbol` activates lexical fusion only when an extracted identifier exactly matches a visible symbol. `always` enables unconditional fusion. Keyword-only search always searches text and requires no model call.

`eval/golden.yaml` contains 30 development questions, with 15 natural-language and 15 exact-name questions. `eval/heldout.yaml` holds 30 independently labeled held-out questions (`h001`–`h030`) against the same lock; `python -m kb.evaluation.holdout` validates both sets together, and `kb eval --golden eval/heldout.yaml` scores it. Do not tune on the held-out set: score it once per frozen candidate. `eval/fresh/questions.yaml` is a third set of 30 (`f001`–`f030`) across `petclinic-rest`, `petclinic-angular` and `terraform-aws-vpc`, with its own lock beside it; it was scored once for milestone 5. `eval/corpus-lock.yaml` pins the indexed commit. Before inference the harness checks ground truth visibility and corpus versions, then holds publication locks so all variants see the same generation. Reports record the golden and implementation hashes, model, effective settings and per-question ranked citations; they omit source bodies and credentials.

The four variants are `baseline-fixed` (1000-character fragments), `ast-vector`, `ast-hybrid` (unconditional RRF with length-normalized keyword rank), and `ast-hybrid-symbols` (fusion gated by exact symbols). The baseline is isolated from production data and receives credit for actual source-symbol overlaps, even for partial methods. AST variants both retain M1 context headers; this comparison does not isolate header ablation.

Earlier recorded measurements on the frozen development set (the newer November 13 results are in the [repository overview](../README.md#measured-results)):

| Variant | Recall@10 | MRR@10 |
| --- | ---: | ---: |
| Fixed-character baseline | 0.900 | 0.621 |
| AST vector | 1.000 | 0.881 |
| AST unconditional hybrid | 0.967 | 0.754 |
| AST symbol-gated hybrid | 1.000 | 0.917 |

The gated variant improves rank quality while retaining perfect recall on this set. On the held-out set (December 17, 2026, runs 110–113) it also found all 30 targets (Recall@10 1.000, MRR@10 0.926), against 0.900 and 0.776 for unconditional hybrid and 1.000 and 0.893 for vector search; see [build status](build-status.md#parser-plan-milestone-4-merge-scores-across-parts-of-one-artifact-december-17-2026). Unconditional RRF does not meet the spec's strict recall-improvement criterion. `kb eval --check` therefore exits **1** on this corpus, after printing the results. The gate requires unconditional `ast-hybrid` to beat both baselines on Recall@10; a tie does not pass. No default was changed to hide that result.

The opt-in `ast-hybrid-weighted` variant (`kb eval --variant ast-hybrid-weighted`) runs unconditional hybrid with the keyword channel at half weight (`search.keyword_weight: 0.5`; the default is 1.0). On the fresh sample it scored Recall@10 0.967 and MRR@10 0.841, against 0.933 and 0.814 for unconditional hybrid, 1.000 and 0.856 for vector search, and 1.000 and 0.881 for the symbol-gated default. It also gained one question on the development and held-out sets. It still does not beat vector search on recall, so the strict gate stays open; see [build status](build-status.md#parser-plan-milestone-5-one-predeclared-keyword-weight-december-17-2026).

Recall@10 here is the fraction of questions with any expected key/path in the first ten results; MRR@10 uses that first relevant rank. Query embedding latency is included, document-index preparation is excluded, and all variants warm the model first. Baseline ranking runs in memory while AST variants query Postgres through the bridge, so latency numbers should not be treated as a fair database-speed comparison. Detailed reports live under the configured data root at `eval/<run-id>/` and summaries in `kb_eval_run`.

To inspect per-question gains, losses and rank shifts between two saved runs offline:

```bash
E=~/.local/share/kb-local/data/eval
bash scripts/kb-wsl.sh kb eval-compare $E/66/ast-vector.json $E/68/ast-hybrid-symbols.json
```

`kb eval-compare` recomputes metrics from question rows, refuses incompatible corpora/indexes/models, and never prints source bodies or credentials.

`kb init` checks migration hashes and serializes concurrent initializations. `kb doctor` probes the actual configured embedding and generation models; missing services cause a nonzero exit code. It does not pull models automatically. Logs and errors must not disclose database passwords or model inputs.

An ignored `config/smoke.local.yaml` on this workstation selects the already installed `granite4.2:3b` generator while retaining the real Qwen embedding model. Run `bash scripts/kb-wsl.sh kb doctor --config config/smoke.local.yaml` for that wiring check. It does not measure summary quality or replace the spec's Qwen summary-model acceptance.

## Optional summaries, reranking and model changes

```bash
bash scripts/kb-wsl.sh kb ingest --repo petclinic-rest --stage enrich --json
bash scripts/bootstrap-reranker.sh
bash scripts/kb-wsl.sh kb eval --variant ast-hybrid-summary --json
bash scripts/kb-wsl.sh kb eval --variant ast-hybrid-rerank --json
bash scripts/kb-wsl.sh kb reembed --model qwen3-embedding:0.6b --repo petclinic-rest --json
```

`--stage enrich` reads published chunks without reparsing or fetching a newer commit. Structured local generation validates a JSON schema and retries malformed output once. Summary cache keys include the source hash, model and prompt version; each layer 2 chunk stores that provenance and a timestamp. Set `generate.summaries_enabled: true` to maintain summaries during normal updates. Set `search.include_summaries: true` to retrieve them. Both defaults remain disabled until their measured rank quality is accepted. Generated summaries inherit source citations and are inferred material, never verified business rules.

The optional CPU reranker uses sentence-transformers 5.1.2 and a pinned Apache-2.0 BAAI model revision. The separate bootstrap downloads its dependencies and safetensors weights; retrieval loads only local files. Set `rerank.enabled: true` after evaluation to rerank up to 40 authorized candidates. The implementation follows the official [CrossEncoder API](https://sbert.net/docs/package_reference/cross_encoder/model.html) and [Ollama structured-output API](https://github.com/ollama/ollama/blob/main/docs/api.md).

`kb reembed` uses the queue and existing chunk/cache data, creates the target model's HNSW index after loading, and preserves the active model and source watermark. Only configured, enabled 1024-dimensional models are supported. A failed run publishes no partial target generation; retrying reuses cached vectors. Change `embed.active` separately when ready to query the new model.

The WSL wrappers now put the Python environment at `$XDG_DATA_HOME/kb-local/venv` or `~/.local/share/kb-local/venv`; source stays in the shared checkout. Run `bash scripts/bootstrap-wsl.sh` once after pulling this change. The optional reranker bootstrap installs its extra dependencies into the same environment.

## Multi-language corpus and impact

M5 adds TypeScript/Angular, OpenAPI, SQL DDL, PL/SQL, Terraform, YAML/properties, Markdown and Avro/JSON Schema chunkers, plus the `kb_edge` links graph. `corpus/repos.yaml` limits the Angular corpus to its services and environment files.

```bash
bash scripts/kb-wsl.sh kb repo add https://github.com/spring-petclinic/spring-petclinic-angular.git \
  --name petclinic-angular --branch master --groups public
bash scripts/kb-wsl.sh kb ingest --repo petclinic-rest --json
bash scripts/kb-wsl.sh kb ingest --repo petclinic-angular --json
bash scripts/kb-wsl.sh kb impact 'table:PUBLIC.OWNERS'
bash scripts/kb-wsl.sh kb impact 'table:PUBLIC.OWNERS' --rels reads,uses_type,calls,exposes,route_alias,calls_api --json
bash scripts/kb-wsl.sh kb impact 'table:PUBLIC.OWNERS' --direction both --hops 2
```

By default, `kb impact` returns dependents: what a change to the starting key affects. It follows each relationship against its dependency arrow. For example, `Owner reads table` leads from the table to the entity, while `controller exposes api` leads from the controller to the operation. `--direction both` ignores direction, matching the spec's undirected walk. API keys that differ only in path-template names, such as `/pettypes/{typeId}` and `/pettypes/{petTypeId}`, are treated as one node, because OpenAPI defines such paths as identical. Results are sorted by depth, deduplicated by citation and capped by `--limit` (default and maximum 500). When the cap is reached, a warning appears on stderr. The walk can pass through edges whose endpoints the caller cannot see, but it returns only authorized chunks.

Angular `HttpClient` calls resolve imported `environment` constants, class fields and local `const` URLs. Mutated or computed URLs are never guessed. Controllers that implement generated `*Api` interfaces bind to operations by `operationId`. The contract's literal server URL adds a `route_alias` from the client-visible path (`/petclinic/api/owners/{ownerId}`) to the contract path (`/owners/{ownerId}`).

## Python, Kotlin, JavaScript and large templates

The parser registry also dispatches Python (`.py`), Kotlin and Gradle Kotlin (`.kt`, `.kts`), and JavaScript (`.js`, `.jsx`, `.mjs`, `.cjs`) over a shared recursive concrete-syntax split/merge engine (`structural.py`). Chunks preserve source citations and ACLs; headers count toward the 1,500-token hard limit, and indivisible oversized leaves fail closed rather than truncating.

Python emits module/class outlines, functions, constants, conservative lexical imports/calls and literal Flask routes, plus static `sqlite3` `CREATE TABLE` declarations (`embedded_table`) citing their Python source lines. Kotlin and JavaScript expose declaration/source units and containment while preserving JS automatic semicolon insertion in AST hashes. Large HTML templates use the same splitter with clean JS/CSS grammar injections. Domain scoping (`domain.yaml` `packages`) and glossary generation in `kb context-pack` cover `java:`, `py:`, `kt:`, `ts:`, `js:` and `table:` keys.

## Docker Desktop deployment

The app also runs as containers beside the Postgres service, with no WSL, `uv` or loopback bridge required. Run these from PowerShell or WSL in the project folder:

```bash
docker compose --profile app up -d --build        # postgres + kb_app database + migrations + watcher
docker compose --profile app run --rm kb doctor --json
docker compose --profile app run --rm kb repo add https://github.com/spring-petclinic/spring-petclinic-rest.git \
  --name petclinic-rest --branch master --groups public
docker compose --profile app run --rm kb repo add https://github.com/spring-petclinic/spring-petclinic-angular.git \
  --name petclinic-angular --branch master --groups public
docker compose logs -f kb-watch                    # the watcher ingests newly registered repos
docker compose --profile app run --rm kb search 'telephone validation' --mode hybrid
docker compose --profile app run --rm kb impact 'table:PUBLIC.OWNERS' --json
```

- **Isolation.** The containers use their own database (`kb_app`, created on first start in the same Postgres container) and a `kb-data` volume. They never share clones, caches or index rows with the WSL setup, so both can run at once. Plain `docker compose up -d` still starts only Postgres.
- **Models.** Containers reach the Windows Ollama at `host.docker.internal:11434`; override it with `KB_DOCKER_OLLAMA_URL`. The caller groups default to `public`; override them with `KB_DOCKER_GROUPS`.
- **Image contents.** The image (`kb-local-app:0.1.0`) is built from `uv.lock` with the pinned gitleaks release and token encoding, verified by checksum at build time. It runs as a non-root user and makes no bootstrap downloads at runtime. The optional reranker is not included.
- **Commits.** Registration clones the current branch head, so the container index can be newer than the WSL index's pinned commit. `kb eval` in the container refuses to run when its corpus lock does not match.
- **Reset.** `docker compose --profile app down` stops the app. Adding `-v` also deletes both volumes, **including the WSL setup's Postgres data**, so to reset only the app, drop the `kb_app` database and the `kb-local_kb-data` volume instead.

## Vendor docs, business context and staleness

Vendor documentation lives under `vendor/<vendor>/<version>/` and is keyed `vendor:<vendor>:<version>:<doc>#<unit>`. It can be OpenAPI, PDF or Markdown. Each PDF table becomes its own chunk, and PDF citations use page numbers. An integration registry entry, `registry/<vendor>.yaml`, pins the version the adapter uses. Search then answers vendor questions only from that version, while other versions stay reachable by key. This project's `corpus/` holds the fictional acme-pay fixture: a v2 and a v3 API, a v2 error-code PDF, and a registry entry pinning v2.

```bash
bash scripts/kb-wsl.sh kb repo add --local "/mnt/e/Code Parser-RAG Pipeline" --name kb-corpus   --branch main --groups public
bash scripts/kb-wsl.sh kb ingest --repo kb-corpus --json
```

Business rules live in a separate local Git repo, `kb-context`, under `domains/<D>/business-rules/BR-<D>-<nnn>-<slug>.md`. The domain's scope is defined in `domains/<D>/domain.yaml`, which lists `repos`, `packages` and `schemas`, plus optional `entry_points` glob patterns.

```bash
bash scripts/kb-wsl.sh kb repo add --local ~/kb-context --name kb-context --branch main --groups public
bash scripts/kb-wsl.sh kb context-pack --domain owners          # drafts onto pack/owners/<date>
git -C ~/kb-context diff main...pack/owners/<date>              # review
git -C ~/kb-context merge --no-ff pack/owners/<date>            # merging = verifying
bash scripts/kb-wsl.sh kb sync --repo kb-context                # loads merged rules as layer 4
bash scripts/kb-wsl.sh kb context-pack --domain owners --restale  # stale rules with code diffs
```

- **Drafting.** The local generator writes the drafts using the spec's `rules-v1` prompt and a validated JSON schema. A rule whose citations don't resolve moves to `open-questions.md`.
- **Access.** Evidence is read with the context repo's own access groups, so a pack never exposes code that its readers could not already see.
- **Verification.** Only the `main` branch is ingested. A merged rule becomes `verified`, and its reviewer is the author of the merge commit.
- **Staleness.** When any cited symbol's content changes, the rule becomes `stale`. It returns to `verified` when a reviewer updates the citation and merges again.

## MCP server for VS Code, Claude Code and Claude Desktop

`kb serve-mcp` serves six read-only tools over stdio:

| Tool | What it returns |
| --- | --- |
| `search_code` | Ranked units with citation, layer label and score; `source_types` filter, for example `["code"]` |
| `get_symbol` | All parts of a unit, with its parent outline and inferred summary |
| `find_dependents` | Impact results grouped by relationship |
| `get_api_contract` | The operation for a contract or client URL (parameter names may differ), its exposing controller and calling clients |
| `get_vendor_integration` | Registry entry, docs, adapters and network paths; empty until M7 data exists |
| `get_business_context` | Verified items first, drafts and stale items labelled, each with citations; empty until M7 |

**Security model.** Caller groups come from the server's `KB_GROUPS`, never from a tool argument. Every lookup runs as `kb_reader` under row-level security, so missing and unauthorized keys look identical. stdout carries only the protocol. Errors reach the client as a sanitized message, and the server log records only the exception type.

The checked-in client configurations run the server inside the Docker watcher container, so neither WSL nor the bridge is involved. Start the stack first with `docker compose --profile app up -d`.

- **Claude Code** (CLI or the VS Code extension): `.mcp.json` at the project root. Approve the `kb` server when prompted.
- **VS Code agent mode**: `.vscode/mcp.json`.
- **Claude Desktop**: add the same server to `%APPDATA%\Claude\claude_desktop_config.json`:

```json
{"mcpServers": {"kb": {"command": "docker",
  "args": ["exec", "-i", "-e", "KB_GROUPS=public", "kb-local-kb-watch-1", "kb", "serve-mcp"]}}}
```

To use the WSL index instead, run `wsl -e bash -lc "cd '/mnt/e/Code Parser-RAG Pipeline' && bash scripts/kb-wsl.sh kb serve-mcp"`. This requires the loopback bridge.

**Fully local agent.** A local Ollama model can answer questions through the same tools, with no cloud model involved:

```bash
bash scripts/kb-wsl.sh python scripts/local-mcp-agent.py --model gpt-oss:20b \
  "Which version-two REST method serves a paginated owner list with a last-name filter?"
```

It prints one JSON line per question: the answer, the tools called, and whether the cited string came from a tool result. On this workstation, `gpt-oss:20b` takes 2–5 minutes per question.

## Integration tests

Create a separate empty database named `kb_test` in the local Postgres container, then explicitly opt in:

```bash
KB_TEST_DB_URL=postgresql://kb:kb@localhost:5432/kb_test \
KB_ALLOW_TEST_DB=1 bash scripts/kb-wsl.sh pytest tests/integration -q
```

Tests create isolated schemas, apply migrations, and verify rollback, checksum protection and RLS. They refuse databases whose name does not end in `_test`. Tests do not run against the development database.

Local worker transcripts are kept under ignored `.build/agents/`. See `docs/build-status.md` for acceptance evidence and remaining work.

## Local implementation workers

`scripts/local-worker.ps1` sends a bounded task file to Windows Ollama and stages a JSON proposal. It executes no model-generated commands and applies no proposed files. The orchestrator must inspect every proposal and validate allowed paths before applying changes, then run independent tests. Broad drafts from the installed general-purpose models needed substantial corrections during M0; model self-reports are not acceptance evidence.

The worker defaults to Ollama automatic GPU offload (`-GpuLayers -1`); pass `-GpuLayers 0` to force CPU or `-GpuLayers 99` when pinning all layers onto VRAM. Select its model explicitly with `-Model`; there is no implicit model choice. Small pure-function tasks with executable examples, followed by orchestrator review and independent tests, gave reliable results. Shell execution by nested local Codex workers was blocked by the environment policy, so M0 used the staged-proposal workflow.
