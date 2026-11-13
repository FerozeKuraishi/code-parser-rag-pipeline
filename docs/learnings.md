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

- **Every local draft so far needed heavy correction or outright rejection.** That covers gpt-oss 20B, Granite 3B and 8B, and qwen2.5-coder 14B. Failures included invalid validators, wrong API shapes, assumed-success checks, syntax errors and wrong AST node assumptions. Qwen 27B failed CUDA initialization.
- **What works:** a narrow contract for pure functions, the contract tests pasted into the prompt, grammar or API facts verified by probing before review, and acceptance only on independently run tests. A model's self-report is never evidence.
- **Expect rejections in this session too.** In the M5/M6 session, both contract-driven `qwen2.5-coder:14b` drafts (`ts_scope.py` and `symbols.py`) failed to compile and were rejected. That makes zero accepted local implementation drafts so far. Narrower single-function tasks, or a larger coding model that fits in 16 GB, are the next things to try.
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
