# Learnings and steps so far (M0 through M7)

This file is for whoever continues the build, whether a person or an agent. `docs/build-status.md` holds the detailed evidence and commands; this file distills what the work taught us, so the next milestones avoid repeating mistakes. Last updated November 13, 2026. For a reconstruction without importing this repository, use `docs/workplace-rebuild-guide.md` and its generated Word deliverable.

## Steps taken

| Milestone | Outcome | Key evidence |
| --- | --- | --- |
| M0 Environment | Complete | Postgres 17.10 + pgvector 0.8.2 in Docker, migrations with RLS, `kb doctor` 10/10 against real Qwen models |
| M1 Java end to end | Complete | petclinic-rest at pinned `a4cb2c8`: 109 files, 648 chunks; re-ingest embeds 0; a planted secret is redacted before embedding |
| M2 Hybrid search + eval | Implemented, strict gate **unmet** | Unconditional RRF loses to vector-only; the exact-symbol-gated hybrid reaches MRR 0.917 at recall 1.0 |
| M3 Incremental sync | Complete | A one-method change embeds one chunk; whitespace-only edits embed 0; renames, force pushes and crash recovery are covered |
| M4 Summaries, reranker, re-embed | Implemented; both features rejected by measurement | Summaries cost 0.006 MRR; the CPU reranker lowered MRR at about 24 s median latency |
| M5 Chunkers, links, impact | Complete | `kb impact 'table:PUBLIC.OWNERS'` reaches the entity, repository, controller, API operation and Angular service across two repos |
| M6 MCP | Implemented and live-validated | Six read-only tools; trusted server groups; exact tool citations and semantic answer checks |
| M7 Vendor and context | Implemented and tested; human review remains pending | Ranked v2-only vendor retrieval; context draft generation; verification and content-based staleness tests; live draft branch remains unmerged |

The initial retrieval figures above are historical. The November 13 frozen rerun measured vector Recall@10 0.9667 / MRR 0.8083, unconditional hybrid 0.9000 / 0.7097, and symbol-gated hybrid 0.9667 / 0.8444. The strict gate is still open. Do not use the earlier perfect-recall figures as the current multi-format corpus result.

The M5 session (Claude Code orchestrator) took these steps:

1. Recovered the unrecorded M5 work Codex left behind and ran the suite as a baseline (292 passed).
2. Inspected the real Angular and REST repositories before writing code, which revealed generated `*Api` controllers, `environment` imports and different parameter names.
3. Wrote fixtures and failing tests first, then implemented:
   - TypeScript import and constant resolution
   - Generated-contract `exposes` and server `route_alias` links
   - Route-shape identity and dependents-directed impact
   - Deduplicated, never-silently-truncated results
   - Goldens for four chunkers
4. Re-ingested petclinic-rest (340 new embeddings, 759 reused) and added petclinic-angular. Validated acceptance live: 30 of 30 client links resolve to real operations.
5. Re-ran the golden evaluation, found a cross-type retrieval regression, and fixed one cause (split parts counted separately). The rest is recorded as an open decision.
6. Initialized git with LF pinned and gitleaks-scanned the staged content. Pushed to the private repository `FerozeKuraishi/code-parser-rag-pipeline`.

## Environment and tooling

- **The workstation differs from the spec.** WSL is Ubuntu 22.04 on NAT networking, and port 5432 is already taken. The project database is reached through `scripts/wsl-loopback.py` on ports 15432 (Postgres) and 11434 (Ollama), and that bridge must be running.
- **Keep runtime state on the Linux filesystem.** Running the venv, data and gitleaks from `/mnt/e` caused cold-start timeouts and slow imports.
- **Watch shell quoting across Windows and WSL.** PowerShell expands `$(...)` inside double quotes, and Git Bash rewrites `/mnt/...` paths unless `MSYS_NO_PATHCONV=1` is set. Put multi-step WSL commands in a script file.
- **Quote paths; the spec's filename contains spaces.** An unquoted `$files` in a cleanup command word-split the paths and left 212 tracked files deleted from the working copy. Restoring them from the just-pushed commit lost nothing. Use `git ls-files -z | xargs -0`, and verify a problem exists before running any destructive fix.
- **Git Bash `grep` gives false CRLF positives.** A pattern of a lone carriage return (`$'\r'`) matched every file. Check line endings by bytes, for example with Python: `b'\r\n' in data`.
- **Pin line endings.** Windows git has `core.autocrlf=true`, which would break the WSL shell scripts and golden fixtures. `.gitattributes` pins LF.
- **When the model is slow, check for stale processes first.** In M4 a stuck worker held 3 GB of RAM and starved Ollama; the network bridge was not at fault.
- **Credentials expire.** The GitHub CLI login lapsed once; check `gh auth status` before planning a push.

## Local workers

- **Early broad local drafts needed heavy correction or outright rejection.** That covered gpt-oss 20B, Granite 3B and 8B, and qwen2.5-coder 14B. Failures included invalid validators, wrong API shapes, assumed-success checks, syntax errors and wrong AST node assumptions. An early Qwen 27B configuration failed CUDA initialization. Later R1/R2 work accepted narrowly scoped helpers after independent checks; see the revision section below.
- **What works:** a narrow contract for pure functions, the contract tests pasted into the prompt, grammar or API facts verified by probing before review, and acceptance only on independently run tests. A model's self-report is never evidence.
- **Retain rejected proposals as dated evidence.** In M5/M6, both contract-driven `qwen2.5-coder:14b` drafts (`ts_scope.py` and `symbols.py`) failed to compile and were rejected. That historical result does not describe the later narrow-helper successes. Model choice, task size and executable repair feedback all matter.
- **Local models work well as MCP agents.** `gpt-oss:20b` with Ollama tool calling answered the golden questions through the kb MCP tools with exact, tool-sourced citations. It needed 2–5 minutes per question, against about 20 s for a cloud agent.
- **Prefer local agents for acceptance runs.** Use cloud agents only as a cross-check, and label them as cloud in the record.
- **Keep the record honest.** Store transcripts under ignored `.build/agents/`, and record each rejection and any substitution in the build status. Never substitute silently.

## Retrieval quality

- **Measure before changing defaults, and do not tune on the development set.**
  - Unconditional RRF hurt rank quality.
  - An exact-symbol gate helped.
  - Summaries and the CPU reranker did not earn their cost.
- **Adding source types changes the evaluation.** After M5 indexed API, config and documentation chunks, Recall@10 fell from 1.000 to 0.967 because those chunks outrank the Java answers. A golden set labeled for one corpus scope must be revisited when the scope grows.
- **Search returns artifacts, not chunk parts.** One OpenAPI operation was stored as 11 parts and flooded the top 10. Collapse by `(repo, path, nkey)`.

## Graph and impact

- **Impact means dependents.** An undirected walk from a hub entity (`Owner`) spreads into everything it touches and exceeded 500 nodes by depth 4. Follow each relationship against its dependency arrow; only `configures`, `exposes`, `produces` and `schema_of` flow forward.
- **Never truncate silently.** A fixed cap of 200 hid the depth-6 Angular result while appearing successful.
- **Real code differs from tidy fixtures.**
  - Controllers implement openapi-generator interfaces without mapping annotations.
  - Angular builds URLs from imported `environment` constants.
  - Client parameter names differ from the contract (`typeId` vs `{petTypeId}`); OpenAPI defines such paths as identical.
  - A fixture tag (`owner`) differed from the real tag (`owners`).

  Inspect the real corpus before writing fixtures.
- **A wrong link is worse than a missing one.** Resolve only provable constants. Treat mutated `let` values, computed values, spread objects, shadowed names and imports that escape the repository as unknown.
- **Cross-file links need dependencies.** A contract edit must re-derive an unchanged controller's edges, and an `environment.ts` edit must re-derive its service's edges. Both are tested, with zero re-embeddings.

## Sync, hashing and publication

- Embedding hashes exclude commit IDs, line numbers and `chunker_version`. Version bumps therefore show up as visible diffs without forcing re-embedding.
- A publication marker binds chunks to the scanner, parser code and policy. Any parser code change forces a full re-parse, while vectors are still reused.
- Claim queue jobs before model work, and hold advisory locks for repository ownership. Never hold a write transaction during inference.

## M7: vendor docs and business context

- **Derive state, don't store it.** Taking a context item's `verified` or `stale` status from the file, or keeping it in an upserted column, would erase staleness on any re-parse. Computing it from citation hashes on every publish keeps it correct.
- **Measure staleness by content, not commits.** A cite whose commit moved but whose content did not change is still valid. `--restale` first reported such cites, until a test caught it.
- **Treat edges as public.** `kb_edge` has no ACL, so data derived from edges, such as pinned versions and network paths, may only be returned alongside a visible chunk.
- **Bound model input by the audience of the output.** Drafting evidence is read with the context repo's groups, so an LLM pack cannot launder restricted code into wider-readable rules.
- **Split oversized groups by structure, not by sort order.** Splitting by sorted key separated API operations from their controllers; ordering by owning class keeps related evidence together.
- **Keep the human review gate.** Local drafts were fast (69 s for 18 rules) and fully cited, but still over-claimed with high confidence. Never merge model output on someone's behalf.
- **Watch for stdout from libraries.** PyMuPDF `print()`s advisories, which would corrupt `--json` and MCP output. Capture them and assert stdout is empty in a test.
- **Avoid escape sequences in shell heredocs on this setup.** Twice, `\n` and `\0` reached the file as raw control bytes. Write such code with the editor tool, or build it with `chr()`.

## Process

- **A low parse-exception rate can conceal missing units.** Oracle SQLPlus preambles and SQLGlot generic-command fallbacks produced apparently successful files with missing CREATE TABLE bodies. Check whole declarations and original citation lines, and reject unsupported DDL explicitly. `GENERATED BY DEFAULT AS IDENTITY` is SQL syntax, not a generated-file banner.
- **Bind-mount Git trust needs the path Git actually uses.** `rev-parse` trusted the worktree while cloning still rejected its `.git` path. Trust only the two configured mount paths and their `.git` directories.
- **Avoid PowerShell provider metadata in model input.** `Get-Content -Raw` can carry metadata into deep `ConvertTo-Json` traversal. `File.ReadAllText` yields a plain task string.
- **Citation provenance is only one acceptance condition.** The local vendor agent cited a real adapter but missed the remote API error codes. Read the pinned vendor docs and assess the answer's substance too.
- **Refresh publication policy before evaluation.** A manifest or parser edit invalidates every repo's marker; unchanged chunks still reuse vectors on reparse. Never edit the marker to bypass the check.

- **Check before "fixing."** An apparent DDL citation bug (an index on "line 13") was a misread fixture; the citation was correct.
- **Check the current major version of every SDK before building on old research.** `mcp` moved from 1.x to 2.x: `FastMCP` became `MCPServer`, and the 1.x import now raises an error.
- **Derive counts from the source instead of hard-coding them.** Two database tests hard-coded the number of migrations and broke when `003` was added.
- **Re-run the evaluation after any corpus change.** The M5 regression was caught only because the evaluation was re-run.
- **Record measured failures openly.** The M2 strict gate and the post-M5 regression are documented, not hidden by changing defaults.

## Reconstruction and handoff on November 13

- **Separate a reconstruction guide from a checkout runbook.** Commands that invoke personal helper scripts cannot rebuild an empty workplace repository. The new guide specifies the behavior, dependency inputs, data contracts, tests, milestone order, and agent prompts to author independently, with commands clearly marked as available only after the new implementation exists.
- **Keep measured history separate from current evidence.** Initial Java-only counts, broader-corpus counts, unit tests, full integration tests, and quality-gate results answer different questions. A 317-test unit pass is not a replacement for the complete 392-test suite or the retrieval acceptance gate.
- **Service startup is part of reproducibility.** Docker was initially stopped. Postgres needed recovery after an unclean shutdown. The first full-suite attempt had 75 connection setup errors because the WSL bridge was absent. Start the bridge in a persistent foreground session, check its listening ports, and require successful doctor probes before retrying integration tests. A background launch that exits without a persistent listener is not evidence of readiness.
- **Retain negative quality evidence.** Fresh evaluation runs 61 through 64 reproduced the strict gate failure. Vector and symbol-gated retrieval miss q001; unconditional hybrid also misses q006 and q007. The extra format candidates compete with Java answers. No labels, defaults, gate thresholds, or corpus scope were changed to turn that result into a pass.
- **Use local review selectively.** A bounded `qwen2.5-coder:14b` handoff review ran through the existing local proposal harness. It returned broad milestone summaries and vague negative tests; its suggestion to treat disabled summaries/reranking as incomplete processing contradicted the measured retention decision. The proposal was not applied. The orchestrator authored and checked the guide against repository evidence. This was local review, not delegated implementation or independent acceptance testing.
- **Validate the deliverable itself.** The Word guide is generated from tracked Markdown, contains no pipeline implementation source or personal credentials, and remains gitignored. On this Windows runtime the packaged renderer lacked LibreOffice; Microsoft Word exported the document to PDF, then the packaged `render_docx.py` rasterizer produced page PNGs for inspection. Visual review caught a default title border and continued list numbering; both were corrected in the builder.
- **Human review remains a separate boundary.** The existing owners context branch is still unmerged. Automated verification/staleness tests and live generation do not replace a person's review of each business claim. The workplace guide retains that distinction.

The next product milestone is M2 quality closure with independently labeled held-out questions, followed by broader parser coverage and human review of the context pack. The email handoff does not claim these are already complete. See the latest `docs/build-status.md` section for final commands and evidence.

After restoring service readiness, the November 13 full rerun passed **392 tests in 308.61 seconds**, including all 75 database integration cases. Both runtime doctors passed 10/10; the official Docker MCP check and the 388-result depth-6 impact check passed. Ruff lint, formatting, and Git whitespace checks passed. The separate retrieval gate still exited 1 as recorded above.

## New public codebase demonstration

The Docker pipeline indexed the public Spring Petclinic application at `500158f7`, separately from the REST/Angular corpora: 94 parser attempts without exceptions, 831 chunks and vectors, 612 links. First worker execution took 34.761 s; full re-ingestion reused all vectors in 3.303 s; unchanged sync parsed no files and generated no vectors. Detailed commands and measurements are in `docs/public-codebase-demo.md`.

- **Measure execution, not submission.** The watcher claimed the repo before the interactive CLI. A 1.129-second CLI response meant job 44 was queued; the actual first publication was watcher job 43. Read job state and worker timestamps before reporting success or throughput.
- **A source-type filter can matter more than another ranking stage.** The 536 config chunks include multilingual messages. Two translation strings outranked `PetValidator.validate` in an unfiltered vector query; the existing code filter moved the method to first. Five-question Hit@5 improved from 4/5 to 5/5, but this tiny demonstration does not establish general quality or satisfy M2.
- **Class relevance must be exact when the question asks about annotations.** An initial smoke matcher used a class-key prefix and incorrectly counted getters as answers. Independent review corrected that matcher and rescored stored results. The `Visit` class appears at rank 4 with the code filter and outside the unfiltered top five. Do not claim that a same-class accessor proves a validation annotation.
- **Distinguish graph references from indexed contracts.** The new graph has 268 endpoint keys but only 251 with source chunks; 17 inferred API routes lack OpenAPI operation chunks. Count them transparently instead of calling every endpoint a fully documented artifact.
- **No exceptions does not mean every file emits a supported unit.** Ten matched files emitted no chunks: package-info Java, SQL data/user scripts and an empty properties file. The generated scanner manifest also appears among decoded candidates but is unmatched. Keep those counts separate from source-file coverage.
- **Docker metrics differ from WSL bridge timings.** Warm code-filtered vector queries had a 33.99 ms median across five examples using Docker networking. This is not a controlled comparison with historical bridge-inclusive evaluation times.

## Private Recall compatibility audit

- **Select a corpus by language support before embedding it.** Recall's server has 20 production Python modules and 22 Python test files; its Android project has 18 Kotlin files and three Gradle Kotlin scripts. Neither language has a pipeline chunker. The current registry emits 211 partial server documentation/config/template chunks and 17 Android doc/config chunks, while missing the core implementations. Two oversized server HTML templates would also stop a full ingestion.
- **Separate an inventory parser from production chunker support.** A local standard-library AST probe can count 171 production Python functions/methods and 38 module imports, but it does not provide the pipeline's required stable keys, citations, content hashing, structural token limits, publication or access controls. Do not call that language integration complete.
- **Respect private-project boundaries during compatibility checks.** The Recall audit used local committed snapshots and scanning, emitted only aggregate metadata, deleted its temporary snapshots, left both source checkouts clean, and made no changes to Recall services or its podcast database. Private source was not added to the shared public index. See `docs/recall-compatibility.md` for the full coverage record and next milestone.

## Implemented language extensions on November 14

The earlier audit describes the registry before these extensions. Python, Kotlin and JavaScript now have explicit adapters; both oversized Recall HTML failures are resolved. The shared engine and the language adapters are separate responsibilities.

- **A grammar is an input, not a pipeline integration.** The installed bundle already contained the missing languages. Registration, identities, citations, hashing, budgets, ACLs and graph contracts were the missing work. A cAST-style engine shares the split/merge logic, while declaration and call resolution stay language-specific.
- **Whitespace is not always formatting.** Python indentation can move a statement out of a branch, and a JavaScript newline can change automatic semicolon insertion. Tests must compare syntax structure as well as literal values; generic whitespace removal would reuse the wrong embedding.
- **Preserve gaps and count context.** Adjacent AST children omit comments, punctuation and whitespace. Partition the original byte range so reassembly is exact, and count headers and repeated signatures in the hard budget. An oversized terminal node must remain an explicit failure.
- **Keep class outlines independent of method bodies.** Real Postgres tests show exactly one new embedding for one ordinary Python, Kotlin or JavaScript method edit. Full re-ingestion and formatting-only Python changes reuse vectors; a model failure preserves the prior generation.
- **Unknown bindings are a reason to omit links.** Tests caught shadowed imports, enclosing writes, wildcard imports, ambiguous modules and unregistered Blueprint paths. Kotlin and JavaScript containment is useful, but it does not establish resolved call/API graphs or runtime behavior.
- **Parse embedded SQL with an explicit dialect and mapping.** Static SQLite literals yield database declarations with Python citations. Dynamic SQL and strings whose escapes prevent a direct source mapping stay code-only. The local audit extracted 13 table statements and reported two virtual-table statements plus one other CREATE statement as unsupported. Lexical declaration keys avoid inventing a live database identity.
- **Review worker proposals independently.** Local Qwen's bounded helper ignored merge budgets and accepted gaps. Both defects were independently reproduced before the draft was rejected and corrected. Its transcript remains ignored evidence; no cloud worker replaced it silently.
- **Protect authored fixtures from automatic cleanup.** A broad lint autofix removed the deliberately unused sqlite3 import used as a dialect signal. The SQL tests caught the resulting coverage loss; the fixture now uses a realistic sqlite3.Connection annotation. Do not autoformat parser fixtures as though they were implementation code.
- **Refresh the installed package.** A bind-mounted source directory does not replace the package in Docker's virtual environment. Rebuild the image, restart the existing watcher and verify installed registry dispatch and source policy. Parser-policy changes require re-parsing, while unchanged hashes still reuse vectors.

Final local compatibility evidence is `.build/validation/recall-implemented-audit.json`: 790 server and 341 Android candidate chunks, all 1131 unique within their repositories, all original citation ranges valid, all private groups propagated, and maximum embedding texts of 1354/727 tokens. No private source was embedded or registered in the shared index. The guide contains a step-by-step independent reconstruction chapter. M2 quality closure, unsupported SQLite forms and richer Kotlin/JavaScript links remain explicit limits.

Final review caught a cross-file exclusion bug after the first 450-test pass: generated Python was correctly excluded at dispatch but still parsed while building link metadata. An authored invalid generated file reproduced the failure; the resolver now applies the same exclusion rule. The final full rerun passed **451 tests in 355.81 seconds** (373 unit, 78 database). Docker and WSL each passed 10/10 doctor checks. All five Docker and six WSL public policy markers are current; the WSL reparse reused 1279 vectors with zero new embeddings. The email-ready PDF is visually verified; Word export approval timed out, so its regenerated Word counterpart remains unverified.

## Revision R1/R2: binding precision and paired evaluation (November 14)

- **Every binding form is a binding.** Lambda parameters, `except ... as`, `match` captures, walrus targets, comprehension targets, conditional re-imports and `global` rebinding elsewhere all shadow an import. The resolver now follows Python's scope chain: class bodies are invisible to their methods, decorators and defaults are evaluated in the enclosing scope, and a module name is trusted only when it has exactly one binding. Anything else produces no link.
- **A receiver is proven only by an ordinary method.** `self.method()` links only from an undecorated method whose first parameter is `self`, to a class that binds `method` exactly once with `def`, and only when nothing in the module assigns that attribute. `@staticmethod`, `@classmethod`, rebinding `self` and class-level shadowing all omit the link.
- **Record where an import could be, not just where it is.** Dependency tracking previously stopped at the first existing package, so adding `pkg/helpers.py` beside an existing `pkg/__init__.py` never re-derived the unchanged caller. Every dotted prefix now records four candidates (root and `src/`, module and package). An ambiguous longest match never falls back to its parent package, and an ambiguous module contributes no symbols. Real Postgres sync tests prove the add/remove/ambiguity cycle re-derives links with zero re-embedding.
- **Route registration must be certain at import time.** Only direct module-level functions, decorated by an application assigned once from an absolute `flask` import, produce `exposes` links. `**kwargs`, extra positional rules, unknown methods and `methods=` on verb shortcuts are rejected rather than partially interpreted.
- **Narrow tasks made local workers useful.** A single 270-line R1 rewrite from `qwen2.5-coder:14b` did not compile and fixed one of four defects. Split into three ~40-line pure helpers with executable examples, the same model produced an accepted candidate-path helper first time and an accepted scope helper after one concrete repair round. The route helper failed twice on 14B (a corrupted regular expression both times) and passed on `qwen3.6:27b-coding` in 161 s. For R2, the 27B model drafted the full test module and the implementation. The implementation failed every test at first because of a misnamed helper; after a one-word rename it passed 62 of 63. Concrete failing-check feedback works better than restating the contract.
- **Check the checker.** The first helper harness counted a `None` return as a pass, which hid two route failures. Only an explicit `True` now passes, and every acceptance decision was re-run under the corrected harness.
- **Paired comparison shows what aggregates hide.** On the frozen gate runs, the symbol gate's +0.036 MRR came entirely from three `exact_name` rank improvements with no losses. Unconditional RRF lost q006 and q007 and regressed six `find_code` ranks while improving four. Reports from earlier index generations are refused, and output never contains hits, source or configuration. This is diagnosis only; it does not close M2.
- **Parser fixtures are data.** Ruff now excludes `tests/fixtures`, because fixture layout feeds golden citations and hashes.

## Portable workplace guide refresh on November 14

- **Organize a rebuild guide around contracts and decisions.** The workplace guide now consolidates M0–M7, language extensions and R1/R2 into 21 sections. Its worksheet captures runtime layout, storage, credentials by reference, source policy, model identity, evaluation and review ownership without personal paths or private project names.
- **Update both completed work and newly discovered limits.** Python binding fixes and paired diagnostics are complete. Evaluation commit pinning is still unimplemented; restore the frozen corpus through enforced pins before pursuing held-out ranking work. Earlier 392/451-test runs are labeled historical; 568 is the latest recorded full suite, not a new documentation-task test run.
- **Do not invent a delivery timeline from a model review.** A bounded local `qwen2.5-coder:14b` outline review returned reminders but mostly repeated supplied facts. Suggestions to supply dates or imply optional features would later be enabled were not adopted. The orchestrator checked the guide against actual code, regression logs and the revision record.
- **Verify the current export and retire stale pointers.** The current handoff is tracked Markdown plus a 29-page PDF. Every source block was found in the PDF, portable-content and page-bound checks passed, and all rendered pages were reviewed. The runbook now points to those outputs instead of an older Word export. Generated documents, page images and review evidence remain ignored.

## Revision R3: enforced commit pins, pre-RRF deduplication and cloud-ready cache order (November 27)

- **Pin evaluation corpora in the database, not by hoping upstream stands still.** Adding `kb_repo.pinned_sha` let `kb reconcile` roll `petclinic-rest` back from `0515ec8` to `a4cb2c8` using the existing non-ancestor blob reconciliation path, reusing all 1,105 vectors with zero new embeddings and restoring runnable `kb eval`.
- **Collapse split parts inside each candidate list before RRF.** Deduplicating `(repo, path, nkey)` only after RRF allowed multi-part OpenAPI operations to occupy multiple rank slots inside the top-`k` vector and lexical lists. Collapsing with `4x` headroom inside both CTEs keeps RRF rank slots distinct per artifact.
- **Query Postgres by `(embed_model, content_hash)` before touching object-store cache files.** A single bulk SQL lookup reuses vectors across branches and repositories with zero per-chunk filesystem/S3 reads on warm runs, while preserving filesystem stage cache fallback for interrupted ingests.
- **Reset the WSL loopback bridge cleanly after process interruptions.** After a harness restart left a half-closed bridge listener, socket probes briefly succeeded and then dropped mid-suite; terminating stale bridge processes and verifying an actual `psycopg` connection before pytest eliminated setup errors.

## Parser plan milestone 1: graph refresh during sync (December 16)

- **Links belong to the file that owns them, but depend on other files.** Edges are replaced by owner path, so an unchanged caller or guide kept stale links when only the target file changed. Selecting extra owners by a key fingerprint (Java/config `(source_type, artifact_kind, nkey)`) and an exact mention check keeps body-only edits free while making add, delete and overload cycles match a clean ingest.
- **Prove equivalence on a real repository, offline.** Removing the most-called Java file in pinned Petclinic would have left 201 stale edges; with 17 refreshed callers the incremental edge set equalled a full re-derivation, at 0.55 s of helper time.
- **Ask small models for edited blocks, not diffs.** `qwen2.5-coder:14b` invented unified-diff context and modules, but reproduced a supplied excerpt with exactly the requested edits. A concrete rejection note (`yield` returned a generator; tests failed) fixed the helper on the next try.
- **Unique test basenames.** Without package `__init__` files, two test modules named `test_graph_refresh.py` in `unit/` and `integration/` break collection for the whole suite.

## Parser plan milestone 2: nested Java blocks (December 17)

- **Fall back only where the old path fails.** Wrapping just the existing `partition()` call keeps every previously supported method byte-identical: 218 real Petclinic files produced the same ids, lines and hashes, and the golden changed only its version field. Version bumps then cost a re-ingest with zero new embeddings.
- **Choose split points, let gaps travel.** The shared splitter glues any text between children to the next child, so making only statements into children keeps `if (...) {`, `} else {` and loop headers attached to real code without special cases.
- **A contract that is almost code gets code back.** With exact names, per-node rules and the shared splitter's semantics quoted, `qwen2.5-coder:14b` produced an accepted helper on the first attempt in 33 s. The test task still came back with a corrupted regular expression — the third time this model has damaged a regex — so check every regex in a worker proposal by eye.
- **Run a parallel prep agent for the contract, not the code.** A read-only subagent reproduced the defect, verified grammar node types and simulated the design before any worker ran, which is why every expected number in the tests task was achievable.

## Parser plan milestone 3: held-out benchmark (December 17)

- **Make every negative test fail for one reason.** The first worker draft passed an empty held-out list to almost every invalid case. Those tests would have passed against any validator that rejects empty input. Building each invalid case by changing one field of a valid row, with both lists nonempty, fixed it.
- **Try the larger local model before patching by hand.** `qwen2.5-coder:14b` failed review twice on both tasks even with a case-by-case contract. `qwen3.6:27b-coding` passed each on its first attempt with the same contract, at roughly three to five times the latency (168–205 s against 33–101 s).
- **Review labels without search results.** A read-only reviewer with only the source and the index key list found five real problems: two questions that a class outline answers equally well, one question that collided with another question's target, and inconsistent API-versus-controller targets. None of these needed a ranking to find.
- **YAML errors quote the file.** A sanitized CLI must not print `yaml.YAMLError` text, because it includes the offending line.
- **Hash the bytes Git will store.** The held-out file was first written with CRLF on Windows; `.gitattributes` stores LF, so the first recorded hash would not have matched any checkout. Normalize, rerun the checks, then hash the staged blob (`git show :eval/heldout.yaml | sha256sum`).

## Parser plan milestone 4: fusing parts of one artifact (December 17)

- **Deduplicating per channel is not enough.** Each list already kept one part per artifact, but RRF still grouped by chunk ID, so two different winning parts competed as two results. Grouping on the same key the lists deduplicate on makes each channel count once per artifact.
- **The defect was real but rare in this benchmark.** It changed nothing on the development set and one question in each direction on the held-out set. The default symbol-gated mode was unaffected, because its keyword channel rarely fires on plain-language questions.
- **Save the original next to the candidate and swap one file between runs.** Copies of `hybrid.py` with their hashes logged before each `kb eval` made the original-versus-candidate held-out runs a single scripted sequence, with nothing left to chance.
- **`wsl -- bash -lc '…'` expands `$?` and `$1` in an outer shell first.** An `echo exit=$?` reported 0 for a run that exited 1, and loop arguments arrived empty. Put anything with shell variables into a script file and run that.

## Parser plan milestone 5: one predeclared keyword weight (December 17)

- **Commit the choice before the data exists.** The weight, the sample make-up and the decision rule went into a commit before any question was written, and the sample went into another before any score. The git history alone then shows that nothing was tuned on the result.
- **A ceiling hides the effect you are testing.** Vector search found every target on all three sets. The weighted variant gained one question over unconditional hybrid on each set and lost none, but no sample of this difficulty can show hybrid beating vector on recall. Say so in the rule in advance, so the result is "open", not "failed".
- **Let a fresh agent write the questions.** The orchestrator had seen which questions hybrid missed. Handing authoring to a subagent with only source and key lists, and review to another, kept that knowledge out of the labels. The reviewer still caught a dialect-specific claim (`ON DELETE CASCADE` only in H2) and a near-copy of a development question.
- **Pick replacements by rule.** When a label had to be swapped after review, a deterministic rule chose the new target, so the orchestrator's knowledge could not leak in through the choice.
- **Keep default arithmetic identical when adding a knob.** Binding a Python float into the fused sum would have moved all scores from `numeric` to floating point. A `::numeric` cast keeps the default weight byte-for-byte equivalent.
- **The larger local model again passed where the smaller failed twice.** `qwen2.5-coder:14b` failed both test drafts and both SQL drafts; `qwen3.6:27b-coding` passed each on its first try. The 14b model did land the small evaluation change on its retry, after the contract quoted the exact anchor lines.
