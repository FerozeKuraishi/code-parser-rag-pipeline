# Project revision plan — November 14, 2026

This revision starts from the language-extension workspace, whose last complete run passed 451 tests. Those uncommitted changes are preserved. The original specification remains authoritative and unchanged. This is a targeted review and correction cycle, not a claim of an exhaustive security audit.

## Review findings and priorities

| Priority | Finding | Improvement and acceptance evidence |
| --- | --- | --- |
| P1 | Python link resolution does not model every lexical binding. Lambda parameters, exception aliases, pattern captures, decorated receivers and route factories need adversarial tests. | R1: reproduce false links, then omit uncertain links while retaining ordinary imported calls, instance calls and literal Flask routes. Run unit and real Postgres regression tests. |
| P1 | Dependency tracking can stop at an existing package before recording missing submodule candidates, and can miss a new alternative source root that makes resolution ambiguous. | R1: record candidate module/package paths in both supported roots. Prove that adding/removing an imported module re-derives the unchanged caller's links without re-embedding it. |
| P1 | The strict M2 retrieval gate remains unmet. Aggregate recall/MRR conceal which questions improve or regress between variants. | R2: compare saved evaluations with matching corpus, labels, model and index provenance; report per-type metrics, gains, losses and rank changes without source bodies. Reject incompatible or malformed comparisons. Do not alter labels, defaults or thresholds. |
| P1 | Runtime refresh exposed that evaluation repositories follow remote heads; Petclinic has advanced beyond the frozen corpus lock. | Next milestone: add an explicit commit pin for evaluation repositories, prove watcher/sync cannot advance it, restore the locked snapshot, and rerun the unchanged gate. Preserve ordinary branch-following behavior for other repositories. |
| P2 | Kotlin and JavaScript have structural chunks and containment, but no proven import/call/API resolution. | Follow-up: implement one adapter at a time with negative ambiguity fixtures, cross-file dependency tests and a manually checked precision sample. Keep unsupported resolution explicit. |
| P2 | SQLite extraction intentionally omits virtual tables and some other CREATE forms; parser success is distinct from coverage. | Follow-up: persist aggregate coverage counters in ingestion reports, then add one supported SQL form per fixture-driven milestone. Never execute application SQL. |
| P2 | Evaluation provenance uses a manually maintained implementation-file list; development questions are not held-out evidence. | Follow-up: include a deterministic implementation manifest and actual embedding-model digest, freeze independently labeled held-out questions, then evaluate a single ranking change at a time. Require the existing strict gate and disclose both development and held-out results. |
| P3 | Local worker output varies in quality; generated handoff documents can become older than code. | Preserve worker rejection evidence and independent acceptance checks. Add a repeatable release checklist linking source revision, test report, installed-package hashes and handoff version. |

## Execution scope for this revision

Execute R1 first, then R2. Each milestone gets a written contract, local Ollama test/implementation proposals, orchestrator review, observed failing tests and independent passing checks. A worker proposal is data until it is reviewed; it cannot authorize commands or changes outside its contract. No cloud worker substitutes for local execution.

After both milestones, run the full regression suite, lint, formatting and package checks. Refresh the existing local runtime when parser behavior changes and verify installed files. Record commands, outcomes, rejected proposals and remaining limits in `build-status.md` and `learnings.md`.

The larger language, SQL and retrieval experiments are recommendations for subsequent milestones. They are not silently included in this correction cycle. Private Recall source is outside this revision; no private ingestion, application execution or modification is needed. No additional cloud services or runtime downloads are needed.

## Stopping and acceptance rules

- Do not pass the quality gate by changing the question labels, dropping difficult questions, narrowing the comparison corpus or weakening the strict improvement criterion.
- Preserve scan-before-parse, source citations, ACLs, stable chunk hashes and atomic publication. New regression tests must exercise outcomes, not just helper implementation.
- Link-only corrections must refresh graph policy while reusing unchanged embeddings.
- Mark each milestone complete only after its checks pass. Document omitted uncertain links as a deliberate precision tradeoff, not measured universal correctness.
- The complete pipeline still needs M2 quality closure even if this revision's implementation tests pass.

## Results

Execution results are recorded below when verified. Baseline: 451 passing tests; WSL doctor rechecked at 10/10 before this revision.

### R1 — Python binding precision and dependency tracking: complete

- 49 adversarial and retention unit tests in `tests/unit/test_python_link_revision.py` were observed failing first (34 failed, 15 passed), plus 3 real-Postgres sync tests (3 failed). All now pass, and existing Python goldens are unchanged, so ordinary imported calls, instance calls, nested calls and literal Flask routes are retained.
- Uncertain links are omitted by design. This is a precision tradeoff, not measured universal correctness.
- Graph policy version 3 (registry 23) re-derived links in both runtimes with **zero new embeddings** caused by the parser change.

### R2 — paired evaluation diagnostics: complete

- `kb.evaluation.compare` and `kb eval-compare` pair two saved reports and recompute every metric from rows. The 63 contract tests and 2 CLI tests were observed failing (missing module) before implementation.
- Real reports 62/63/64 pair correctly. Earlier-index runs 17, 19, 22 and 24 are refused as not comparable; run 7 predates the provenance fields and is refused as malformed. No labels, defaults, thresholds or corpus scope changed.

### Final checks

- Full regression: **568 passed in 367.88 s** (487 unit, 81 database).
- Ruff lint and formatting pass; parser fixtures are now excluded from Ruff as authored data.
- Offline package check: **79 modules, 3 migrations**.
- Docker and WSL doctors: 10/10 each.

### New limit

Head resolution follows the remote branch, and upstream `spring-petclinic-rest` advanced today. Both runtimes now index `0515ec8` instead of the locked `a4cb2c8`, so `kb eval` refuses to run until evaluation corpora can be pinned. Saved reports remain comparable offline. Details and the local-worker record are in `build-status.md`. M2 quality closure remains open.

Recommended next order: explicit evaluation commit pins; held-out retrieval measurement and one ranking experiment; then Kotlin/JavaScript link coverage and SQLite coverage reporting. R1 and R2 are complete; these follow-up milestones remain planned.
