# Local build status

## Status: all milestones built (M0–M7); M2 strict recall gate open

M0, M1, M3, M4, M5, M6 and M7 are complete. M5, M6 and M7 passed acceptance on November 12, 2026; the details are in their sections below. The app also deploys to Docker Desktop. M2 remains open on its strict recall gate: unconditional RRF does not beat vector-only on the 30-question development set, while the symbol-gated hybrid improves MRR at the same perfect recall.

The milestone sections below preserve their historical evidence. The continuation section records the latest parser, deployment, corpus and release checks.

The existing WSL distro is Ubuntu 22.04.5, rather than the spec's Ubuntu 24.04. Project-managed Python 3.12.16 is installed without replacing or upgrading the distro. Docker Desktop runs the dedicated `kb-local-postgres-1` container with PostgreSQL 17.10 and pgvector 0.8.2. gitleaks 8.30.1 and uv 0.13.7 are installed under ignored `.build/tools/`.

WSL uses NAT and has an existing service on port 5432. `scripts/wsl-loopback.py` bridges only WSL loopback ports 15432 (project database) and 11434 (Windows Ollama), with no firewall or WSL setting changes. It is currently running as a development helper. Restart it in a separate Ubuntu terminal when needed. The ignored `.env` selects these URLs.

Local implementation workers use Ollama; the cloud orchestrator reviews and runs independent checks. Worker outputs are not acceptance evidence by themselves.

## Evidence (November 11, 2026)

- `bash scripts/bootstrap-wsl.sh` repeated successfully: Python already installed, locked dependencies reused, `kb version` returns 0.1.0, gitleaks returns 8.30.1.
- `KB_TEST_DB_URL=postgresql://kb:kb@127.0.0.1:15432/kb_test KB_ALLOW_TEST_DB=1 bash scripts/kb-wsl.sh pytest tests -q`: **47 passed** (41 unit, 6 real-Postgres integration).
- Database tests verify initialization repeatability and serialization, transaction rollback, changed/missing migration rejection, actual reader-login RLS for unset/empty/unauthorized groups, no group leakage to a fresh connection, write denial, and embedding deletion cascade.
- Configuration and CLI tests verify override precedence, no environment mutation, budgets, supported dimensions, active-model validation, safe error output, and exit codes.
- Doctor unit tests verify real endpoint calls via an injected HTTP transport, missing models without auto-pull, vector dimensions/numeric values/norm, complete generator responses, scanner failure, and sanitized remote errors.
- `bash scripts/kb-wsl.sh ruff check src tests scripts/wsl-loopback.py`: clean.
- `bash scripts/kb-wsl.sh kb init` against the development database: **Database is up to date** after the first successful migration run.
- `bash scripts/kb-wsl.sh kb doctor --config config/smoke.local.yaml --json`: **10/10 checks passed** using the real Qwen 0.6B embedder (1024 finite dimensions) and installed Granite 3B generator.
- Wheel and source-distribution builds succeeded. `python scripts/check-artifacts.py` verified all implementation modules and migration/config inputs are present, with no `.env`, caches, model proposals, local profiles, or generated data bundled.
- Default spec-profile `kb doctor --json`: **10/10 checks passed** after the summary model installed and the scanner moved to Linux storage. Both required Qwen models responded.

## Local worker observations

The local `gpt-oss:20b` Codex smoke test succeeded. A nested coding task could not run its shell commands under the current policy; do not bypass those restrictions. The staged-proposal harness used local `gpt-oss:20b` and `granite4.2:3b` for config/doctor drafts. Independent review found invalid Pydantic validators, wrong API shapes, and assumed-success checks. Those drafts were rejected or substantially corrected; the corrected code passed the tests above. Use narrower tasks and benchmark the installed coding model before delegating large modules in M1.

## M1 live acceptance evidence

- Public corpus: `spring-petclinic/spring-petclinic-rest`, Apache-2.0 license inspected; branch `master`, pinned commit `a4cb2c86272265c2916023074a771463f7114104`.
- First real ingestion: **109 Java files, 648 chunks, 648 embeddings** using local `qwen3-embedding:0.6b`.
- Repeated real ingestion: **0 embeddings generated, 648 reused**, same commit and chunk count.
- Largest `embed_text`: **1262 estimated tokens**, below configured `hard_max=1500`.
- Real vector query, "Where is an owner telephone number validated?", returned the Owner class within the top 5 along with its accessors and invalid-telephone tests.
- All five returned citations were checked against the pinned Git source and valid line ranges.
- Stage records, sanitized snapshots, embedding cache and repo clones live under `/home/feroze/.local/share/kb-local/data`, on the WSL filesystem. Shared source remains in the E: workspace.
- Evidence file: ignored `.build/validation/live-m1.json`; search output: `.build/validation/search-owner.json`.
- Tests include a planted fake token passing through actual gitleaks before the counting embedder, RLS-filtered search with a real reader login, cache reuse and a failed embedding run preserving the published generation/watermark.

## Runtime and worker notes

Earlier scanner failures were cold starts from the Windows mount. The runtime scanner now lives in Linux storage, and dependency checks allow 20 seconds for cold starts. Default-profile `kb doctor --json` has since passed all 10 checks. `scripts/configure-runtime.py` reproduces the Linux storage setup; it preserves database settings.

The local Qwen 27B coding benchmark failed during CUDA initialization and was stopped. A local Granite 8B CPU worker supplied vector and embedding-client proposals. Independent review corrected configuration lookup, client ownership and batch handling; those implementations are covered by focused tests. The drafting worker has finished and was unloaded to free memory. No model self-report was accepted as validation.

M1 keeps tiny methods as separate chunks to preserve directly queryable method keys. Oversized AST children fail closed rather than being truncated; recursive handling of unusually large compound statements remains a parser extension. Summaries are deferred to M4. The source checkout and WSL distro have not been relocated.

M2 now has a pinned golden question set and evaluation harness, detailed below. No background coding job is claimed by this status file.

Final M1 commands: `bash scripts/kb-wsl.sh ruff check src tests scripts` (clean), and `KB_TEST_DB_URL=postgresql://kb:kb@127.0.0.1:15432/kb_test KB_ALLOW_TEST_DB=1 bash scripts/kb-wsl.sh pytest tests -q` (**87 passed**). The scan regression also verifies that a nested source file named `scan.json` is included in the scan fingerprint; only the root gate manifest is excluded.

## M2 results and acceptance status

The unchanged golden file contains 30 development questions labeled from the actual pinned source before comparisons. Golden/corpus hash: `75c12d982bbe117556c148708162612cdaff99b3910b80e170a0b5b94b56fee3`. Final runs 6–9 share implementation hash `8dcda78b11877ddecf91a669a761fb3b8b905e5aa352ac2c2b8698c2f425b1a7` and hold corpus publication locks for the full evaluation.

| Run | Variant | Recall@10 | MRR@10 | p50 ms | p95 ms |
| --- | --- | ---: | ---: | ---: | ---: |
| 6 | baseline-fixed | 0.900 | 0.6212 | 88 | 496 |
| 7 | ast-vector | 1.000 | 0.8806 | 355 | 622 |
| 8 | ast-hybrid | 0.967 | 0.7540 | 296 | 405 |
| 9 | ast-hybrid-symbols | 1.000 | 0.9167 | 309 | 542 |

The reference unconditional RRF algorithm fails the strict M2 gate. Length normalization corrected some class-outline bias but did not beat vector-only. The separate exact-symbol gate avoids harming ordinary semantic queries and improves MRR on this development set. It is available explicitly through `--mode hybrid`, with `search.keyword_gate=exact_symbol`; unconditional fusion remains reproducible with `keyword_gate=always` or the `ast-hybrid` evaluation variant. No held-out improvement or strict recall win is claimed. Broader evaluation is needed before signing off that acceptance criterion; AST vector recall already has no headroom on these 30 questions.

`kb eval --check --json` completed all four variants and intentionally exited **1** with "Strict Recall@10 improvement gate not met". This is a measured quality-gate failure, separate from the automated test suite. Reports: ignored `.build/validation/eval-current.json`, detailed data-root `eval/6` through `eval/9`, and database `kb_eval_run` rows 6–9.

The final regression command passed **108 tests**, including real reader-role RLS in all modes, exact-symbol priority, keyword search with no model, evaluation/corpus-lock validation, publication lock ownership, report credential/source exclusion and strict-gate exit codes. The local Granite 8B worker drafted the scorer; independent review fixed invalid-latency handling and citation-path parsing before tests were accepted.

Evaluation caveats: fixed fragments receive true source-overlap credit and use exact in-memory cosine; AST variants query Postgres. AST vector/hybrid both retain M1 headers, so header ablation is not isolated. Model calls are included in per-question latency; corpus preparation is not. Bridge latency and a 30-question development set limit generalization.

Remaining implementation milestones after M3: M4 summaries/reranking/re-embedding, M5 additional chunkers/links, M6 MCP, M7 vendor/context-pack workflow. The M2 quality gate remains open as documented above.

## M3 implementation and validation

Added `kb sync`, `kb reconcile`, `kb watch`, and `kb worker`. Ingest and update commands use a Postgres queue and support `--enqueue`. NUL-delimited Git diff parsing preserves rename paths, Unicode and embedded newlines. Normal sync parses only changed files; force pushes fall back to blob reconciliation. Unchanged methods reuse cached or database vectors, while commit and line metadata advance. Changed/deleted methods retire old vectors and dependent summaries. Per-file edges, stale layer 4 citations, file manifests and the watermark publish together.

The queue commits its claim before model work and uses a session advisory lock for crash-recoverable repo ownership, in addition to the short publication transaction lock. This avoids holding a database write transaction during inference. Running jobs are reclaimable when the owning session disappears; retries are bounded to three. Concurrent enqueue deduplicates pending work while allowing a follow-up to an active job. Fetch failures do not block unrelated repos. Watch reconciles at startup and daily.

Final validation: **133 tests passed in 347 seconds** via `bash .build/test-m1.sh`; lint is clean. Cases cover one changed method producing exactly one embedding, whitespace-only changes producing none, insertion preserving old hashes, deletion/summary retirement, renames, force pushes, blob repair, interruption after vector caching, citation staleness, version bumps, concurrent ownership and recovery. Integration fixtures now prefer the configured Linux scanner to avoid repeated Windows-mount cold starts.

Live `kb sync --repo petclinic-rest --json` succeeded through job 1: unchanged pinned commit, **0 files parsed, 0 embeddings, 648 reused**. `kb reconcile` (job 2) and `kb watch --once` (job 3) also succeeded with zero embeddings; `kb worker --once` returned idle. The golden corpus lock remains unchanged. Incremental updates still scan the whole pinned snapshot before using changed files. No permanent watcher is started by the build. Wheel and source archive built successfully offline.

The local Granite CPU worker drafted the Git diff helper. Review corrected its record parsing before applying it; tests validate behavior independently. Local worker proposals remain under ignored `.build/agents/`.

## M4 implementation and measured acceptance

Implemented structured Ollama generation (JSON schema, bounded output, one validation retry), source/model/prompt-keyed summary caching, layer 2 provenance and summary-only enrichment without parsing. Normal updates can maintain summaries when enabled. Source and summary embedding counts are reported separately. Retrieval excludes layer 2 by default; optional summary evaluation credits the cited source natural key.

Added an optional sentence-transformers 5.1.2 CPU cross-encoder, pinned BAAI `bge-reranker-v2-m3` revision `953dc6f6f85a1b2dbfca4c34a2796e7dde08d41e`. Bootstrap downloads safetensors artifacts separately; runtime is offline and does not trust remote code. Added queued `kb reembed --model` using published chunks, the shared vector cache and an atomic target-model load/index, preserving active-model selection and source watermarks.

The first M4 regression passed **147 tests in 163 seconds**, with clean lint. A final run includes summary-hit resolution to source code with an inferred summary attached; reports omit both code and summary bodies. Integration cases prove enrichment without parsing, reuse across line shifts, only changed-source summaries regenerated, provenance round trips, group filtering with summaries, re-embedding without parsing, cache reuse and atomic failure.

Live Petclinic enrichment job 4 succeeded on retry: **111 summaries generated/embedded, 648 source vectors reused, zero files parsed**, 759 total current chunks, same pinned commit. Live re-embedding job 5 succeeded with **0 model calls, 648 reused vectors** before summary publication. The final regression suite passed **151 tests in 120 seconds**, and lint is clean. An independent cloud review identified and verified fixes for scan-policy invalidation, same-SHA ACL refresh, source deduplication before result limits, summary-cache budget checks and evaluation provenance/snapshot locking.

Current chunks are bound to scanner binary/config/code, parser code/version and source token budgets using a post-commit publication marker. A change forces full rescan/parse; enrich/reembed reject stale sources before model work. The old target-SHA marker is removed before publication, so a crash cannot validate rows against an older policy. Test coverage includes policy upgrade/redaction on an unchanged commit and a crash followed by policy reversion. Live job 6 established the marker with **109 files parsed, zero embeddings, all 759 vectors reused**.

| Run | Variant | Recall@10 | MRR@10 | p50 ms |
| --- | --- | ---: | ---: | ---: |
| 16 | baseline-fixed | 0.900 | 0.6212 | 57 |
| 17 | ast-vector | 1.000 | 0.8806 | 232 |
| 18 | ast-hybrid | 0.967 | 0.7540 | 248 |
| 19 | ast-hybrid-symbols | 1.000 | 0.9167 | 249 |
| 20 | ast-hybrid-summary | 1.000 | 0.9111 | 267 |
| 15 | ast-hybrid-rerank | 0.933 | 0.5532 | 23766 |

Runs 16-20 use the reviewed source resolution/deduplication and capture actual indexed summary provenance, effective query instructions and a hash of current indexed chunks. The CPU reranker run completed the same 30 questions before those review fixes; it excludes layer 2, so summary deduplication does not change its candidate algorithm. Its earlier implementation hash lacks the new results-module hash/provenance fields; keep that comparison caveat. The outcome is clear enough to reject enabling it: lower recall/MRR and roughly 24 seconds median latency. Summary retrieval also fails the retention criterion against the symbol-gated baseline, by 0.0056 MRR. Both features remain disabled by default and available for explicit reproducible experiments. No further model tuning is required for this milestone.

Reports: `.build/validation/eval-m4.json` (runs 10-15), `eval-m4-final.json` (16-20), per-run data-root artifacts, and `kb_eval_run`. Live summary/source resolution and unrelated-group denial passed in `.build/validation/live-m4-search.json`.

The initial full summary call timed out during model loading. A native Windows probe also timed out, ruling out the bridge as the sole cause. Investigation found an old M0 configuration worker stuck in an unattended argument prompt, consuming about 3 GB of RAM and substantial CPU. Its exact command line identified it as this project's stale worker; it was terminated and absence verified. The worker script now rejects missing arguments immediately, verified in under a second. Generation resumed after memory was freed. The generation client now uses a bounded ten-minute cold-load timeout and ignores proxy environment settings. No global model service or driver was restarted.

The project Python environment now lives under Linux `~/.local/share/kb-local/venv`, reducing mounted-drive installation/import overhead. The shared checkout is unchanged. The optional model and dependencies were explicitly bootstrapped; no runtime download path was added.

The local Granite worker drafted the generation adapter. Review corrected invalid imports, configuration access, payload options, validation retries and client ownership. Focused tests were written and observed failing before applying the corrected adapter.

## M5 implementation and acceptance (November 12, 2026)

**Acceptance met.** With default options, `kb impact 'table:PUBLIC.OWNERS'` on the live index returns the entity, repository, controller, API operation and Angular service that depend on the table. Each result carries a citation to its pinned commit.

### What was built

An earlier Codex session implemented most of M5 but did not record it here. It added these chunkers, each with fixtures and tests:

- TypeScript/Angular (tree-sitter)
- OpenAPI (resolved same-file and external `$ref`s, plus an overview per API)
- SQL DDL (sqlglot)
- PL/SQL (ANTLR 4.13.2 grammar generated once at bootstrap and vendored with its Apache-2.0/BSD notices; parsed in a bounded subprocess with bail-on-error)
- Terraform (tree-sitter HCL)
- YAML/properties configuration
- Markdown
- Avro/JSON Schema and topic maps

Codex also added Java links (`calls`, `uses_type`, `implements`, `exposes`, `reads`, Kafka and `configures`), a parser registry with cross-file dependency expansion, `kb_edge` publication, a bounded impact walk and `kb impact`. Its real-corpus parse of petclinic-rest covered 141 documents and produced 988 chunks with 0 failures. Codex left the generated-contract linker unwired, and the impact walk could not reach the Angular client.

This session completed it:

- **Generated-contract links.** `extract_api_links` is now wired into the registry graph stage. petclinic-rest controllers implement generated `OwnersApi`-style interfaces with `@Override` and carry no mapping annotations, so they bind to operations by `operationId`, with the tag giving the interface name. The contract's literal server URL adds a `route_alias` from `/petclinic/api/...` to the contract path. Contract files are recorded as dependencies of the controllers bound to them, so a contract edit re-derives an unchanged controller's `exposes` edge.
- **TypeScript chunker v2.** URL resolution now follows relative named imports to exported `const` strings and flat string-valued object literals, which covers the Angular `environment.REST_API_URL` pattern. It also resolves method-local `const` URLs and treats argument-derived locals (`const ownerId = pet.owner.id`) as path variables. Some cases are never resolved:
  - Shadowed names
  - Mutated bindings (in the importing file or the module)
  - `let` URLs
  - Spread or computed objects
  - Imports that escape the repository

  Consulted modules become dependencies even when missing. The scope analysis lives in the new `src/kb/parse/ts_scope.py`.
- **Impact semantics.**
  - **Dependents by default.** Each relationship is followed against its dependency arrow: `configures`, `exposes`, `produces` and `schema_of` flow forward; everything else, including child-to-parent `contains`, flows backward. `--direction both` keeps the spec's undirected walk.
  - **Route shapes.** API keys that differ only in template names (`{typeId}` versus `{petTypeId}`) are the same node, as OpenAPI defines.
  - **Results.** Hits are deduplicated by citation. The CLI gained `--limit` (default and maximum 500) and prints a stderr warning when the cap is reached, so truncation is never silent.
- **Goldens and versions.** Golden `chunks.jsonl`/`edges.jsonl` files now exist for TypeScript, DDL, Markdown and Avro, the chunkers that lacked them. Regenerate them deliberately with `python tests/unit/test_goldens.py --write`. The graph transformation version and the TypeScript chunker version are both now 2.

### Why the walk is directional

On the live index, the undirected walk from the owners table reached 279 new nodes at depth 4 alone and hit 500 results before depth 5. It spreads into everything `Owner` itself uses. The Angular client sits at depth 6, so it was silently cut by the old fixed cap of 200.

The dependents walk returns 393 deduplicated results, which is the complete set. It still includes about 145 test methods and the pet/visit APIs. Those are genuine transitive dependents, because `Pet` embeds `Owner`. `--rels` narrows the walk when needed.

### Local worker

The local `qwen2.5-coder:14b` worker drafted `ts_scope.py` in 149 s from a written contract and 21 contract tests. The run used the GPU (`-GpuLayers 99`) because it was idle at 1.2 of 16 GB; the README's documented default is CPU.

**The proposal was rejected.** Problems found in review:

- It did not compile (an unterminated `'\'` string).
- It treated the anonymous `const` token as a named identifier.
- It read the nonexistent fields `named_imports` and `type`.
- It referenced an undefined `data`, called `.count()` on a set, and ignored spread and shorthand rejection.

The orchestrator wrote the module after probing the actual grammar shapes, and all 21 contract tests pass. The registry, graph and CLI changes were orchestrator integration work. The proposal is under ignored `.build/agents/ts-scope-*`.

### Live evidence

| Step | Result |
| --- | --- |
| `kb ingest --repo petclinic-rest`, job 7, pinned `a4cb2c8` | 137 files, 1,099 chunks; **340 embedded** (exactly the new non-Java chunks), 759 reused, 0 retired |
| `kb repo add` + `kb ingest --repo petclinic-angular`, job 8, commit `306b4dff711a3633ea512eb6e02ad783059a2aeb` | 9 files, 47 chunks, 47 embedded, 6 s |
| Edge counts | rest: `uses_type` 648, `contains` 541, `calls` 453, `implements` 49, `route_alias` 37, `exposes` 36, `references` 18, `reads` 8; angular: `contains` 39, `calls_api` 30 |
| Link precision | **30/30** Angular `calls_api` targets resolve through `route_alias` and route shape to indexed OpenAPI operations; 0 unmatched |
| `kb impact 'table:PUBLIC.OWNERS'`, default options, 3.1 s | 393 results, no cap warning |
| `kb impact ... --as nobody` | 0 rows |

Required artifacts in that `kb impact` result:

| Required artifact | Depth | Reached via | Natural key |
| --- | ---: | --- | --- |
| Entity | 1 | `reads` | `java:org.springframework.samples.petclinic.model.Owner` |
| Repository | 3 | `contains` | `java:…petclinic.repository.OwnerRepository` |
| Controller | 3 | `calls` | `java:…rest.controller.v1.OwnerRestControllerV1#getOwner(Integer)` |
| API operation | 4 | `exposes` | `api:GET /owners/{ownerId}` |
| Angular service | 6 | `calls_api` | `ts:src/app/owners/owner.service.ts#OwnerService.getOwnerById` (cited at `petclinic-angular@306b4df…`) |

Evidence is in ignored `.build/validation/live-m5-*.json`, and the summary is in `live-m5-acceptance.json`.

### Tests

New tests cover:

- The scope helpers
- Import, alias, shadowing and mutation cases on a real-shaped Angular service
- Route-shape identity
- A cross-repository impact path with a generated controller, server alias and differently named parameters, including direction checks: `PETS` (foreign key) is a dependent; a helper the service calls is not; the client never reaches the table in dependents mode
- Incremental sync of an `environment.ts` edit, which re-parses only the environment and service files, with **0 embeddings** and the updated `calls_api` target
- Incremental sync of a contract `operationId` rename, which re-parses the unchanged controller and drops its stale `exposes` edge
- CLI option passing and sanitized errors
- Golden outputs
- Split-part collapsing in all three search modes

Final command: `bash .build/test-m1.sh` → **346 passed in 222 s**, up from 292 at the start of this session. `ruff check` and `ruff format --check` are clean. Applying the formatter reflowed Codex's unformatted M5 files; no behavior changed.

### Retrieval after the M5 index change: measured regression, decision needed

The same pinned commit now indexes 340 non-Java chunks beside the Java code. The 30-question golden set was labeled when only Java was indexed. Re-running it shows a regression:

| Variant | M4 run | Recall@10 | MRR@10 | Post-M5 run | Recall@10 | MRR@10 | After part collapse | Recall@10 | MRR@10 |
| --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| ast-vector | 17 | 1.000 | 0.8806 | 21 | 0.967 | 0.8056 | 23 | 0.967 | 0.8083 |
| ast-hybrid-symbols | 19 | 1.000 | 0.9167 | 22 | 0.967 | 0.8417 | 24 | 0.967 | 0.8444 |

All four changed questions are `find_code` questions. In each, newly indexed OpenAPI operations or message-bundle keys now outrank the Java answer:

| Question | Rank change | What now outranks the Java answer |
| --- | --- | --- |
| q001 | 6 → beyond 10 | `GET /owners/{ownerId}` |
| q006 | 1 → 3 | `GET/POST /specialties` |
| q009 | 1 → 3 | `notFound` in `messages.properties` and `messages_de.properties` |
| q011 | 1 → 3 | `GET /v2/owners`, `GET /owners` |

**Defect fixed:** split parts of one artifact counted as separate results. One operation was stored as 11 parts and occupied several top-10 slots. Vector, keyword and hybrid search now return one result per `(repo, path, nkey)`, keeping the best part. Vector search fetches four times `k` candidates so collapsing still fills `k`. A failing test was written first and now passes. This gave runs 23 and 24 in the table.

**Still open, and not tuned on the development set:** different source types compete for the same question. Some API hits are arguably correct answers (q006, q011). The options are:

- Intent and source-type routing ("choosing relationships by intent" in the spec), or `search_code(source_types=...)` for code questions.
- Relabeling golden answers that are now legitimately correct, then validating on held-out questions.
- Message bundles could also get locale-qualified keys instead of sharing `default`.

This needs a decision before M6 exposes `search_code` to agents. Evidence is in `.build/validation/eval-m5-*.json`, and the per-question reports are in data-root `eval/21` through `eval/24`.

### Limitations

- The Angular corpus is limited to services and environment files, a Codex scoping decision; components and templates are covered by fixtures. The Angular commit is pinned at its first fetch. The repository has no root LICENSE file; its source headers are Apache-2.0.
- OpenAPI operation citations span the same-file component schemas resolved into the chunk (for example `L207-L2340`). A single `#Lstart-Lend` range cannot express disjoint regions.
- Route-shape identity covers method plus segment structure. Two services exposing the same shape under the same client prefix would be conflated; this corpus has none.
- Mutation of an imported environment object from a third file is not detected.
- A controller records its contract dependency only when its interface currently matches an operation tag. A first operation added later for that interface is picked up by `kb reconcile` or full ingest, not by incremental sync.
- The spec's open question on the utPLSQL parse-error rate is not yet measured. The Terraform, Oracle-DDL and utPLSQL public corpora are not yet ingested; those chunkers are validated on fixtures only.

## Docker Desktop deployment (November 12, 2026)

The app now also runs as containers beside Postgres. `Dockerfile` builds `kb-local-app:0.1.0`, a 510 MB image:

- Python 3.12.16 and uv 0.13.7, both pinned by image digest.
- Dependencies from `uv.lock`, installed without dev dependencies.
- gitleaks 8.30.1 and the `cl100k_base` token encoding, both added with checksum verification.
- A non-root `kb` user (uid 1000).
- A build-time self-check that the token cache works. It caught a root-only file mode on its first build.

Bootstrap downloads happen only during `docker build`.

`docker compose --profile app up -d` adds four services:

- `kb-app-db` creates the `kb_app` database once.
- `kb-migrate` runs `kb init`.
- `kb-watch` is the long-running poller and job runner.
- `kb` runs one-off CLI commands.

The `app` profile leaves the Postgres-only workflow unchanged. The existing Postgres container was not recreated: it showed 38 hours of uptime afterwards. The app uses its own database and `kb-data` volume, so it never shares clones or index rows with the WSL setup. Ollama is reached at `host.docker.internal:11434`, so no bridge is needed.

Evidence, all from inside containers:

| Check | Result |
| --- | --- |
| `kb doctor --json` | 10/10, including a real 1024-dimension Qwen embedding and a generator response |
| Repository registration through the container CLI | Both repos registered; `kb-watch` then ingested them itself |
| Watcher job 1: petclinic-angular, commit `306b4df` | 47 chunks |
| Watcher job 2: petclinic-rest, pinned `a4cb2c8` (the branch head has not moved) | 988 chunks, all embedded fresh |
| `kb search` | Returns cited results |
| `kb impact 'table:PUBLIC.OWNERS'` | 387 results containing all five required artifacts at the same depths as in WSL |
| `--as nobody` | 0 search results and 0 impact results |
| `kb eval --variant ast-hybrid-symbols` | Recall@10 0.967, MRR@10 0.8444 (identical to WSL run 24), **p50 62 ms versus 274 ms in WSL** |

The latency gap is the WSL loopback bridge, since containers reach Postgres directly. Evidence is in ignored `.build/validation/docker-*.json`.

## M6 MCP server and acceptance (November 12, 2026)

**Acceptance met by two agents, one fully local.** Each answered three golden questions through the MCP server alone, with the exact expected citations:

- **Local (primary).** `scripts/local-mcp-agent.py` drives local Ollama `gpt-oss:20b`, on the GPU at 11.9 GB, through tool calling. It launches the server the same way `.mcp.json` does. Its system prompt is the server's own instructions. The script checks that each cited string was actually returned by a tool, which catches fabricated citations.
- **Cloud (cross-check).** The Claude Code CLI, the agent that also runs in the VS Code extension, ran headless against `.mcp.json`. Every tool except the six kb tools was disallowed, and it ran from a directory with no source code.

| Question | Expected natural key | Citation (both agents) | Local `gpt-oss:20b` | Cloud Claude Code |
| --- | --- | --- | --- | --- |
| q001 telephone format (missed the top 10 in the post-M5 search eval) | `…model.Owner` | `Owner.java#L34-L150`, exact | 287 s, 2 tool calls, $0 | 5 turns, $0.50 |
| q011 v2 paginated owners | `…OwnerRestControllerV2#listOwnersPage(String,Integer,Integer)` | `OwnerRestControllerV2.java#L31-L40`, exact | 205 s, 3 tool calls, $0 | 4 turns, $0.50 |
| q020 JDBC findByLastName | `…JdbcOwnerRepositoryImpl#findByLastName(String,Pageable)` | `JdbcOwnerRepositoryImpl.java#L94-L112`, exact | 105 s, 1 tool call, $0 | 4 turns, $0.21 |

The local agent is about 10 times slower but costs nothing, and no data leaves the machine.

Evidence:

- `.build/validation/m6-local-agent-gpt-oss.jsonl` (local)
- `m6-agent-q*.json` and `m6-acceptance.json` (cloud)

An interactive run in the VS Code UI or in Claude Desktop is still worth doing by hand; the configurations are checked in.

### SDK version

**The pin differs from the earlier research.** Codex's notes targeted `mcp==1.20.0` with `from mcp.server.fastmcp import FastMCP`. Checking PyPI showed the stable line is now 2.x. The project pins `mcp==2.3.0`, released October 2, 2026; adding it changed no existing locked version.

Changes in 2.x, verified against the downloaded wheel:

- The renamed server API is `mcp.server.mcpserver.MCPServer`; `mcp.server.fastmcp` now raises `ModuleNotFoundError`.
- Types live in `mcp_types`, with snake_case fields (`structured_content`, `is_error`, `read_only_hint`).
- `Client(server)` connects in process for tests.
- Unexpected tool exceptions reach the client only as "Error executing tool X", but the SDK still logs a rich traceback, including the exception message, to stderr.

### Built

- **`kb serve-mcp`.** `src/kb/mcp_server.py` builds a server for fixed caller groups taken from `KB_GROUPS`. It has six tools, all annotated read-only, non-destructive, idempotent and closed-world. They return typed structured output with bounded inputs; for example, `source_types` is an enum of the spec's eleven types. A guard turns kb validation errors into their fixed messages and every other failure into a sanitized "lookup failed" message, and it logs only the exception type.
- **Read services.** `src/kb/retrieve/symbols.py` implements symbol parts, parent and summary; API contracts, which resolve client-visible aliases and differently named parameters to the operation, its exposing controller and its calling clients; business context, with verified items first and drafts and stale items labelled, plus citations; and vendor integration.
- **Search filter.** Search gained a `source_types` filter in all three modes.
- **Migration `003_citation_read.sql`.** The reader role can now read `kb_citation`, under a row policy: a citation is visible only when its item is visible.
- **Client configuration.** `.mcp.json` (Claude Code) and `.vscode/mcp.json` (VS Code) launch `docker exec -i -e KB_GROUPS=public kb-local-kb-watch-1 kb serve-mcp`. The README shows the Claude Desktop entry.

### Validation

**Tests.** `tests/integration/test_mcp.py` (10 tests) checks:

- The six tool names and their annotations, with no group-like arguments
- Search citations, labels, the type filter, denial for an unauthorized group, and rejection of bad `k`, types and blank queries
- `get_symbol` parts and parent, and its empty result when the caller is unauthorized
- Dependents grouped by relationship, a narrowed relationship filter, and the hop bound
- API contract resolution through alias and parameter shape, with callers
- Business context ordering, query filtering, citations and denial
- Citation row-level security for a real reader
- The empty vendor result
- A wrong reader password, which must not reach the client response or the logs
- A real stdio subprocess that speaks protocol only and keeps source text out of stderr

A further `source_types` test covers all three search modes.

**Docker protocol check.** The official client drove `docker exec … kb serve-mcp` against the real index:

- All six tools responded, and the server wrote 0 bytes to stderr.
- `get_api_contract GET /petclinic/api/pettypes/{typeId}` resolved to `api:GET /pettypes/{petTypeId}`, with its controller `PetTypeRestControllerV1#getPetType(Integer)` and its Angular caller `PetTypeService.getPetTypeById`.
- `find_dependents` reached the Angular `getOwnerById`.

**Local worker.** `qwen2.5-coder:14b` on the GPU drafted `symbols.py` in 98 s from a written contract plus the tests. **The proposal was rejected.** It did not compile because of unterminated SQL strings, and it read row indices that would produce wrong citations. It also used model fields that do not exist and set attributes on the wrong models. Its contract-key query had no parameters, and it applied no route-shape matching. The orchestrator wrote the module. The proposal is under ignored `.build/agents/symbols-*`.

Final command: `bash .build/test-m1.sh` → **359 passed in 286 s**. Lint and format are clean. Two database tests had hard-coded the migration count of 2; they now derive it from `sql/`.

### Limitations

- The search source-type competition recorded under M5 is still open. Agents can mitigate it with `source_types: ["code"]`, and q001 shows a tool-using agent can recover the answer anyway.
- The vendor and business-context tools are implemented and tested, but there is no real data until M7.
- The configurations assume the default compose container name `kb-local-kb-watch-1`.

## M7 vendor corpus, verified context and staleness (November 12, 2026)

**Acceptance met.** All three spec criteria pass in automated tests. The vendor criterion also passed live:

1. **The acme-pay question returns v2 docs, not v3.**
   - Live, on the WSL index with real Qwen embeddings, after `kb repo add --local` registered this project's `corpus/` as `kb-corpus` (job 9: 5 files, 11 chunks). Hybrid search for "How do we charge a card with acme-pay and which error codes can it return?" returned only v2 units: the error-code intro, `POST /v2/charges`, `integration:acme-pay`, the v2 error table, the API overview and refunds.
   - `get_vendor_integration` returned pinned version `v2`, five v2 docs and no v3. It also returned the adapter `java:com.example.payments.AcmePayAdapter` and the network path.
   - v3 is still indexed and reachable by key; it is only excluded from ranked answers. Evidence: `.build/validation/live-m7-vendor.json`.
2. **A merged rule loads as layer 4.** In `tests/integration/test_context.py`, a rule merged with `--no-ff` loads with status `verified`. Its reviewer comes from the merge commit, and each citation is hashed at the cited commit. A branch that was never merged is not ingested.
3. **Changing the cited method marks the rule `stale`.** An unrelated change keeps it verified. `kb context-pack --restale` then lists the stale item with the cited code's diff, and does not report citations whose content is unchanged.

### Built

- **Vendor documents.** Files under `vendor/<vendor>/<version>/<doc>` are chunked as `vendor:<vendor>:<version>:<doc>#<unit>`:
  - OpenAPI operations reuse the OpenAPI chunker and are re-keyed.
  - PDF and Markdown files are split into heading sections, and every table becomes its own chunk.
  - PDF citations use page numbers.
  - Only vendor PDFs are read. Other PDFs are ignored.
- **PDF conversion.** PyMuPDF 1.28.2 is used directly (`find_tables().to_markdown()` plus font-size headings), with no dependencies of its own. This deviates from the spec's pymupdf4llm: both its 1.28 and 2.x lines require `pymupdf_layout`, and current PyMuPDF requires `onnxruntime`, an ML layout model, which is too much for one fixture PDF. PyMuPDF is AGPL-3.0, which is acceptable for this local build. Its `find_tables` advisory `print()` is captured so stdout stays clean for `--json` and MCP output; a test asserts this.
- **Integration registry.** `registry/<vendor>.yaml` becomes `integration:<vendor>`, with these links:
  - `uses_version` → `vendor:<vendor>:<version>`
  - `integrates_with` → adapter code
  - `network_path` → `net:…`

  Search, in all three modes, excludes vendor documents of versions the registry does not pin.
- **Fixtures.** `corpus/` holds the fictional acme-pay v2 and v3 specs, a generated v2 error-code PDF (`scripts/make-vendor-pdf.py`, deterministic) and the registry entry pinning v2 with its adapter.
- **Context items.** `domains/<D>/business-rules/*.md` in the context repo become `context:<D>:<ID>` layer 4 items with `cites` edges, so `find_dependents` on cited code also shows the rules that rest on it.
  - Status is never taken from the file. Every publish derives it from citation hashes, so staleness survives re-parses and clears only when a reviewer re-cites. When a cited commit is no longer current, its hash is read from that commit's stored `chunks.jsonl`. If the commit was never indexed, the cite counts as unknown, and therefore stale.
  - New columns `status`, `domain`, `vendor_id`, `reviewed_by` and `reviewed_at` flow through the model and loader. Regenerating the goldens added only these null keys, which was verified for every file.
- **Local repositories.** `kb repo add --local /abs/path` accepts an existing Git repository.
- **`kb context-pack --domain D`** follows the spec procedure:
  - Inventory and grouping use no model; they are connected components over behavioral links. When a group is split, each operation stays next to its controller class.
  - The local generator drafts one capability with its rules per group, using the spec's `rules-v1` prompt. Output is constrained by a JSON schema and validated by pydantic, with one retry.
  - A self-check moves any rule whose cites do not resolve to current visible keys into `open-questions.md`.
  - It writes a glossary, rule files with capability and provenance, and the branch `pack/<D>/<date>`, then returns the checkout to its original branch. It refuses to run if the context repo has uncommitted changes.
  - **Access guard (beyond the spec):** evidence is read as `kb_reader` with the context repo's own groups. A pack therefore cannot copy restricted code into rules readable by a wider audience; a test plants a hidden class and checks that it never reaches the prompt.
  - `domain.yaml` accepts optional `entry_points` glob patterns to narrow a domain. Unscoped, petclinic's `owners` domain had 82 entry points; with the patterns it has 15, in 4 groups.
- **Fix to an M6 tool.** The M6 vendor tool returned edge-derived data, the pinned version and network paths, even when the caller could not see the registry entry, because `kb_edge` carries no ACL. It now returns them only alongside a visible entry, and a test covers this.

### Local workers

`RegistryChunker` is the **first local implementation contribution to land**:

- `gpt-oss:20b` did not return the harness's structured proposal; its JSON-schema output mode does not work with the harness, although its tool calling works well.
- `qwen2.5-coder:14b` produced a compiling, contract-shaped draft. Review fixed a regex whose `]` closed its character class early and rejected valid adapters, and a loop variable that shadowed the file path in network-path edges. That draft was accepted.
- The proposal and its provenance are recorded in the module docstring and under `.build/agents/registry-*`.

### Live context pack

`kb context-pack --domain owners` ran with the local `qwen2.5-coder:14b` against the WSL index. The context repo is `~/kb-context`, registered with `--local`.

- **Run.** It took 69 s for 4 groups and produced 18 draft rules, 0 open questions, a glossary and the branch `pack/owners/2026-11-12`. The checkout returned to `main`.
- **Citations.** Every cite resolves to a current key at `petclinic-rest@a4cb2c862722`.
- **Quality.** The drafts are plausible but need review. For example, BR-OWNERS-001 claims, with `confidence: high`, that deleting an owner also deletes their pets. Its only cite, the DELETE operation, does not establish that.
- **The branch is intentionally not merged.** Merging is the human review step, and merging unreviewed model output would mark it `verified` in the knowledge base. Criterion 2 is covered by the tests.

Evidence is in `.build/validation/live-m7-pack.json`.

### Tests

The final command was `bash .build/test-m1.sh` → **380 passed in 304 s**. Lint and format are clean.

### Limitations

- The Docker deployment cannot see local repositories such as `kb-corpus` and `kb-context` unless they are mounted into the containers. The image is rebuilt with M7 code, but the M7 data was validated on the WSL index.
- Drafting with `qwen2.5-coder:14b` costs about a minute or more per group on this GPU. Broad domains need `entry_points`.
- The M5 decision on routing search by source type remains open.

## Continuation after Claude Code (November 12, 2026)

Resumed from `d7a4f07`, rather than the older unfinished M5 work. The initial independent baseline was **381 passed in 312 s**. This continuation closes the missing Docker vendor data, bounded public-corpus ingestion and release-archive checks; it also fixes real Oracle data loss discovered during validation.

### Oracle correctness

- An authored regression first failed because SQLPlus `REM`, `PROMPT` and `SET` lines caused table declarations to disappear. `mask_sqlplus` now blanks boundary commands without changing offsets, quoted identifiers, multiline strings, Oracle alternative literals, PostgreSQL dollar literals, or CRLF positions. SQLGlot's pinned Oracle dialect handles Oracle constraints; citations still refer to original source.
- `GENERATED BY DEFAULT ... AS IDENTITY` was incorrectly treated as a generated-file banner. That is corrected for SQL, including an observed regression. Republishing Petclinic recovered **9 source chunks** from one previously excluded SQL file: **1,108 chunks**, 1,099 reused vectors, 9 new vectors.
- A second observed regression showed unsupported SQLGlot DDL falling back to a generic command, silently dropping a table and logging source. Unsupported DDL now raises a fixed error; SQLGlot's diagnostic excerpt is disabled. A test verifies that the source identifier does not reach logs.
- DDL chunker version is 2. The existing SQL goldens changed only their version marker; identities, content, citations and hashes remained unchanged.

### Public corpus measurements and ingestion

These are file-level exception rates, **not semantic coverage scores**. Successful attempts can emit no supported units. The reports under ignored `.build/validation/` retain file names and exception types.

| Corpus and pinned SHA | Attempts | Failures | Result |
| --- | ---: | ---: | --- |
| utPLSQL `880b692838890e947ae2cf16ca23057da8d3b867` | 259 | 23 (8.88%) | 12 generic parser/resource failures, 11 indivisible oversized units; 1,712 chunks from successful files. Existing measurement took 1,204.6 s; it was not needlessly rerun. |
| Terraform AWS VPC `b3abd6df2ecf052451a361ed55b8f06f8742a795` | 77 | 2 (2.60%) | `examples/complete/main.tf` and `wrappers/main.tf` contain indivisible module calls above 1,500 tokens. |
| Oracle sample schemas `6660bad68c07bd143430ace58565b3f727e17263` | 88 decoded SQL files | 16 (18.18%) | Unsupported syntax now fails explicitly. One additional file, `order_entry/oe_p_cus.sql`, is skipped and reported as non-UTF-8. Final runtime 34.3 s. |

The earlier Oracle report had 15 exceptions, but its apparently successful files could contain comment-only table chunks. It is saved as `parse-oracle-ddl-before-sqlplus.json` and is not accepted as proof of complete parsing. The new report makes the limitation explicit rather than lowering the error count by dropping DDL.

License evidence is recorded in `corpus/repos.yaml` from the actual pinned checkouts (Terraform Apache-2.0, Oracle MIT). Both are registered from existing public clones under `~/kb-measure`; their SQL/Terraform is never executed.

- **Terraform root module:** five explicitly listed files, **97 chunks**, job 10. Full-example coverage is not claimed.
- **Oracle Customer Orders:** one explicitly listed file, **11 chunks**, including all **seven whole CREATE TABLE definitions** and associated metadata. The final republish (job 21) embedded seven corrected table bodies, reused four metadata vectors and retired seven chunks from the removed Sales History scope. Unsupported HR index-organized tables and Sales History syntax remain outside this ingestion.
- Real hybrid searches return `tf:.:aws_vpc.this` and `table:PUBLIC.ORDER_ITEMS` first, with the pinned source citations. Evidence: `resume-corpus-search.json`.
- `measure-parse.py` now distinguishes `attempted`, `succeeded` and `unmatched`; its older `parsed` field is retained as an alias for attempts for compatibility.

### Docker and MCP

- The prior Docker vendor report was empty: only the two Petclinic repos were registered. The new image trusts the two explicitly mounted worktrees **and their `.git` paths**, fixing an observed Git ownership rejection. It does not use wildcard trust.
- Docker `kb-corpus` ingestion loaded **5 files / 11 chunks** at `d7a4f07`. Official MCP client assertions verified all six tools, pinned `v2`, five vendor docs, a visible adapter, citation-bearing search hits and no `v3` ranked result. Evidence: `resume-mcp.json` and its stderr capture.
- Automatic approval initially rejected copying the context repository because it could expose unreviewed or sensitive content. A read-only audit found only `README.md` and public Petclinic domain selectors on committed main. The accepted safer operation seeded a fresh Docker Git repo with exactly those two audited files, without copying Git history, rule files or draft objects. Job 16 loaded **2 files / 5 setup chunks**. Claude's `~/kb-context` draft branch remains unmerged and untouched.
- The first local `gpt-oss:20b` vendor answer used a genuine tool citation, but answered only local adapter validation and omitted remote error codes. **It did not pass semantic acceptance.** MCP instructions and the vendor tool description now direct vendor questions to the pinned request/error-code documents first. The rerun **passed**: three turns, 214 s, `get_vendor_integration` then search, the correct `/v2/charges` endpoint, all four documented errors (AP-402, AP-409, AP-429, AP-500), and the exact PDF citation returned by a tool. Evidence: `resume-local-agent-guided.jsonl` and independent checks in `resume-agent-acceptance.json`. Citation provenance alone is not treated as answer correctness.

### Local workers and release checks

Two bounded `qwen2.5-coder:14b` drafts were requested locally. Both were rejected on independent checks: the archive checker raised `NameError` at import and used incorrect archive prefixes; the SQLPlus helper failed compilation and would have removed literals and line endings. The cloud orchestrator wrote the replacements. Proposals and response envelopes remain under ignored `.build/agents/release-check-*` and `sqlplus-*`.

The worker harness itself initially stalled before sending its request: PowerShell's `Get-Content -Raw` attaches provider metadata that `ConvertTo-Json` can recursively serialize. It now uses `File.ReadAllText` for a plain string. The corrected local archive draft completed in about 27 s. Only the verified worker process created by this continuation was stopped.

A separate cloud reviewer inspected the correction and identified two more literal-state bugs: an Oracle string ending in a backslash could hide the following table, and national `nq'[...]'` literals could lose a line that resembled a directive. Both were independently reproduced as failing regressions, then corrected. SQL standard/Oracle doubled-quote semantics and explicit PostgreSQL `E` escape strings are distinguished. The focused parser/golden command passed **17 tests** after the corrections; a preceding full regression run passed **389 in 350.87 s**. Final full-suite evidence follows below.

The source archive now includes Docker/MCP launch files and all public vendor fixtures. `check-artifacts.py` derives required modules and migrations from the current source tree, checks vendored parser notices in both archives, and checks all fixtures and launch inputs in the source archive. It rejects private environment files, caches and runtime data. Independent negative checks confirmed rejection of a missing MCP implementation, missing MCP launch config, `.env.production` and `.build` contents. The final artifacts are rebuilt after the validation record is finished.

`scripts/test-wsl.sh` is now a checked-in way to run the full suite with an explicitly supplied disposable test database URL; the older ignored `.build/test-m1.sh` is no longer needed for a fresh clone.

### Retrieval gate

The unchanged 30-question golden set and corpus lock were rerun after republishing under the new parser/manifest policy:

| Variant | Recall@10 | MRR@10 |
| --- | ---: | ---: |
| AST vector | 0.9667 | 0.8083 |
| AST hybrid (unconditional RRF) | 0.9000 | 0.7097 |

These results **do not meet the strict improvement gate**. No question labels or retrieval defaults were changed. Vector remains the default, and summaries and reranking remain disabled. Evidence: `resume-eval-ast-vector.json` and `resume-eval-ast-hybrid.json`. Broader parser support, held-out retrieval work and human context-pack review remain limitations.

### Final continuation validation

- `KB_TEST_DB_URL=postgresql://kb:kb@127.0.0.1:15432/kb_test bash scripts/test-wsl.sh` → **392 passed in 314.92 s**. The new checked-in command also correctly refuses to start without an explicit disposable test URL.
- `ruff check src tests scripts` and `ruff format --check src tests scripts` passed; `git diff --check` passed.
- Both runtime indexes were republished with the final literal fixes. All six WSL repos reused every vector on that final policy refresh (including 1,108 Petclinic, 97 Terraform and 11 Oracle chunks). Docker's four registered repos also reused every vector. The separate historical summary data in WSL accounts for its larger Petclinic count than Docker's 997.
- The final Docker image was rebuilt and its official MCP client check passed with empty protocol stderr. A live depth-6 impact walk returned 388 citation-bearing results and included the owner table, controller, API operation and Angular `getOwnerById`; it stayed below the 500-result bound. Evidence: `resume-impact.json`.
- The wheel/source release verifier passed for **71 Python modules**, **3 migrations**, generated-parser license notices, all public fixtures and launch inputs. The code wheel is 1,281,066 bytes. The final source archive includes this validation record; byte comparisons and archive hashes are stored in ignored `resume-artifacts.json` after building. Worker transcripts, credentials and runtime data remain excluded.
- Local changes are uncommitted; the remote Git repository was not changed by this continuation. The context-pack review branch remains unmerged. Runtime watcher and Postgres services remain running.

## Reconstruction handoff and fresh validation (November 13, 2026)

The user requested completion and an email-ready document for recreating the system at work without importing the personal code. Added `docs/workplace-rebuild-guide.md` and generated `docs/Workplace Code Knowledge Base Rebuild Guide.docx`. The guide records the architecture, environment and dependency inputs, all M0-M7 steps, relational and provider contracts, chunker rules, failure cases, commands, acceptance checks, local worker process, operating procedures, release checks, and prompts for independently implementing the system in a new workplace repository. It contains no pipeline implementation source or personal credentials. The Markdown source is tracked; the generated Word file, QA files and worker output are ignored. The original specification is unchanged.

Updated the learnings through M7 and the latest continuation, linked the independent reconstruction guide from the README and runbook, and retained the distinction between historical measurements and current evidence. No pipeline behavior, defaults, labels, corpus scope, or quality threshold changed during this handoff.

### Fresh environment and tests

- Docker Desktop was initially stopped. After starting it, Postgres recovered from an unclean shutdown and became healthy without deleting data. The watcher resumed normally.
- The first full-suite attempt before the WSL bridge was present returned **317 passed, 75 setup errors** from database connection failures. It is retained in `.build/validation/handoff-tests.log`, not counted as acceptance. A background bridge launch did not persist; a foreground bridge session then confirmed both listeners.
- `bash scripts/kb-wsl.sh pytest tests/unit -q`: **317 passed in 104.45 s**.
- `KB_TEST_DB_URL=postgresql://kb:kb@127.0.0.1:15432/kb_test bash scripts/test-wsl.sh`: **392 passed in 308.61 s**, including all 75 integration cases. Evidence: `.build/validation/handoff-tests-final.log`.
- `ruff check src tests scripts`: passed. `ruff format --check src tests scripts`: **126 files already formatted**. `git diff --check`: passed.
- WSL `kb doctor --json` and Docker watcher `kb doctor --json`: **10/10 checks passed** with the configured real Qwen models. Evidence: `handoff-doctor.json` and `handoff-docker-doctor.json`.
- Official MCP client check (`python .build/resume-mcp-check.py`): passed; six tools, pinned v2 vendor registry and documents, visible adapter, all search citations present, no v3 ranked result, empty protocol stderr. Evidence: `handoff-mcp.json` and `handoff-mcp.stderr`.
- Docker `kb impact table:PUBLIC.OWNERS --hops 6 --json`: **388 cited results**, maximum depth 6, below 500. Independently asserted the entity, repository, controller, operation and Angular service. Evidence: `handoff-impact.json`.

### Frozen retrieval gate remains open

`kb eval --check --json` ran all four variants with the unchanged question/corpus hash `75c12d982bbe117556c148708162612cdaff99b3910b80e170a0b5b94b56fee3`, locked publication, implementation hash `0bbb431f537973809770370e3a59d4b606146578485fd17f8430f78f7f035e4d`, and index hash `8956340419688c68589fb040e5db89891a25dd116dc121f3e951e47fbdc6105c`. It intentionally exited **1** because the strict recall criterion fails.

| Run | Variant | Recall@10 | MRR@10 |
| --- | --- | ---: | ---: |
| 61 | baseline-fixed | 0.9000 | 0.6212 |
| 62 | ast-vector | 0.9667 | 0.8083 |
| 63 | ast-hybrid | 0.9000 | 0.7097 |
| 64 | ast-hybrid-symbols | 0.9667 | 0.8444 |

Evidence: `.build/validation/handoff-eval.json` and data-root `eval/61` through `eval/64`. A read-only per-question diagnosis found vector and gated hybrid miss q001; unconditional hybrid additionally misses q006 and q007. The top candidates include accessors, API operations and table metadata competing with the Java targets. Evidence: `handoff-retrieval-misses.json`. No held-out set or improvement is claimed, and no code change is justified merely by fitting these known questions. The next product milestone is M2 quality closure with independently labeled held-out questions before selecting new retrieval settings.

### Local review and document checks

The local `qwen2.5-coder:14b` worker reviewed a bounded reconstruction checklist through `scripts/local-worker.ps1` with GPU layers 99 and output budget 1800. It completed in about **173 seconds**. Its proposal was generic and incorrectly suggested treating disabled summaries/reranking as incomplete processing; it was not applied. The orchestrator wrote the guide against the actual repository evidence. This was local document review, not a claim of delegated implementation or independent acceptance tests. Proposal and envelope: ignored `.build/agents/handoff-review*`.

The bundled Windows document runtime supplies Python 3.12.14, python-docx and Poppler but no LibreOffice. The first packaged render attempt failed explicitly with `soffice.exe was not found on PATH`. Microsoft Word's `ExportAsFixedFormat` produced the QA PDF; a workspace wrapper reused the packaged `render_docx.py` rasterizer against that PDF. Every page is inspected before delivery. Initial visual inspection caught the default title border and list numbering continuing across unrelated lists; the builder removes paragraph borders and preserves explicit numbering. Personal author metadata is empty. QA artifacts and builder remain under ignored `.build/`.

The handoff document can be emailed manually; no message was sent. The context-pack branch remains unmerged pending human review. Existing code changes and documentation remain uncommitted, and the remote repository is unchanged. Broad parser limits and the failed M2 gate remain explicit; the handoff is not a declaration of full product acceptance.

Final document QA passed on **all 17 rendered pages** after correcting title borders, continued numbering and orphaned table headers. Structural checks confirm blank personal author metadata, no paragraph borders, no embedded code objects, no personal filesystem paths or database connection strings, and the fresh test results in the document. Evidence: `.build/validation/handoff-document-checks.json`; final Word deliverable is 64,860 bytes. The Markdown guide exactly matches its source-archive member; the generated Word file is excluded from the release archive as intended.

Offline wheel and source builds and `scripts/check-artifacts.py` passed for **71 modules and 3 migrations**, with all public fixtures, parser notices and launch inputs and no private runtime directories. The initial rebuilt wheel is 1,281,216 bytes. The final archive rebuild after this evidence update uses `.build/handoff-package.sh`; logs and final artifact hashes are retained in `.build/validation/handoff-package-final.log` and `handoff-artifacts.json`. No new implementation changes were made after the passing full suite.

## Milestone sequence

- M0: complete; package, configuration, migrations, Postgres, doctor, bootstrap and tests.
- M1: implemented and live-validated; Java snapshot-to-vector-search pipeline and scan gate.
- M2: implemented and tested; strict recall-improvement acceptance remains unmet.
- M3: complete; 133 regression tests and live sync/reconcile/watch/worker checks passed.
- M4: implemented and validated; summary/reranker retention gates reject enabling them on this corpus.
- M5: complete; all chunkers, links graph and `kb impact` cross-language acceptance passed live.
- M6: complete; six-tool MCP server (mcp 2.3.0), Docker-hosted stdio, agent acceptance with exact citations.
- M7: complete; vendor pinning live, layer 4 verification and staleness by test, local-model context pack drafted live.

## Decisions to preserve

- Distinguish changed source embeddings from changed summary embeddings.
- Do not include commit IDs or line numbers in embedding hashes.
- Preserve literal values when normalizing whitespace for change detection.
- Use sufficient graph depth for the complete cross-language acceptance path (table to Angular client is 6 hops).
- Impact returns dependents by default; only `configures`, `exposes`, `produces` and `schema_of` flow forward. Never truncate silently.
- API route identity ignores template parameter names (OpenAPI path equivalence); never guess mutated or computed client URLs.
- Keep the optional 512-dimensional experiment separate from the 1024-dimensional production table.
- Pin the MCP SDK and use that version's supported server API when M6 starts.

## GitHub README and context visuals (November 21, 2026)

Completed a documentation presentation milestone at the user's request. The repository overview now has a self-contained SVG banner, concise capabilities, Docker quick start, MCP tool guide, dated retrieval measurements, and explicit acceptance limits. The previous detailed README is preserved as `docs/usage.md`. Two accessible SVG diagrams explain the indexing/retrieval pipeline and code-chunk anatomy. `docs/visual-guide.md` adds Mermaid diagrams for MCP retrieval, cross-language dependencies, business-rule review/staleness, and incremental sync.

Work was prepared in an isolated clone under ignored `.build/github-readme-refresh`, based on published `main` at `ae95bf0`. Existing uncommitted implementation work in the primary checkout was preserved. The published overview describes only parsers available in that base commit. No pipeline behavior, model defaults, corpus labels, quality gates, original specification, repository visibility, or credentials changed.

Local Ollama participation: `scripts/local-worker.ps1` ran bounded context-prose and lifecycle-diagram tasks using `qwen2.5-coder:14b`, `-GpuLayers 99`, and `-ContextTokens 8192`. Task/proposal/envelope files are ignored `.build/readme-context-*` and `.build/readme-diagrams-*`. The orchestrator reviewed and adapted the evidence-layer and lifecycle ideas against the published source. The first proposal exceeded its requested length and overclaimed retrieval accuracy; those claims were rejected. The second needed simplification and correction of review semantics. No proposal was applied automatically, and no cloud worker substituted for the local worker.

Validation and evidence:

- `node .build/check-readme.cjs`: **43** relative file/heading links pass; Markdown fences and UTF-8 checks pass; measured values match recorded runs 61-64; SVGs contain accessibility text and no external assets or scripts. Evidence: ignored `.build/readme-checks.json`.
- PowerShell XML parsing passes for all three SVG assets. All three were rasterized with the existing local Sharp package and visually inspected; no clipped text or overlapping labels was observed.
- `gh api markdown --input .build/readme-render-request.json` and the corresponding visual-guide request successfully render through GitHub. The visual-guide response recognizes all four Mermaid blocks. Render outputs stay under ignored `.build/`.
- `git diff --check` passes in the isolated clone. `git fetch origin main` followed by `git rev-list --left-right --count HEAD...origin/main` returned `0 0` before the documentation commit.
- Native browser preview was unavailable: browser access host was unavailable and the native Chrome access request timed out. Full interactive GitHub layout and Mermaid layout were not visually verified; the static SVGs were independently rendered and inspected. No additional UI access was requested.
- Pipeline tests were not rerun for documentation-only changes. The overview labels the November 13 **392-test** run and retrieval results as historical. It preserves the open strict M2 recall gate, disabled summaries/reranking, and human review requirement.

Next implementation milestone: enforce explicit evaluation commit pins and restore a reproducible frozen evaluation run, then pursue held-out retrieval-quality work without weakening the strict M2 gate. This presentation update does not close that gate or verify context-pack drafts.
