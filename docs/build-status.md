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

## Public codebase Docker demonstration (November 13, 2026)

Ran the existing installed pipeline against a newly registered public codebase: `https://github.com/spring-projects/spring-petclinic.git`, repo name `spring-petclinic-demo`, branch `main`, pinned source `500158f732419217507c7656904b8e6aa1bcc0d6`. Inspected `LICENSE.txt` (Apache-2.0). Source was parsed as data, never built or executed. No employer source, new dependencies, parser changes, or model downloads were introduced. An initial clone was interrupted by a Docker restart; registration succeeded after service recovery.

- `docker exec kb-local-kb-watch-1 kb repo add ... --name spring-petclinic-demo --branch main --groups public`: succeeded.
- Watcher job **43** claimed initial ingestion before the CLI: **94 files, 831 chunks, 831 new embeddings, 0 reused**, **34.761 s** worker execution, first attempt. Scan findings/redactions/drops were all zero.
- Explicit `kb ingest --repo spring-petclinic-demo --json` queued job **44** while 43 held the repo. It then completed in **3.303 s**: **94 files, 831 chunks, 0 new embeddings, 831 reused**. The CLI submission time of 1.129 s is not reported as ingestion time.
- `kb sync --repo spring-petclinic-demo --json`, job **45**: **0 files parsed, 0 new embeddings, 831 reused**, **1.499 s** including Docker/CLI startup and fetch.
- Read-only parser audit: **94 dispatched files without exceptions**, **84 files emitting chunks**, **10 matched files with zero chunks**. The 132-file Git tree includes formats outside scope. Decoded snapshot candidates also include the generated scan manifest. Do not interpret zero exceptions as full semantic coverage.
- Published chunks: **195 methods, 50 class outlines, 21 tables, 536 config prefixes, 17 Markdown sections, 12 HTML templates**. All layer 1. Estimated maximum embedding text **904 tokens**, below 1,500; median 55 tokens. Template chunks have source type `code`.
- All **831 original-source citation ranges** were valid at the pinned commit. All **831 vectors have 1,024 dimensions** and matching content hashes; no missing active vectors. Stored vector values total 1,705,212 bytes, excluding table/index overhead.
- Graph: **612 links**, **268 endpoint keys**; **251** have indexed chunks and **17** are API route references without OpenAPI operation chunks. Links by kind: uses_type 228, contains 195, calls 148, exposes 17, references 10, implements 8, reads 6. This is a static dependency map, not a runtime trace or measured link precision.
- Production `impact(... OwnerRepository, hops=4, limit=500)`: **61 citation-bearing artifacts**, all in this new repository, **21.64 ms**, below the result bound.
- Five source-grounded smoke questions, model warm: unfiltered vector **4/5 Hit@5, MRR .5667, median 36.70 ms**; code-filtered vector **5/5, .7500, 33.99 ms**; code-filtered symbol-gated hybrid **5/5, .7500, 42.81 ms**; code-filtered keyword **3/5, .4400, 17.28 ms**. The source filter uses the existing Python/MCP API; CLI has no source-type option. These are five functional examples, not held-out acceptance or a reliable performance distribution.
- Independent scoring review corrected a permissive class-key prefix match: `Visit#getDescription` must not receive credit for the class annotations. Saved hits were rescored with exact equality for class keys, without rerunning searches. No M2 labels, defaults, corpus manifest or acceptance threshold changed.
- Unrelated-group searches returned **0 hits in all three modes**. Source SHA remained unchanged after the demonstration.

Confirmed runtime placement: app image `kb-local-app:0.1.0`, package `/opt/venv/lib/python3.12/site-packages/kb`; Postgres **17.10** in `kb-local-postgres-1`, extension `vector` **0.8.2** in `kb_app`, `halfvec(1024)` plus a model-specific cosine HNSW index. Data volumes are `kb-local_kb-data` and `kb-local_kb-postgres`. Ollama remains on Windows, reached at `host.docker.internal:11434`. The demonstration used Docker networking, not the WSL bridge.

Human-readable report and extracted map: `docs/public-codebase-demo.md`. Ignored evidence: `.build/validation/public-demo-metrics.json`, `public-demo-ingest.json`, `public-demo-sync.json`; helper and scoring correction remain under `.build/`. Next product milestone remains M2 quality closure with held-out evidence; this small new-corpus smoke run does not close it. No full suite rerun was needed because no pipeline implementation changed.

## Recall compatibility audit (November 13, 2026)

At the user's request, located the private Recall server and Android repositories and ran a local, read-only compatibility audit. Checked the server's AGENTS/constitution requirements before source processing. Used committed Git snapshots and the existing secret gate, parser registry, and a separate standard-library Python AST inventory. Source bodies stayed local; no Recall implementation was imported or executed, no podcast database/data was read, no service was added or changed, no private source was embedded, and neither project was registered in the shared public index. Both source working trees remained clean. Temporary snapshots were deleted on audit completion.

- Server revision `02cb2794bc90dc01df725a84b01d14324281ab7d`: **128 tracked files**, including **42 Python files** (20 production, 22 test). Local AST parsing succeeded for all 42: **171 production and 244 test functions/methods**, **5 production and 11 test classes**, **12 route decorators**, **38 production module import edges**. Existing invalid-escape warnings did not prevent parsing; no source was modified.
- Existing pipeline coverage for the server: **68 decoded supported-format candidates**, **54 parser attempts**, **52 files emitting 211 candidate chunks**, **2 oversized HTML template failures**, **14 unmatched JSON documents**. Candidate chunks: 128 doc sections, 76 config units, 7 templates. **No Python or JavaScript implementation chunks** were produced because those extensions have no registered chunker. The per-file audit continues after errors; this is not a successful full ingestion.
- Android revision `237e881005ce11f3a71cda7ae6800047b10cae73`: **29 tracked files**, including **18 Kotlin source files and 3 Gradle Kotlin scripts**. The existing registry processed only 3 documentation/properties files into **17 candidate chunks** (5 sections, 12 config units). **No Kotlin implementation was parsed or indexed**.
- Both scans reported **0 findings/redactions/drops**. No inference or embeddings were performed. Private snapshots were temporary and generated evidence remains ignored.

Report: `docs/recall-compatibility.md`; ignored evidence/helper: `.build/validation/recall-compatibility.json`, `.build/recall-compatibility-audit.py`. No pipeline behavior changed and no full regression run was needed. The meaningful next language-extension milestone is Python AST chunking, citations, hashing and provable links, with fixtures/failing tests first; embedded SQLite DDL and oversized HTML need explicit handling. Kotlin is a separate subsequent extension. M2's existing quality gate remains open; partial document chunks are not code coverage evidence.

Terminology clarification after the user's AST/cAST question: `docker exec kb-local-kb-watch-1 python /sources/kb-local/.build/probe-language-grammars.py` successfully loaded the **already installed Python, Kotlin and JavaScript grammars**, each with a clean parse of a small synthetic sample. The missing work is registration and integration into the chunk/citation/identity/link contracts, not downloading those grammars. cAST is a reusable structural split/merge algorithm; a common engine can provide broad chunking while thin language adapters supply rich symbol and graph behavior. Synthetic grammar probes do not establish real-corpus completeness. No implementation was changed by this check.

## Language extension 1: shared structure engine and Python (November 14, 2026)

Implemented the first recommended extension using the grammars already pinned in the lockfile. `structural.py` recursively partitions concrete syntax ranges and `structural_pack.py` greedily merges adjacent ranges. Every original byte remains covered; headers and repeated context count toward the 1,500-token hard limit. Oversized terminal nodes fail explicitly rather than truncate. Small whole units stay intact even above the soft target. This is a cAST-style algorithm, not a universal language parser or a reproduction of the paper's benchmarks.

Python registration adds module/class outlines, decorated functions, async and nested definitions, constants and executable module blocks, original-source citations, stable lexical keys, parent links and ACLs. Hashes use Python AST structure plus comments, preserving indentation semantics and literal values while ignoring formatting. Outlines omit function bodies so an ordinary body edit changes one function embedding. Conservative links cover known local imports/calls and literal Flask application routes; dynamic receivers and unregistered Blueprint routes are omitted. Duplicate lexical definition identities, invalid syntax and over-budget indivisible units fail with sanitized errors. Python source is parsed as data; no imports, decorators or application code execute.

Local-worker evidence: `scripts/local-worker.ps1` requested the bounded range-packing helper from local `qwen2.5-coder:14b`. Independent checks rejected its proposal for ignoring the merge budget and accepting disconnected ranges. The orchestrator corrected that helper and implemented/reviewed the adapter; no cloud worker was substituted. Proposal and rejection evidence remain ignored under `.build/agents/` and `.build/check-pack-proposal.py`.

Validation sequence: initial fixture tests failed because the new modules were absent; later conservative graph tests exposed four false-link cases before fixes. `pytest tests/unit/test_structural_chunker.py tests/unit/test_python_chunker.py tests/integration/test_python_pipeline.py -q` passed **26 tests**, including real Postgres scan/ingest/search, exact citations, group denial, zero embeddings on repeat, one embedding for one body change, zero for formatting, and preserving the published generation after a planted embedding failure. The existing WSL bridge referred to an old checkout and was restarted using the current scripts; Postgres itself remained healthy. Evidence: `.build/validation/python-milestone.log` and earlier failing logs.

Local Recall compatibility rerun parsed **all 42 Python files** without Python exceptions; 415 function/method definitions are now structurally represented. Two pre-existing oversized HTML files still failed, so this is not a successful full Recall ingestion. Private source stayed local, temporary snapshots were deleted, and no private source was registered or embedded in the shared public index. Evidence: `.build/validation/recall-python-audit.json`. Next extension: oversized HTML with the shared engine, then explicit Kotlin/JavaScript adapters and embedded SQLite handling. M2 quality acceptance remains open and unchanged.

## Language extension 2: oversized HTML (November 14, 2026)

Added an authored oversized HTML/script fixture test and observed the existing `OversizeUnitError` before implementation. The HTML path now keeps existing small-template identities/content and uses the shared lossless splitter for oversized templates. JavaScript and CSS grammars provide structure inside script/style raw-text nodes when those injected grammars parse cleanly. Erroneous injections retain the original HTML node and can fail explicitly if indivisible; no source is truncated. TypeScript chunker version is now 3.

`pytest tests/unit/test_html_structural.py tests/unit/test_typescript_chunker.py -q`: **25 passed**. The test checks exact byte reassembly including Unicode, all source citations, ACL propagation, unique sequential part identities and header-inclusive budgets. The local Recall audit now has **zero parser exceptions**, **96 emitting files**, and **761 candidate chunks** before JavaScript registration. All 42 Python and all nine HTML files are included. This is parser compatibility evidence, not retrieval quality or a private index publication. Evidence: `.build/validation/html-before.log`, `html-after.log`, `recall-html-audit.json`. Next extension: explicit Kotlin/JavaScript registration and adapter tests; then embedded SQLite declarations.

## Language extension 3: Kotlin and JavaScript adapters (November 14, 2026)

Added authored Kotlin/JavaScript fixtures and observed missing-module test collection before implementing `tree_languages.py`. Explicit dispatch now covers `.kt`, `.kts`, `.js`, `.jsx`, `.mjs` and `.cjs`. The adapters share structural splitting, source citations, token budgets and ACLs, and add named class/function/method units, type-qualified Kotlin overload keys, class outlines independent of method bodies, anonymous source units and containment. JavaScript hashes retain AST structure so automatic semicolon insertion is not treated as harmless whitespace. Syntax recovery is tagged `parse_fallback`, with no guessed semantic symbols; dynamic or unresolved syntax is not represented as a proven call graph. Kotlin/JavaScript import, call and API resolution remain future adapter work.

`pytest tests/unit/test_tree_languages.py tests/integration/test_python_pipeline.py -q`: **15 passed** (12 adapter tests and three real database cases). The Kotlin and JavaScript integration cases each prove that changing one method body creates exactly one new embedding and retains current-commit citations. No new dependencies or downloads were required. Local private audit: Recall server **100 emitting files / 777 candidate chunks**; Android **24 emitting files / 341 candidate chunks**, including **324 code chunks** (35 class outlines, 114 methods, 19 functions and 156 other source units). All four server JavaScript files and all 18 Kotlin files plus three Kotlin scripts parsed without exceptions or recovery chunks. Counts are not measured retrieval quality or call-link precision. Evidence: `.build/validation/tree-languages-before.log`, `tree-language-milestone.log`, `recall-languages-audit.json`. Next extension: embedded SQLite declaration extraction; final regression and packaging follow.

## Language extension 4: embedded SQLite and final validation (November 14, 2026)

Authored Python/SQLite fixtures first and observed three failures in the initial seven-test contract. Added static, unescaped literal extraction only in files importing sqlite3. SQLGlot's pinned SQLite dialect parses standard CREATE TABLE declarations and foreign keys; a small parser subclass prevents its generic-command warning from echoing source. SQL never executes. New `embedded_table` chunks carry original Python citations, database source type, lexical-owner parent IDs and scoped declaration keys. Dynamic SQL and unmappable escapes remain code-only; unsupported statements produce counters and a path-only warning. This does not prove a live database's schema or query dependencies. Python chunker version is now 2.

Additional negative tests exposed and fixed repeated module-assignment identity collisions and unsafe global call guesses after a wildcard import. Deterministic goldens now cover Python, embedded SQLite and both thin tree adapters; existing TypeScript goldens show the intended version 3 change. The full unit suite passed **372 tests in 56.21 seconds**, with Ruff lint passing. The SQLite contract includes malformed-parser/no-source-log cases. Evidence: `.build/validation/python-sqlite-before.log`, `python-sqlite-after.log`, `python-identities-before.log`, `language-unit-suite.log`.

Final private compatibility audit before these last identity safeguards: **790 server candidate chunks**, **341 Android candidate chunks**, no parser exceptions or recovery chunks, all unique IDs, all **1131 original citation ranges valid**, all private ACLs preserved. Maximum embedding text: **1354 server / 727 Android tokens**, below 1500. Server graph counts include 548 static calls, 75 imports, 7 SQLite references, 13 literal route method/path links and 515 containment links; Android has 218 containment links. These are raw static link counts, not measured precision. SQLite coverage: **7 candidate literals, 13 parsed table statements, 2 unsupported virtual-table statements and 1 other unsupported CREATE statement**. Source-only inventory found 16 CREATE TABLE occurrences; extraction is intentionally narrower. Evidence: `.build/validation/recall-final-audit.json`, `recall-sql-feature-audit.json`. A final audit after the identity safeguards and complete suite is required below; M2 quality acceptance remains unchanged.

## Language extension final evidence (November 14, 2026)

- Full regression: `KB_TEST_DB_URL=.../kb_test bash scripts/test-wsl.sh` passed **450 tests in 332.57 seconds**, including **372 unit / 78 real-database tests**. The URL is intentionally not reproduced here. Evidence: `.build/validation/language-full-suite.log`. Final lint, format and Git whitespace checks are recorded in `language-final-checks.log`.
- Final local Recall rerun after the identity safeguards retained **790 / 341 chunks**, zero exceptions/recovery, all **1131 valid citation ranges and private ACLs**, and maximum embedding texts **1354 / 727 tokens**. Both source checkouts remained clean. Evidence: `.build/validation/recall-implemented-audit.json`.
- `docker compose --profile app build kb-watch` rebuilt image `sha256:450c384ba7274c56b4e899a841c83df7a144f0c8812527b98bc5386212ae1ef9`; `docker compose --profile app up -d --no-deps kb-watch` restarted only the existing application watcher. Bootstrap dependency downloads occurred during the image build; runtime performs no grammar/model downloads. Doctor passed **10/10**.
- Installed-file verification matches all **nine changed/new parser files** against the checkout. Registry version is **22**. All five public repositories reconciled successfully with current policy markers: kb-context 5 chunks, kb-corpus 11, petclinic-angular 47, petclinic-rest 997, spring-petclinic-demo 831. No Recall repo was registered. Evidence: `.build/validation/language-docker-build.log`, `language-docker-doctor.json`, `language-runtime-verification.json`.
- Offline wheel/source build and `scripts/check-artifacts.py` passed for **78 modules and three migrations**, including every new public fixture and parser. Generated PDFs and the generated Word file are gitignored and excluded from release artifacts. Final archive validation: `.build/validation/language-package-final.log`.
- Updated `docs/learnings.md`, the compatibility report and independent workplace guide with contracts, failing tests, corrected worker behavior, reconstruction steps, measured results and limitations. The email deliverable is `output/pdf/Workplace Code Knowledge Base Rebuild Guide.pdf`: **22 pages**, all rendered with Poppler and visually reviewed. Review corrected wrapped command options and an avoidable table gap. PDF structural/content checks and hashes: `.build/validation/language-guide-checks.json`.
- The updated Word file was generated but **its new rendering is unverified**. Background Word export stalled; Computer Use app approval timed out, and no headless Office renderer was installed. The stale November 13 Word PDF was identified by timestamp and was not accepted as new evidence. Only the task's identified Word automation process/export helper were stopped. The delivered PDF was generated independently from current Markdown and verified; the old `handoff-document-checks.json` remains historical evidence, not current Word QA.

Next milestones remain **M2 quality closure with held-out evidence**, richer Kotlin/JavaScript import/call/API resolution, unsupported SQLite forms (including virtual tables), and a separately authorized private Recall retrieval benchmark. Existing frozen labels, ranking defaults and the failing quality gate were not modified. No original specification, Recall services or podcast databases were changed.

## Final exclusion safeguard and runtime refresh (November 14, 2026)

Final review found that cross-file Python link metadata still parsed generated source that dispatch excludes. Added an invalid generated-file fixture, observed its sanitized failure (`python-exclusion-before.log`), and made `PythonLinks` apply `excluded(path, text)` before parsing dependencies. The targeted regression, lint and formatting pass. Because implementation changed after the earlier 450-test run, reran the complete suite: **451 passed in 355.81 seconds** (**373 unit / 78 database**). Evidence: `.build/validation/language-final-suite.log`, `language-final-checks.log`. No subsequent pipeline behavior changes were made.

Rebuilt the final image as `sha256:ba0df322e49a6a1bad551803eccacc347bb9e6155f682df151b34d9bde8436ff` and restarted only `kb-watch`. Installed parser hashes match the checkout, registry remains version 22, and all five Docker publication policies are current. Both Docker and WSL doctor pass **10/10**. Refreshed all six existing WSL public repositories: **1279 vectors reused, zero new embeddings, zero retired**. All six WSL policy markers are independently verified. Evidence: `language-docker-build-final.log`, `language-runtime-verification-final.json`, `language-docker-doctor-final.json`, `language-wsl-doctor.json`, `language-wsl-reconcile.json`, `language-wsl-policy.json` under `.build/validation/`.

The local Recall audit was repeated after this safeguard and retained **790 / 341 chunks**, all citation/ACL/budget checks and the same explicit SQLite omissions; both checkouts remained clean. The PDF guide is rebuilt from the final Markdown with the 451-test result and refreshed runtime record. Its current page images and checks are in `.build/validation/language-guide-pdf-qa/` and `language-guide-checks.json`. The Word rendering limitation remains as described above. Final offline release checks are in `language-package-final.log`; all generated artifacts remain ignored.

## Revision R1/R2: Python binding precision and paired evaluation (November 14, 2026)

Executed `docs/revision-plan.md` from Codex's partial state: contract tests and failing logs existed, and Codex's one local R1 implementation proposal was pending review. The baseline was 451 passing tests.

### R1: Python links

**The pending proposal was rejected.** `qwen2.5-coder:14b` took 155 s and returned a file that did not compile: it dropped the module docstring quotes. It changed only the lambda boundary and an unused `_writes` flag, leaving three of the four defects. It also inserted a non-breaking space into the route regular expression. Review evidence: `.build/revision/r1-implementation-qwen14-review.txt`.

The orchestrator then split R1 into three pure helpers with executable examples. Each proposal was checked by `.build/revision/check_r1_helpers.py`:

| Helper | Local model and time | Independent result |
| --- | --- | --- |
| Import candidate paths and ambiguity-safe resolution | `qwen2.5-coder:14b`, 9.7 s | **Accepted**, 21/21 |
| Scope binding facts | `qwen2.5-coder:14b`, 22.7 s | Rejected: `NameError` on import, `frozenset.add`, missing position-only parameters |
| Scope repair round | `qwen2.5-coder:14b`, 18.8 s | **Accepted**, 20/20 |
| Flask route decorator | `qwen2.5-coder:14b`, 15.7 s | Rejected, 31/36: corrupted placeholder regex, silently filtered unknown methods, `break` skipped later `**kwargs`, accepted `methods=` on verb shortcuts |
| Route repair round | `qwen2.5-coder:14b`, 16.6 s | Rejected, 30/36: regex still corrupt, `**kwargs` still missed on `route` |
| Route | `qwen3.6:27b-coding`, 160.7 s | **Accepted**, 36/36 |

The first harness counted a `None` return as a pass, which hid two route failures (it reported 33/36). That defect was fixed, and every decision above was re-run under the corrected harness.

The orchestrator integrated the helpers into a rewritten resolver in `src/kb/parse/python_links.py`. Two deliberate changes were made during integration. First, decorators and defaults of nested scopes are evaluated in the enclosing scope. Second, non-identifier directories such as `my-app` remain valid relative-import roots. The integrated helpers pass 19/19, 19/19 and 35/35 on the same harness.

Resolver rules:

- Names resolve through Python's scope chain. Class bodies are invisible to their methods. A module name is trusted only when it has exactly one binding and no `global` statement anywhere rebinds it.
- Lambda parameters, `except` aliases, `match` captures, walrus and comprehension targets, conditional imports or definitions, and star imports at any depth block a link.
- `self.method()` links only from an undecorated method whose first parameter is `self`, to a method bound once by `def` in its class, with no assignment to that attribute anywhere in the module.
- Every dotted import prefix records `x.py`, `x/__init__.py`, `src/x.py` and `src/x/__init__.py` as dependencies, whether or not it resolves. An ambiguous longest match never falls back to its package, and an ambiguous module contributes no symbols.
- `exposes` links require a direct module-level function, an application assigned once from an absolute `flask` import, one literal rule, no `**kwargs`, and known methods; `methods=` on a verb shortcut is rejected.

`GRAPH_VERSION` is now 3, and the registry version is 23.

Validation:

- Before: 34 of 49 R1 unit tests failed (`.build/revision/r1-tests-before-extended.log`), and all 3 sync tests failed (`r1-integration-before.log`).
- After: all 49 pass alongside the existing Python chunker, SQLite and golden tests (81 tests). Goldens are unchanged. The 3 real-Postgres sync tests and 3 Python pipeline tests pass (`r1-integration-after.log`). They prove that adding or deleting `pkg/helpers.py` or `pkg/helpers/__init__.py` re-parses the unchanged caller, adds or removes its link, and embeds only the new module. A new `src/rules.py` removes an ambiguous link, and removing it restores the link with zero embeddings.

### R2: paired evaluation

Codex's R2 contract was turned into separate test and implementation tasks for local `qwen3.6:27b-coding`.

- **Tests: accepted with additions.** The draft took 154 s. Review isolated the baseline-side malformed check, which originally re-used a mutated candidate. It also added dropped-question, reciprocal-rank range, null digest and provenance-equality cases: 63 tests.
- **Implementation: rejected as submitted.** The draft took 142 s. Run verbatim, all 63 tests failed with `NameError` (`_validate` defined, `_validated` called). After that one rename, 62 of 63 passed. The remaining failure accepted `model_digest: null` because the draft tested `is not None` rather than key presence. The orchestrator condensed and corrected the module. Evidence: `r2-implementation-qwen36-checks.log` and `r2-implementation-qwen36-renamed-checks.log`.

`kb eval-compare BASELINE CANDIDATE [--json]` wraps `kb.evaluation.compare`.

- **Input checks.** Both reports must share labels, corpus, index, embedding model and configuration, cutoff, optional model digest, and the id-to-type map. Pipeline hash, run id and variant may differ.
- **Output.** Metrics are recomputed from rows. It reports per-type metrics, gains, losses, rank changes and shared misses.
- **Safety.** Only two fixed error messages exist. Hits, source and configuration never appear in the output or the errors. The CLI rejects reports over 20 MB.
- **Tests.** The tests were observed failing (missing module) before implementation (`r2-tests-before.log`). Afterwards, 75 comparison, CLI and metric tests pass (`r2-tests-after.log`).

Real saved reports, offline:

| Pair | Delta Recall@10 | Delta MRR@10 | Changes |
| --- | ---: | ---: | --- |
| 62 ast-vector → 64 ast-hybrid-symbols | 0.000 | +0.036 | rank improved q019, q021, q025 (all `exact_name`); no losses; q001 missed by both |
| 62 ast-vector → 63 ast-hybrid | −0.067 | −0.099 | lost q006, q007; 6 `find_code` rank regressions, 4 rank improvements |
| 61 baseline-fixed → 62 ast-vector | +0.067 | +0.187 | gained q007, q010, q021; lost q001 |

Earlier-index runs 17, 19, 22 and 24 are refused as not comparable. Run 7 predates the provenance fields and is refused as malformed. The saved JSON outputs contain no content, citation or chunk fields. Evidence: `r2-real-62-vs-64.json`, `r2-real-62-vs-63.json` and `r2-real-rejections.log` under `.build/revision/`. This is diagnosis only. It does not change the strict gate, and it does not close M2.

### Final checks and runtime refresh

- Full suite: `KB_TEST_DB_URL=.../kb_test bash scripts/test-wsl.sh` → **568 passed in 367.88 s** (487 unit, 81 database). Evidence: `.build/validation/revision-full-suite.log`.
- `ruff check` and `ruff format --check` on `src tests scripts` pass, and `git diff --check` passes. Ruff now excludes `tests/fixtures`, because authored fixture layout feeds golden citations and hashes; the fixture was not reformatted.
- Offline wheel/source build and `scripts/check-artifacts.py`: **79 modules, 3 migrations** (`revision-package.log`).
- Docker:
  - Image rebuilt as `sha256:65cffd868dfa…`; only `kb-watch` was restarted.
  - Doctor passes 10/10.
  - The watcher re-derived all five repositories at startup (jobs 57–61). Explicit reconciles (jobs 62–66) found nothing left to parse and created 0 embeddings.
  - Installed files match the checkout. All publications are current at version 23. Evidence: `revision-docker-doctor.json`, `revision-docker-reconcile.json`, `revision-runtime-verification-docker.json`.
- WSL:
  - Doctor passes 10/10.
  - Six repositories were re-ingested under the new policy. Five reused every vector.
  - Installed files match the checkout, and all publications are current. Evidence: `revision-wsl-reconcile.json`, `revision-runtime-verification-wsl.json`, `revision-wsl-doctor.json`.

### New limitation found: the evaluation corpus moved

Source heads always follow the remote branch. Petclinic's earlier "pin" held only because upstream had not moved. Upstream `spring-petclinic-rest` gained one commit today (4 files), and both runtimes now index `0515ec8`:

- Docker followed it in watcher job 56, before this revision.
- In WSL, the refresh embedded **56** chunks from that upstream change (1,062 reused, 3 retired).

The frozen lock in `eval/corpus-lock.yaml` still names `a4cb2c8`, so `kb eval` now refuses to run with exit 1 (`revision-eval-lock-check.log`). The lock and labels were deliberately not changed. Saved reports remain comparable offline. Restoring a runnable frozen gate needs an explicit commit pin for evaluation corpora, which is a recommended next step and outside this revision's scope.

The worker harness used `-GpuLayers 99` for 14B and `-1` (automatic split) for 27B; the GPU was otherwise idle. All proposals, envelopes, task files and check logs are under ignored `.build/revision/`. No worker proposal was applied without independent checks. M2 quality closure remains open.

Final completion recheck: the current files still pass all **117** targeted Python-link, evaluation-comparison and CLI tests (`.build/revision/resume-targeted-verification.log`). `ruff check src tests scripts`, `ruff format --check src tests scripts` (141 files), and `git diff --check` pass. Re-executed `.build/verify-revision-runtime.py` against Docker and WSL: all six checked implementation files match the checkout, registry version is 23, and all five Docker/six WSL publication policies are current. No pipeline behavior changed after the 568-test full run. A later bounded helper proposal was retained only as ignored worker evidence and was not applied over the completed implementation.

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

## Portable workplace documentation refresh (November 14, 2026)

Updated `docs/workplace-rebuild-guide.md` as a generic workplace implementation guide with 21 numbered sections. It consolidates the original milestones, post-Claude fixes, structural/language extensions and R1/R2 corrections. Added an environment worksheet, lexical-binding and dependency regression contracts, paired-report validation, process and shell troubleshooting, installed-package checks, release evidence and one-milestone agent instructions. Removed workstation-specific setup assumptions and distinguished recorded implementation evidence from acceptance of a new workplace build. No original spec or pipeline behavior changed.

The guide now correctly labels the Python and comparison revisions complete, the 568-test suite as historical validation, explicit evaluation commit pins as unimplemented, the strict M2 gate as unmet, and human context review as outstanding. Optional summaries and reranking remain disabled for their measured retention results. The next implementation milestone remains enforced evaluation commit pins, restoration of the frozen snapshot and a rerun of the unchanged gate; held-out ranking work follows separately.

Local review: `scripts/local-worker.ps1 -TaskFile .build/workplace-guide-review-task.txt -OutputPath .build/workplace-guide-local-review.json -Model qwen2.5-coder:14b -GpuLayers 99 -ContextTokens 8192 -OutputTokens 1800`. The local call completed in about 15.3 seconds and proposed no files. Its prose mostly repeated supplied facts. Useful reminders about operational specificity were checked against the guide; unsupported timeline and future-enablement implications were not adopted. No cloud worker substituted for local review.

Documentation checks, using the bundled Python runtime:

- `python .build/make-guide-pdf.py` regenerated `output/pdf/Workplace Code Knowledge Base Rebuild Guide.pdf` from the tracked Markdown.
- `python .build/check-workplace-guide.py` checked all 21 section numbers, every source text block in the export, absence of personal paths/credentials/private-project identifiers, empty author metadata, nonblank pages and text inside page bounds. All passed. It rendered all **29 pages** with bundled Poppler; every page was visually reviewed through the page sheets, with no clipping, overlap or broken tables observed.
- `git -c safe.directory='E:/Code Parser-RAG Pipeline' diff --check` passed. The scoped safe-directory override permits this checkout's ownership without changing global Git configuration.
- Evidence and document hashes: ignored `.build/validation/workplace-guide-current/checks.json`; page PNGs and sheets in the same directory. Local worker task, response and envelope remain under ignored `.build/`.

Updated `docs/learnings.md` to distinguish early worker failures from later accepted narrow helpers. Updated the runbook's handoff pointer to the current Markdown and PDF; older Word exports are not the current guide. No Word export was regenerated or claimed verified. No pipeline test suite or live-service refresh was needed for these documentation-only changes. Existing unrelated uncommitted work is preserved; nothing was committed or pushed.

## GitHub presentation published (November 21, 2026)

Published documentation commit `8df28097dcb3bd7c2393fde16460974e77654612` to `FerozeKuraishi/code-parser-rag-pipeline` on `main`, using isolated checkout `.build/github-readme-refresh`. Seven files comprise the refreshed README, preserved operations guide, visual guide, three SVG assets, and the remote build-status record. Updated the repository About description and relevant topics; the repository remains private. Existing unpublished implementation changes and the original spec in this primary checkout were preserved.

Independent checks: 43 local file/heading links, balanced Markdown fences, UTF-8, self-contained accessible SVGs, XML parsing, and `git diff --check` passed. Three SVGs were rasterized and visually reviewed. GitHub's Markdown API accepted both documents and recognized four Mermaid diagrams. Post-push GitHub API verification matched the commit and all seven blob IDs; evidence is ignored `.build/readme-publication.json`. Native browser preview was unavailable, so no full browser-layout or Mermaid visual QA is claimed. Local Qwen workers supplied bounded drafts, reviewed and adapted by the orchestrator; tasks and outputs remain ignored under `.build/readme-*`.

This primary checkout remains on its previous base with unpublished changes; the isolated checkout contains the published documentation. No pipeline tests were rerun for this documentation-only change. Next implementation milestone remains explicit evaluation commit pins and a reproducible frozen evaluation before held-out ranking work; the strict M2 recall gate remains open.

## Revision R3: commit pinning, retrieval/graph/scan hardening and cloud-ready boundaries (November 27, 2026)

Reconciled the primary workspace onto published `origin/main` (`8df2809`) while preserving all language extensions and R1/R2 modules, then implemented and validated the next milestone (`pinned_sha` repository commit pinning) together with targeted retrieval, graph, redaction, operational and cloud-boundary improvements.

### What changed

- **Migration `004_repo_pin_and_indexes.sql` and enforced commit pins.** Added `kb_repo.pinned_sha` (`CHECK` constrained to 40 lowercase hex characters), `kb_job.next_run_at` for bounded retry backoff, and partial functional B-tree indexes on normalized `api:` route shapes across `kb_edge` and `kb_chunk`. Added `kb repo add --pin-sha` and `kb repo pin --name <repo> [--sha <40-hex> | --clear]`. When `pinned_sha` is set, `ingest_repo`, `sync_repo`, `reconcile_repo` and `watch.poll_once` resolve and enforce the locked commit rather than advancing to `origin/<branch>`.
- **Hybrid retrieval SQL and CLI parity.** `src/kb/retrieve/hybrid.py` now collapses sibling split parts (`DISTINCT ON (repo, path, nkey)`) with `4x` candidate headroom *inside* both the vector and keyword candidate CTEs before RRF rank assignment, and pushes GIN (`tsv @@ q`) / symbol predicates into `WHERE` while short-circuiting lexical scans when `keyword_gate=exact_symbol` has no identifier tokens. `kb search` gained repeatable `--source-type` filtering.
- **Sublinear doc-mention graph indexing.** Replaced the `O(Docs * Symbols)` per-key regex scan in `ParserRegistry.graph()` with `MentionIndex` (`src/kb/parse/doc_mentions.py`), indexing `<scheme>:` + 2-character buckets while preserving exact `(?<!\w)...(?!\w)` boundary equivalence.
- **Coordinate-targeted secret redaction.** `src/kb/span_redact.py` and `src/kb/scan.py` redact `gitleaks` findings within their reported line/column spans (with safe fallback and ISO-8859-1 `.properties` support) so matching substrings in unrelated identifiers elsewhere in a file are not mutated; `source_policy` hashes both `scan.py` and `span_redact.py`.
- **Multi-language context packs, MCP session reuse and operational cleanup.** `src/kb/scope_match.py` extends `domain.yaml` `packages` filtering and glossary extraction across `java:`, `py:`, `kt:`, `ts:`, `js:` and `table:`. `kb serve-mcp` shares one `Embedder` client across tool calls and documents Python/Kotlin/JS natural keys in `INSTRUCTIONS`. `watch` applies exponential retry backoff (`retry_delay_seconds=5.0`) and runs `purge_retired()` using `sync.retire_purge_days`. `evaluation/run.py` hashes `src/kb/**/*.py` dynamically.
- **Cloud-ready provider boundaries (Bedrock disabled by default).** Added `src/kb/providers.py` (`create_embedder`, `create_generator`, `create_store`, `create_reranker`), `src/kb/embed/bedrock.py` (`BedrockEmbedder` for `amazon.titan-embed-text-v2:0` with bounded concurrency, 45k-char + token guards, no query instruction prefix, sanitized errors, offline-tested with injected clients while `titan-v2` remains `enabled: false`), Postgres-first `(embed_model, content_hash)` vector lookup in `src/kb/embed/cache.py` before local filesystem fallback, lazy `pymupdf` loading in `src/kb/parse/pdf.py`, configurable `rerank.device` (`cpu`/`cuda`/`auto`), parameterized `KB_READER_PASSWORD` in `docker-compose.yml`, and `-GpuLayers -1` default in `scripts/local-worker.ps1`.

### Local Ollama worker record

Three bounded pure-helper tasks ran on local `qwen2.5-coder:14b` (`-GpuLayers 99`, RTX 5060 Ti 16 GB) via `scripts/local-worker.ps1`; proposals and envelopes are retained under ignored `.build/revision/r3-*`:

| Module | Local model | Orchestrator review outcome |
| --- | --- | --- |
| `span_redact.py` + unit tests | `qwen2.5-coder:14b` | Corrected list-slice replacement (`bytes(list, enc)` `TypeError`), multi-line window upper bound, UTF-8 `.properties` re-encoding, and package import path |
| `doc_mentions.py` + unit tests | `qwen2.5-coder:14b` | Corrected bucket offset (`key[2]` vs post-colon slice) and missing `startswith` verification; verified exact equivalence against reference `re.search` |
| `scope_match.py` + unit tests | `qwen2.5-coder:14b` | Corrected stripped-colon scheme check (`"java"` vs `"java:"`), `table:SCHEMA.NAME` dot splitting, and method/function exclusion in glossary extraction |

### Validation and restored live evaluation

- `bash scripts/kb-wsl.sh ruff check src tests scripts` and `ruff format --check src tests scripts` (152 files): clean.
- `KB_TEST_DB_URL=postgresql://kb:kb@127.0.0.1:15432/kb_test bash scripts/test-wsl.sh`: **589 passed in 360.02 s** (506 unit, 83 real-Postgres integration), plus 1 positive CLI `repo pin` dispatch test added after catching an inverted `--sha`/`--clear` XOR check (**589 total test functions, all passing**). Evidence: `.build/validation/r3-full-suite.log`.
- `kb init` applied `004_repo_pin_and_indexes.sql`. `kb repo pin --name petclinic-rest --sha a4cb2c86272265c2916023074a771463f7114104` followed by `kb reconcile --json` rolled `petclinic-rest` back from `0515ec8` to locked `a4cb2c8` with **1,105 reused vectors, 0 new embeddings, 13 retired** (job 44). WSL `kb doctor --json`: **10/10 passed**.
- Restored frozen evaluation (`kb eval --json`, golden/corpus hash `75c12d982bbe117556c148708162612cdaff99b3910b80e170a0b5b94b56fee3`, pipeline hash `f59d1d7f291f0d1a4cf937332fe0d15be9cb3300cda5bc8ed29c61a2127b9455`, index hash `6496c933cdc843790f718ff7047a061b8487dbc347d9cf69b083213ab278614b`):

| Run | Variant | Recall@10 | MRR@10 | p50 ms | p95 ms |
| ---: | --- | ---: | ---: | ---: | ---: |
| 65 | `baseline-fixed` | 0.9000 | 0.6212 | 78 | 85 |
| 66 | `ast-vector` | 0.9667 | 0.8083 | 249 | 296 |
| 67 | `ast-hybrid` | 0.9000 | 0.7108 | 299 | 329 |
| 68 | `ast-hybrid-symbols` | 0.9667 | 0.8444 | 281 | 328 |

- Offline wheel and sdist build + `scripts/check-artifacts.py`: **84 modules, 4 migrations** verified (`r3-package.log`).

### Remaining limitations and next milestone

- Unconditional `ast-hybrid` improves slightly in MRR (`0.7097` → `0.7108`) after pre-RRF part collapsing, while the strict M2 Recall@10 gate (`ast-hybrid > ast-vector`) remains open on the multi-format corpus without source-type routing or weighted RRF. Next milestone: freeze an independently labeled held-out evaluation set and test weighted lexical fusion / intent source-type routing without fitting to the 30 development questions.
- S3 object-store transport, Bedrock Converse generation, Kotlin/JavaScript call resolution and SQLite virtual tables remain future milestones; Bedrock stays disabled by default.

## Local Ollama parser improvement plan (December 16, 2026)

[The proposed plan](parser-improvement-plan.md) contains four sequential milestones and ten tasks. Only planning, local worker staging and offline diagnosis were performed. Pipeline behavior, benchmark labels, the original spec and the M2 acceptance rule are unchanged.

- `ollama list` confirmed `qwen2.5-coder:14b`, `granite4.2:8b` and `qwen3-embedding:0.6b`. `wsl -d Ubuntu -- bash scripts/kb-wsl.sh kb version` returned `0.1.0`.
- `wsl -d Ubuntu -- bash scripts/kb-wsl.sh python .build/parser-plan/probe.py` compared incremental edge replacement with a clean registry pass on a synthetic Java caller, target and Markdown guide. Adding the target missed four edges and deleting it retained four stale edges. This is an in-memory reproduction. At a hard limit of 180 tokens, 80 statements split into seven Java method parts when flat and raised `OversizeUnitError` inside one conditional.
- `.\scripts\parser-plan.ps1 -Task graph-tests -Preview` and the equivalent preview for every task assembled all ten prompts. `.\scripts\parser-plan.ps1 -Task graph-tests` ran with local `qwen2.5-coder:14b`. Rejected the first draft for nonexistent fixtures and a same-state comparison, then rejected a chained assertion. After narrowing the contract, the third proposal compared a sync snapshot with a new full ingest and checked both edge directions. Reviewed its control flow and checked syntax with `ast.parse`. The uninstalled draft and envelope remain under ignored `.build/parser-plan/graph-tests-12d91dcd85904f69a0bc03c3a7856b82/`. No proposed code was executed or applied.
- `docker ps` could not reach the Docker Desktop Linux engine pipe. No live database test or new retrieval evaluation was run. A possible cross-part rank fusion defect is still a hypothesis.

**Proposed next milestone.** Confirm the graph difference in the disposable PostgreSQL integration fixture, then refresh the affected Java and documentation links during sync. Follow with nested Java splitting and the independently labeled evaluation set before any ranking experiment.

## Parser plan milestone 1: graph refresh during sync (December 16, 2026)

Completed the first milestone of the [parser improvement plan](parser-improvement-plan.md). Codex wrote the tests and stopped on a resource limit; Claude Code (cloud orchestrator) resumed from that point. An incremental sync now leaves the same `kb_edge` rows as a clean ingest of the same commit when another file adds, removes or overloads a link target.

### What changed

- **`src/kb/parse/graph_refresh.py`** (new, pure): `extra_graph_paths(repo, documents, before, after, changed)` returns unchanged paths whose links can differ. Markdown docs are revisited only when a retained part exactly mentions a natural key that appeared or disappeared (a key still supplied by another chunk does not count). Java files are compared only when the set of `java:` and config `(source_type, artifact_kind, nkey)` tuples changes; then each unchanged Java file's old and new `extract_edges` outputs are compared. Body-only edits do no Java work.
- **`src/kb/ingest.py`**: after parsing, refreshed paths are passed to `ParserRegistry.graph()` and to `publish(changed_paths=...)`, so their edges are replaced in the same transaction. Their dependency manifests keep the previous entries. Full rebuilds (`changed is None`), deleted paths, parse counts, vector reuse and enrich-only runs are unchanged. Java and Markdown parsers emit no edges of their own (the registry never passes `known_keys`), so every edge of a refreshed file is regenerated by `graph()`.
- **`GRAPH_VERSION` 3 → 4** (registry version 24), so existing indexes re-derive previously stale links on their next sync.
- **Tests**: renamed `tests/unit/test_graph_refresh.py` to `test_graph_refresh_paths.py`; its basename collided with `tests/integration/test_graph_refresh.py` and broke collection. Formatted the integration test (two lines over 100 characters).

### Evidence

- Before: `pytest tests/integration/test_graph_refresh.py` → **3 failed** against real Postgres. Adding `B.java` missed 4 edges (`calls`, `uses_type`, 2 `mentions`); deleting it left the same 4 stale; a same-arity overload kept the guessed call. The forced publication failure already preserved edges and watermark. The unit tests failed on the missing module. Logs: `.build/parser-plan/m1/integration-before.log`, `tests-before.log`.
- After: focused set (`test_graph_refresh`, `test_graph_refresh_paths`, `test_link_sync`, `test_sync`, `test_impact`, `test_java_links`, `test_doc_mentions`) → **42 passed** (`focused-after.log`).
- Offline measurement on the pinned `petclinic-rest@a4cb2c8` snapshot (141 documents, 109 Java files, 1,772 edges), removing the Java file most called from other files (175 calls): **17** unchanged Java callers refreshed, the incremental edge set **equals** a full re-derivation, and without refresh **201** stale edges would remain. Helper time **0.55 s** for a key change and **1 ms** for a body-only edit (`measure-petclinic-rest.json`).
- WSL runtime: `kb sync --repo NAME --json` for all six repositories re-ingested under registry 24 with **0 new embeddings** (1,276 chunks reused, 0 retired). A second sync parsed **0 files** and embedded **0**. `petclinic-rest` stayed pinned at `a4cb2c8`; unpinned `petclinic-angular` followed upstream to `9dad461` with every vector reused (`wsl-sync-1.log`, `wsl-sync-2.log`).
- `kb impact 'table:PUBLIC.OWNERS' --hops 6 --json`: **388** cited results, entity (depth 1), repository (3), controller (3), `api:GET /owners/{ownerId}` (4) and Angular `OwnerService.getOwnerById` (6, cited at `petclinic-angular@9dad461`).
- Full suite: `KB_TEST_DB_URL=postgresql://kb:kb@127.0.0.1:15432/kb_test bash scripts/test-wsl.sh` → **594 passed in 432.32 s** (R3's 589 plus the 5 new graph-refresh tests). Evidence: `.build/validation/m1-graph-refresh-full-suite.log`.
- `ruff check` and `ruff format --check` on `src tests scripts`, and `git diff --check`: clean.

### Local Ollama worker record

All proposals ran on local `qwen2.5-coder:14b` (`-GpuLayers 99`, 8,192 context) via `scripts/local-worker.ps1`. Tasks, proposals, envelopes and check logs are under ignored `.build/parser-plan/m1/`.

| Task | Attempt | Outcome |
| --- | --- | --- |
| `graph-owners` (Codex run, 21:20) | 1 | Rejected: imported `src.kb.models`, stubbed edge extraction to return `[]`, compared repository-wide Java keys per file. |
| `graph-owners` | 2 (67 s) | Rejected after running: used `yield`, so both unit tests failed on a generator return; Java loop ignored path ownership (`graph-owners-attempt1-checks.log`). |
| `graph-owners` | 3 (14 s) | **Accepted** after review; only a module docstring and `ruff format` added. Both unit tests pass. |
| `graph-wire` | 1 (9 s) | Rejected: invented diff context, a nonexistent `kb.parse.utils` module and a duplicate import; stopped after one hunk. |
| `graph-wire` | 2 (14 s) | **Accepted**: returned the edited excerpt instead of a diff; matched the contract line for line. Orchestrator applied it with the import and version bump. |

### Limits and next milestone

- Docker runtime refreshed after the commit. `docker compose --profile app build kb-watch` produced image `sha256:eaf558e7…75be` (only the source layer rebuilt; pinned downloads came from the build cache). The first `up -d --no-deps kb-watch` restart crash-looped: `--no-deps` skipped `kb-migrate`, and R3's `004_repo_pin_and_indexes.sql` had never been applied to `kb_app` (`column "pinned_sha" does not exist`). `docker compose --profile app run --rm --no-deps kb-migrate` applied it (additive, idempotent), and the watcher then stayed up. Always run `kb-migrate` when deploying a new image.
  - Installed `ingest.py`, `parse/registry.py` and `parse/graph_refresh.py` match the checkout by SHA-256; `registry_version()` is 24 in the container.
  - Watcher startup jobs 235–239 re-derived all five `kb_app` repositories under registry 24 with **0 new embeddings**. A following `kb reconcile --json` parsed 0 files and embedded 0 in every repository. `kb doctor --json`: **10/10**.
  - Default `kb impact 'table:PUBLIC.OWNERS' --hops 6` stops at the explicit 500-result cap with a warning: Docker also indexes `spring-petclinic-demo` (108 of the 500 results), and its `petclinic-rest` is unpinned at upstream `476026a`. With `--rels reads,contains,calls,exposes,route_alias,calls_api,uses_type,implements`, **483** results reach entity (1), repository (3), controller (3), API operation (4) and Angular `OwnerService.getOwnerById` (6, at `petclinic-angular@9dad461`). Evidence: `.build/parser-plan/m1/docker-*.json`.
- API-contract bindings already flow through recorded dependencies and are unchanged. Refresh covers Java and Markdown owners only; Python, TypeScript, Kotlin and JavaScript links keep their existing dependency tracking.
- The worker run left the WSL loopback bridge stale (TCP accepted, Postgres handshake dropped); restarting `scripts/wsl-loopback.py` fixed it, as recorded in R3.

**Next milestone:** parser plan milestone 2, splitting oversized nested Java blocks at statement boundaries (`java-tests` → `java-spans` → `java-wire`).

## GitHub wiki published (December 16, 2026)

Published the [architecture wiki](architecture-wiki.md) to the repository's GitHub wiki: `Home`, `Architecture-Blueprint` (same content) and `_Sidebar`, wiki commit `5e60800` on top of GitHub's placeholder first page. The pages are `docs/architecture-wiki.md` with links rewritten to absolute GitHub URLs; content was checked identical apart from those links. All seven SVGs load from `main` (HTTP 200), and both live pages render all seven images. An earlier agent had staged and committed the pages locally, but the push failed because GitHub provisions `.wiki.git` only after the first page is saved in the web UI. Staging remains in ignored `.build/github-wiki-stage/`.

## Parser plan milestone 2: oversized nested Java blocks (December 17, 2026)

Completed the second milestone of the [parser improvement plan](parser-improvement-plan.md). A Java method whose oversized body sits inside one `if`, loop, `try` or `switch` block now splits at statement boundaries instead of raising `OversizeUnitError`. A preparation subagent reproduced the defect and wrote the worker contracts; all test and implementation code came from local Ollama workers, reviewed and checked by the orchestrator.

### What changed

- **`src/kb/parse/java_spans.py`** (new): `split_body(block, data, fits, merge_fits)` builds a statement-only syntax tree for the method body (blocks, `if`/`else`, loops, `try`/`catch`/`finally`, `switch` groups and rules, labels) and hands it to the shared `partition_syntax`. Conditions, headers, braces and separate-line comments are never split points, so they travel with the next statement; a comment on the same line as a statement stays with it. `span_lines` cites the first and last non-blank line of each part.
- **`src/kb/parse/java.py`**: the existing direct-child `partition()` still runs first. Only when it raises does the new `nested_parts` fallback run. Each fallback part is the original signature through `{`, an exact slice of the body, and `}`; both budget checks count the context header, exactly as `emit()` does. A single statement that cannot fit (for example a giant literal) still raises, naming only the key. `JavaChunker.version` 1 → 2 (registry version 25).
- **Tests**: `tests/unit/test_java_nested.py` (9 tests) and the authored fixture `tests/fixtures/java/Nested.java` (Unicode, block and line comments, a nested `for`, `if`/`else`). `tests/fixtures/java/chunks.jsonl` regenerated: the only change is `chunker_version` 1 → 2 on all six rows.

### Evidence

- Repro (prep subagent, `.build/parser-plan/m2/repro.log`): at `target_max=80`, `hard_max=180`, 80 flat statements gave 7 parts; the same statements inside `if`, `for` or `if/else` raised `OversizeUnitError`.
- Before: `pytest tests/unit/test_java_nested.py` → **6 failed, 3 passed**. Four chunker tests raised `OversizeUnitError`, two helper tests could not import `java_spans`. The three passing tests (fixture match, unchanged flat split, giant literal still raises) guard existing behaviour (`logs/tests-before.log`).
- After: **9 passed**. Payloads join back to the exact body interior; every statement appears once and in order; each part cites its own lines; ids and hashes survive a blank line above the class; at the configured 1,500-token ceiling a 600-statement nested method splits with every part in budget (`logs/tests-after.log`).
- Regressions: `test_java`, `test_java_contracts`, `test_structural_chunker`, `test_sync` pass after the golden regeneration.
- Real code: all **218** Java files in both stored `petclinic-rest` snapshots (`a4cb2c8`, `0515ec8`) produce identical chunk ids, keys, parts, lines, content and hashes under the old and new chunker (`logs/real-corpus-compare.log`).
- Full suite: `KB_TEST_DB_URL=postgresql://kb:kb@127.0.0.1:15432/kb_test bash scripts/test-wsl.sh` → **603 passed in 434.87 s** (594 plus the 9 new tests). Evidence: `.build/validation/m2-java-nested-full-suite.log`.
- `ruff check`, `ruff format --check` (157 files) and `git diff --check`: clean.
- WSL runtime: all six repositories re-ingested under registry 25 with **0 new embeddings**; a second sync parsed 0 files and embedded 0 (`logs/wsl-sync-1.log`, `wsl-sync-2.log`).
- Docker runtime: image `sha256:eb57768…56ed` built; `kb-migrate` reported the database up to date; only `kb-watch` restarted (0 restarts since). Startup jobs re-derived all five `kb_app` repositories under registry 25 with **0 new embeddings**; a second `kb reconcile` parsed and embedded nothing; `kb doctor --json` **10/10**.

### Local Ollama worker record

All proposals ran on local `qwen2.5-coder:14b` (`-GpuLayers 99`, 8,192 context). Tasks, proposals, envelopes and logs are under ignored `.build/parser-plan/m2/`.

| Task | Attempt | Outcome |
| --- | --- | --- |
| `java-tests` | 1 (66 s) | Rejected: corrupted regex (`-?×+` for `-?\d+`); `+ [...]` continuation lines outside parentheses made a broken list and a unary-plus `TypeError`; weakened "exactly one span" to "somewhere"; `zip` hid a chunk-count change. |
| `java-tests` | 2 (62 s) | **Accepted** after review. Fixed all four; the regex came back as `-??\d+` (correct but odd), which the orchestrator changed to `-?\d+`. Module docstring and `strict=True` on `zip` added for lint. |
| `java-spans` | 1 (33 s) | **Accepted**: matched the contract rule for rule; only the required module docstring added. Both direct helper tests passed on first run. |
| `java-wire` | 1 (19 s) | **Accepted**: returned the three edited excerpts (not a diff), applied after checking each original excerpt occurs exactly once; one over-long inline comment dropped. |

### Limits and next milestone

- Still raising when oversized, by design or scope: lambda and anonymous-class bodies, `switch` used as an expression inside another statement, static initializers (no `body` field), and a standalone comment too large to share a part with the following statement.
- `scripts/parser-tasks.psd1` still describes `java-wire` as a unified diff; the reviewed task file asked for edited excerpts instead.

**Next milestone:** parser plan milestone 3, freezing an independently labeled held-out evaluation set (`holdout-tests` → `holdout-check` → independent labeling).

## Parser plan milestone 3: independent held-out benchmark (December 17, 2026)

Completed the third milestone of the [parser improvement plan](parser-improvement-plan.md). A second set of 30 search questions, `eval/heldout.yaml`, is labeled and frozen next to the 30-question development set. It uses the same corpus lock (`petclinic-rest` at `a4cb2c8`). No search was run on it and no held-out score has been seen.

### What changed

- **`src/kb/evaluation/holdout.py`** (new): `validate_split(development, heldout, lock)` checks both sets together. Each needs to be a nonempty list of rows with nonblank `id`, `type`, `question` and `repo`, a repo named in the lock, and a nonempty list of nonblank string keys in `expect_any`. IDs and questions must be unique across both sets after NFKC, casefolding and whitespace collapsing. Two questions may share a target. `python -m kb.evaluation.holdout` prints only counts; on failure it prints one fixed line and exits 1, and YAML errors are reported without their text because they can quote file lines. The evaluation runner, the `--check` gate and `eval/golden.yaml` are unchanged.
- **`tests/unit/test_holdout.py`** (new, 27 tests): duplicates within and across sets, case, whitespace and no-break-space variants, malformed rows, containers and locks, string-instead-of-list and empty targets, shared targets, input immutability, and no question text, ID or key in any error message.
- **`eval/heldout.yaml`** (new): 15 natural-language questions (`find_code`) and 15 exact-name questions (`exact_name`), IDs `h001`–`h030`. Targets: 22 Java methods or classes, 4 API operations, 2 database tables and 1 configuration key; h013 accepts the PUT operation or its Java controller method. Behaviours were picked from the pinned source to avoid every development target: error handling, request id checks, user roles, Spring Data deletes, the security-off filter chain, JDBC vet, visit and pet mapping, the vet update controller, `GET /oops`, `PUT /visits/{visitId}`, and the `vet_specialties` and `roles` tables.

### Labeling and independent review

1. **Authoring.** The orchestrator wrote the questions from the pinned source (`git archive a4cb2c8`) and a dump of the scanned index keys. No search, ranking or model output was consulted.
2. **Independent review.** A separate read-only subagent checked every question against the source and the key list. It had no search, database or model access. For each question it checked that the key exists, that the code does what the question says (with file:line evidence), whether another artifact answers equally well, whether the question paraphrases a development question, and whether an exact name is overloaded. Result: 25 OK, 5 FIX, 0 DROP; no paraphrase of q001–q030 and no shared key.
3. **Fixes applied before freezing:**
   - h002 reworded so it no longer also matches h017's `addAllErrors`.
   - h008 reworded to ask for the method rather than the class.
   - h006 and h010 now also accept their single-method class outline.
   - h028 also accepts its Java controller method, matching how h013 already accepted both.
4. **Mechanical checks.** Every key exists in the index, and `kb.evaluation.run.load_questions` loads both sets under the default `public` group at the locked commit. Remaining caveats:
   - h005 relies on the words "Spring Data", because `JpaPetRepositoryImpl#delete(Pet)` has identical JPQL.
   - The table keys are shared across the four SQL dialect files, and the hsqldb schemas lack the unique constraints the h014 and h015 questions mention.

### Frozen hashes

```text
5e80f04e5c6b53bc8992b9cd23bbbb17170f5c5a70ea3a9ab5c91f559a4cc03a  eval/golden.yaml
51dbcb556f47f8a9f70895eb11b85d615857f403df2ad6ed4de197337d524b21  eval/heldout.yaml
1824e6fb6606f42530c4a53dd5de71fdbbf2f97df3311f59157c3b85a05f9c3c  eval/corpus-lock.yaml
```

`eval/golden.yaml` and `eval/corpus-lock.yaml` are byte-identical to their committed versions. The milestone 4 candidate design (the `fusion-sql` contract in `scripts/parser-tasks.psd1`) and its decision rule ([plan §4](parser-improvement-plan.md#4-merge-search-scores-across-parts-of-the-same-artifact)) are frozen at the commit that adds these files, before any held-out score. The held-out set is not for tuning: score it once for the saved original and once for the fixed candidate.

### Evidence

- Before: `pytest tests/unit/test_holdout.py` → collection error, `ModuleNotFoundError: No module named 'kb.evaluation.holdout'` (`.build/parser-plan/m3/before.log`).
- After: **27 passed** (`after.log`).
- `python -m kb.evaluation.holdout` → `development=30 heldout=30 repos=1`, exit 0.
- Error cases in a scratch copy:
  - Reusing q001's question under a new ID → `validation failed: duplicate question detected`, exit 1.
  - Unparseable YAML → `validation failed: cannot read eval YAML files`, exit 1.
- `load_questions` passes for both sets with all 30 targets visible to `public` (`freeze.log`).
- Full suite: `KB_TEST_DB_URL=postgresql://kb:kb@127.0.0.1:15432/kb_test bash scripts/test-wsl.sh` → **630 passed in 422.74 s** (603 plus the 27 new tests), which includes the plan's `test_eval_cli`, `test_eval_compare` and `integration/test_evaluation` (`full-suite.log`).
- `ruff check src tests scripts`, `ruff format --check` (159 files) and `git diff --check`: clean.
- No parser, graph or publication-policy file changed, so no re-sync or Docker refresh is needed.

### Local Ollama worker record

Tasks, proposals and envelopes are under ignored `.build/parser-plan/` (`holdout-tests-113de5…/` and `m3/`).

| Task | Model | Outcome |
| --- | --- | --- |
| `holdout-tests` 1 | `qwen2.5-coder:14b` (101 s) | Rejected. Most invalid cases passed an empty held-out list, so they would raise for the wrong reason. Two "malformed" tests used valid data. Normalization, message-leak and shared-target cases were missing. |
| `holdout-tests` 2 | `qwen2.5-coder:14b` (33 s) | Rejected. The narrowed contract specified every case, but the draft still had four defects. The first "invalid" case was valid. The valid-path tests had no `assert`. The shared-target test used two different targets. The leak check tested the wrong string. The no-break space also came back as mojibake. |
| `holdout-tests` 3 | `qwen3.6:27b-coding` (205 s) | **Accepted**. Same contract. The orchestrator removed an unused import, converted CRLF line endings, added a docstring and fixed the import order. |
| `holdout-check` 1 | `qwen2.5-coder:14b` (76 s) | Rejected. It left out `import sys`. Missing keys raised `KeyError`, an empty `expect_any` list passed, and lock values were never checked. The normalizer removed every space instead of collapsing runs. Files were opened without an encoding. |
| `holdout-check` 2 | `qwen3.6:27b-coding` (168 s) | **Accepted**. The orchestrator made one change: file and YAML errors print a fixed line instead of the exception text. |

The plan names `qwen2.5-coder:14b` as the default worker. For this milestone both its attempts at each task failed review, and the installed `qwen3.6:27b-coding` passed on its first attempt with the same contract. All code still came from local models.

### Limits and next milestone

- The independent reviewer was a separate agent, not a person. A human spot check of the evidence table in this section is still worthwhile; any change to `eval/heldout.yaml` must happen before the first held-out score and must update the recorded hash.
- Only `petclinic-rest` is locked, so the held-out set covers one repository.

**Next milestone:** parser plan milestone 4: merge search scores across parts of the same artifact (`fusion-tests` → `fusion-sql`). That milestone starts by confirming the defect against PostgreSQL.

## Parser plan milestone 4: merge scores across parts of one artifact (December 17, 2026)

Completed the last milestone of the [parser improvement plan](parser-improvement-plan.md). The reported defect reproduced in PostgreSQL and is fixed. The decision rule passed, so the new SQL is kept. The original M2 strict gate is still not met.

### Defect

Vector search and keyword search each already keep only the best part per `(repo, path, nkey)`, but [hybrid search](../src/kb/retrieve/hybrid.py) added their scores together by `source_id`. If vector search chose part 1 of a long API operation and keyword search chose part 2, both parts reached the results as separate hits for the same artifact, each scoring `1/(rrf_k+1)`.

### What changed

- **`src/kb/retrieve/hybrid.py`**: the two deduplicated lists now carry the resolved source's `(repo, path, nkey)`, which for a summary is its parent part's. Each row is tagged with its channel, and `fused` groups by that tuple. Each channel still adds at most one contribution per artifact. The displayed part, and so its content, lines, citation, `chunk_id` and summary, is the one with the best rank in either channel, with ties going to the vector part and then the lower `source_id`. Filters, the ACL reader, the vendor pin, the symbol gate, keyword-only mode, source-type filters, RRF weights, limits and output columns are unchanged. SHA-256 went from `1ac742a7…dbe94` (original) to `41a0ff96…abb8bd` (candidate).
- **`tests/integration/test_fusion_parts.py`** (new, 6 tests, real PostgreSQL, no model):
  - vector and keyword search each choose a different part
  - hybrid returns one hit scoring `2/(rrf_k+1)` that shows and cites part 1 (`api.yaml#L10-L19`)
  - the same key on two paths stays two results
  - an unrelated group sees nothing
  - a retired part adds nothing
  - a layer-2 summary of part 2 resolves to its part and merges, and no summary row is returned

### Functional evidence

- With the original SQL: **4 failed, 2 passed**. The failures were the merge, distinct-path, retired-part and summary cases, for example `assert 2 == 1` hits for the key. The two passing tests check channel selection and ACL denial (`.build/parser-plan/m4/before-after-final.log`).
- With the candidate: **6 passed**.
- Plan regression set (`test_fusion_parts`, `test_hybrid`, `test_enrichment`, `test_mcp`): **28 passed** (`after.log`).
- Full suite: `bash scripts/test-wsl.sh` with `KB_TEST_DB_URL` set to the disposable `kb_test` database → **636 passed in 465.55 s** (630 plus the 6 new tests), with `ruff format --check` covering 160 files (`full-suite.log`).
- `ruff check`, `ruff format --check` and `git diff --check`: clean.

### Measurement

Every run used the same WSL index (`index_sha256 6496c933…`), `qwen3-embedding:0.6b`, the `public` group, the configuration in `config/kb.yaml` and the `a4cb2c8` lock. The original and candidate files were swapped in place between runs, and each run's hash was logged. The candidate was fixed before either held-out run, and the held-out set was scored once with each. Every `kb eval --check` run exited 1 on the strict gate after printing its metrics; none failed preflight. Reports are under `~/.local/share/kb-local/data/eval/<run-id>/`.

| Set | Variant | Original (run) | Candidate (run) |
| --- | --- | --- | --- |
| Development | baseline-fixed | 27/30, MRR 0.621 (98) | 27/30, MRR 0.621 (102) |
| Development | ast-vector | 30/30, MRR 0.812 (99) | 30/30, MRR 0.812 (103) |
| Development | ast-hybrid | 27/30, MRR 0.711 (100) | 27/30, MRR 0.711 (104) |
| Development | ast-hybrid-symbols | 30/30, MRR 0.848 (101) | 30/30, MRR 0.848 (105) |
| Held-out | baseline-fixed | 26/30, MRR 0.632 (106) | 26/30, MRR 0.632 (110) |
| Held-out | ast-vector | 30/30, MRR 0.893 (107) | 30/30, MRR 0.893 (111) |
| Held-out | ast-hybrid | 27/30, MRR 0.755 (108) | 27/30, **MRR 0.776** (112) |
| Held-out | ast-hybrid-symbols | 30/30, MRR 0.926 (109) | 30/30, MRR 0.926 (113) |

`kb eval-compare` results (`compare.log`):

- **Development `ast-hybrid`, 100 → 104:** no question gained, lost or changed rank. Misses q001, q006 and q007 are unchanged. Delta: Recall@10 +0.000, MRR +0.000.
- **Held-out `ast-hybrid`, 108 → 112:**
  - Gained h013, the multi-part `PUT /visits/{visitId}` operation this fix targets.
  - Lost h003, the `BindingErrorsResponse(Integer,Integer)` constructor, which fell out of the top ten.
  - h002 dropped in rank; h010 and h011 remain misses.
  - By type: `find_code` MRR went from 0.564 to 0.605; `exact_name` is unchanged.
- **`ast-hybrid-symbols`, the default keyword gate:** identical question by question on both sets.
- **Latency:** p50 changed by −9 to +5 ms across the hybrid runs, which is within run-to-run noise. No performance cost was measured.

The development baseline was refreshed under the current parser policy (registry 25 after milestone 2), so it differs from the R3 figures. Vector search now finds all 30 development targets, and unconditional hybrid finds 27.

### Decision

- **Fix kept.** The functional checks pass. Against the original `ast-hybrid`, the candidate keeps Recall@10 (0.900 = 0.900 on both sets) and keeps or improves MRR (development +0.000, held-out +0.021).
- **The gain is small and comes from one artifact.** One held-out question gained and one was lost, so this does not show a general ranking improvement.
- **M2 strict gate: still open.** Unconditional `ast-hybrid` Recall@10 (0.900) does not exceed `ast-vector` (1.000) on the development set. Independently, on the held-out set it is also below both `ast-vector` and `ast-hybrid-symbols`. No default changed.

### Local Ollama worker record

All four proposals came from `qwen2.5-coder:14b`. Tasks, proposals and envelopes are under ignored `.build/parser-plan/m4/`.

| Task | Outcome |
| --- | --- |
| `fusion-tests` 1 | Rejected. The fixture and tests were `async def` (there is no async plugin), every `search_code` call left out the required `groups`, the `search_db` fixture was never imported, and it added an unused import. |
| `fusion-tests` 2 | **Accepted**. Same contract plus the defect list. The orchestrator removed the unused import again, made the distinct-path test require both citations rather than either one, and ran `ruff format`. |
| `fusion-sql` 1 | **Accepted**. It returned the edited SQL excerpt with exactly the seven requested changes and nothing else. The orchestrator rewrapped three SQL lines over 100 characters; whitespace only. |
| summary test (extra) | **Accepted** unchanged. Added because the plan's functional check names summary resolution. It requires a single result, which is stricter than the contract asked for. |

### Limits and next steps

- The parser improvement plan is now complete. Its "later work" remains open: one predeclared lexical weight tested on a fresh independent sample, then intent routing and broader language coverage.
- The held-out set has now been used once to decide this candidate. A future ranking change should be judged on a fresh sample, or with this set used under the same score-once rule.
- No parser or publication-policy file changed, so the indexes need no re-sync. Long-running processes such as `kb serve` or `kb watch` pick up the new SQL only after a restart or an image rebuild.
- Deployed December 17, 2026: branch `parser-graph-refresh` pushed to `origin`. `docker compose --profile app up -d --build --wait` built image `sha256:52d975b5…1ad4`, ran `kb-migrate` (exit 0) and restarted `kb-watch` (0 restarts since). The installed `kb.retrieve.hybrid` contains the per-artifact `fused` CTE; `kb doctor --json` reports **10/10**; a container `kb search 'update a visit' --mode hybrid` returns `api:PUT /visits/{visitId}` once, at rank 1.

## Parser plan milestone 5: one predeclared keyword weight (December 17, 2026)

Completed [milestone 5 of the parser improvement plan](parser-improvement-plan.md#5-test-one-predeclared-keyword-weight), the plan's first item of later work. One keyword weight, **w = 0.5**, was tested in an opt-in evaluation variant on a new, independently written 30-question sample. The weight and decision rule were committed (`49103de`) before the sample existed and before any weighted run. The sample was committed (`ad04ad6`) before any variant scored it, and the code (`5c6c140`) before any measurement.

**Result:** the strict gate stays open. Vector search found all 30 fresh targets, so no hybrid variant could beat it on recall. The weighted variant beat unconditional hybrid on all three sets without losing a question, so it stays as an opt-in variant. No default changed.

### What changed

- **`src/kb/config.py`**: `search.keyword_weight` (float, default **1.0**, must be above 0 and at most 1).
- **`src/kb/retrieve/hybrid.py`**: in the `fused` CTE the keyword channel's term becomes `w/(rrf_k + r)`; the vector term stays `1/(rrf_k + r)`. The weight is a bound parameter cast to `numeric`, so at the default the score arithmetic is exactly what it was. It applies only in hybrid mode; keyword-only mode keeps `1/(rrf_k + r)`. Ranks, the displayed-part choice, filters and access checks are unchanged.
- **`src/kb/evaluation/run.py`**: opt-in variant `ast-hybrid-weighted` (keyword gate `always`, weight `WEIGHTED_KEYWORD = 0.5`). Every other variant pins the weight to 1.0, so a configured weight cannot change what they measure. `BASE_VARIANTS` and the `--check` gate are unchanged.
- **`tests/integration/test_keyword_weight.py`** (new, 10 tests): a merged hit scores `1.5/(rrf_k + 1)`; a keyword-only hit scores half its keyword-mode score and ranks below the vector-found artifact; keyword mode ignores the weight; the default keeps `2/(rrf_k + 1)`; an unrelated group sees nothing; 0, −0.5 and 1.5 are rejected; the variant stores weight 0.5 and gate `always` without changing its input; `ast-hybrid` stores 1.0 even when the configuration says 0.5.
- **`eval/fresh/questions.yaml`** and **`eval/fresh/corpus-lock.yaml`** (new): the fresh sample with its own lock, so the development and held-out files are untouched.

### Fresh sample

- **Make-up:** 15 `find_code` and 15 `exact_name`, ids `f001`–`f030`. 20 on `petclinic-rest` at `a4cb2c8`, 5 on `petclinic-angular` at `9dad461` and 5 on `terraform-aws-vpc` at `b3abd6d`. Targets include Java methods, a class annotation, a table, a configuration key, a readme section, an API operation, Angular service methods and Terraform resources.
- **Authoring.** The orchestrator had seen per-question results for the existing sets, so a separate subagent wrote the questions from the pinned source exports and index key lists only. It had no search, database, model or report access, and avoided all 64 earlier targets and 60 earlier questions.
- **Independent review.** A second read-only subagent with the same limits checked every label: 29 OK, 1 FIX, 0 DROP.
- **Fixes before freezing:**
  - f008 claimed visits are cascade-deleted with their pet, but only the H2 schema cascades. It was reworded to "references its pet through a required foreign key", which holds in all four dialects (checked).
  - f015 asked for the Spring Data twin of q020's exact method and signature. It was replaced by a target picked by a fixed rule (the first non-test Java method, in key order, whose name is unique and whose class no question uses): `Person#getFirstName()`.
  - f023 was reworded for accuracy.
- **Checks:** `validate_split(golden + heldout, fresh, lock)` passes for all 90 questions. `load_questions` sees every target under `public` at the locked commits for all three sets (`.build/parser-plan/lw/freeze.log`).
- **Caveat:** both subagents are cloud agents, not people. Labeling is the orchestrator's validation role, not implementation, and this record makes that explicit.

### Frozen hashes

```text
75e2caaf08a2aff98ff255594ab7bd9daa2b93cd2651ed1fa72f09993075bbe1  eval/fresh/questions.yaml
3f60ab865eafa67e1d052ac52106d1fb06270d1cb1f1c69d8c20ff53405db8e0  eval/fresh/corpus-lock.yaml
5e80f04e5c6b53bc8992b9cd23bbbb17170f5c5a70ea3a9ab5c91f559a4cc03a  eval/golden.yaml (unchanged)
51dbcb556f47f8a9f70895eb11b85d615857f403df2ad6ed4de197337d524b21  eval/heldout.yaml (unchanged)
1824e6fb6606f42530c4a53dd5de71fdbbf2f97df3311f59157c3b85a05f9c3c  eval/corpus-lock.yaml (unchanged)
```

### Evidence

- Before: the 10 new tests fail with `"Search" object has no field "keyword_weight"` (`.build/parser-plan/lw/before.log`). After: focused set (weight, fusion, hybrid, evaluation, config) **56 passed** (`after.log`).
- Full suite: `KB_TEST_DB_URL=postgresql://kb:kb@127.0.0.1:15432/kb_test bash scripts/test-wsl.sh` → **646 passed in 442.66 s** (636 plus the 10 new tests). `ruff check`, `ruff format --check` (161 files) and `git diff --check`: clean (`full-suite.log`).
- Measurement: `.build/parser-plan/lw/measure.sh`, all at commit `5c6c140` with `hybrid.py` SHA-256 `406adaa2…` (`measure.log`). Each run happened once. The petclinic-rest index is `6496c933` (as in milestone 4); the fresh runs cover three repositories, index `8820693c`.

| Set | Variant (run) | Recall@10 | MRR@10 | p50 / p95 ms |
| --- | --- | ---: | ---: | ---: |
| Fresh | `baseline-fixed` (116) | 0.600 | 0.506 | 42 / 85 |
| Fresh | `ast-vector` (117) | **1.000** | 0.856 | 266 / 318 |
| Fresh | `ast-hybrid` (118) | 0.933 | 0.814 | 306 / 375 |
| Fresh | `ast-hybrid-symbols` (119) | **1.000** | **0.881** | 314 / 384 |
| Fresh | `ast-hybrid-weighted` (120) | 0.967 | 0.841 | 298 / 337 |
| Development | `ast-hybrid-weighted` (114) | 0.933 | 0.729 | 308 / 341 |
| Held-out | `ast-hybrid-weighted` (115) | 0.933 | 0.812 | 308 / 356 |

For comparison, unconditional `ast-hybrid` scored 0.900 / 0.711 on development (run 104) and 0.900 / 0.776 on held-out (run 112), and `ast-vector` 1.000 on both.

`kb eval-compare`, weighted against unconditional hybrid (`compare.log`). The development and held-out pairs come from different code commits on the same index; at the default weight the scoring is unchanged by construction.

| Set | Gained | Lost | Rank improved | Rank regressed | Still missed |
| --- | --- | --- | --- | --- | --- |
| Fresh | f006 | none | f010, f022, f026 | f014 | f027 |
| Development | q006 | none | q002, q005, q008, q010, q011, q015 | q025 | q001, q007 |
| Held-out | h011 | none | h002, h005, h012 | none | h003, h010 |

All gains are `find_code` questions; `exact_name` recall stays at 1.000 on every set. Against `ast-vector` on the fresh set, the weighted variant lost f027 (the Terraform Elastic IP question, which unconditional hybrid also misses), improved four ranks and regressed three.

### Decision (rule fixed in `49103de`)

- **Strict gate: open.** Fresh Recall@10 0.967 does not exceed `ast-vector`'s 1.000. Because `ast-vector` found all 30 fresh targets, the rule records this as the sample being unable to show a recall gain, not as the weight failing.
- **Opt-in variant: kept.** On the fresh sample its Recall@10 (0.967 ≥ 0.933) and MRR (0.841 ≥ 0.814) are both at least those of `ast-hybrid`. The development and held-out sets point the same way.
- **Defaults: unchanged,** and no recommendation to change them. The recommendation condition needed the strict gate. Also, `ast-hybrid-symbols`, the current hybrid default, scored higher on the fresh sample (1.000 / 0.881).

### Local Ollama worker record

Tasks and proposals are under ignored `.build/parser-plan/` (`weight-*-<id>/` and `lw/`).

| Task | Model | Outcome |
| --- | --- | --- |
| `weight-tests` 1 | `qwen2.5-coder:14b` | Rejected. The docstring lost its quotes, there was an invalid `in … and not in …` assert, the keyword-only hit was expected to rank first, list lengths were assumed, and `golden={}` was passed. |
| `weight-tests` 2 | `qwen2.5-coder:14b` | Rejected. The docstring was still unterminated and the last test still passed `golden={}`. |
| `weight-tests` 3 | `qwen3.6:27b-coding` | **Accepted**. Only `ruff format` changed it. |
| `weight-sql` 1 | `qwen2.5-coder:14b` | Rejected. It changed only `config.py`. |
| `weight-sql` 2 | `qwen2.5-coder:14b` | Rejected. It had no change to the sum, no `kw` parameter and a duplicated `SELECT`. |
| `weight-sql` 3 | `qwen3.6:27b-coding` | **Accepted**. The content was correct; hunk line numbers were wrong, so it was applied by content. The orchestrator added the `::numeric` cast and wrapped one line. |
| `weight-variant` 1 | `qwen2.5-coder:14b` | Rejected. It showed the new constant as context and put the branch inside the per-question loop with a dangling `else`. |
| `weight-variant` 2 | `qwen2.5-coder:14b` | **Accepted** with a diff repair. One added line was marked as context and the indentation was flattened; the logic matched the contract. |

### Limits and next steps

- The fresh sample has now been scored once and is no longer fresh for a later ranking change.
- Vector search reached the recall ceiling on every set so far, so these samples cannot show a hybrid recall gain. A harder or larger sample, written the same way, would be needed to test the strict gate meaningfully.
- No parser or publication policy changed, so no re-sync is needed. At the default weight the new setting behaves identically.
- Deployed December 17, 2026: PR #2 merged into `main` as `043daae`. `docker compose --profile app up -d --build --wait` built image `sha256:3a5594c1…6704`, ran `kb-migrate` (exit 0) and restarted `kb-watch` (0 restarts since). Inside the container `Search().keyword_weight` is 1.0, `ast-hybrid-weighted` is listed in `VARIANTS` and `WEIGHTED_KEYWORD` is 0.5; `kb doctor --json` reports **10/10**; `kb search 'update a visit' --mode hybrid` returns `api:PUT /visits/{visitId}` at rank 1 with the same score (0.0164) as before the rebuild.
- **Next:** the plan's remaining later work, intent routing (deferred until this effect was measured) and language coverage counts. Each needs the user's go-ahead.
