# Code parser improvement plan for local Ollama

**Start with graph consistency.** An incremental update should give the same answer to “what depends on this method?” as a clean ingest of the same Git commit. The next priority is keeping large Java methods searchable. Then freeze an independent benchmark before changing search ranking.

This is a proposed sequence for the working tree after [revision R3](build-status.md#revision-r3-commit-pinning-retrievalgraphscan-hardening-and-cloud-ready-boundaries-november-27-2026). R3's next planned task was a held-out evaluation. Two reproducible parser issues move ahead of it here. Each row is a separate milestone. All four milestones are complete (see [milestone 1](build-status.md#parser-plan-milestone-1-graph-refresh-during-sync-december-16-2026), [milestone 2](build-status.md#parser-plan-milestone-2-oversized-nested-java-blocks-december-17-2026) , [milestone 3](build-status.md#parser-plan-milestone-3-independent-held-out-benchmark-december-17-2026) and [milestone 4](build-status.md#parser-plan-milestone-4-merge-scores-across-parts-of-one-artifact-december-17-2026)). The original M2 strict gate remains open.

| Order | Improvement | Local tasks in order | Evidence needed to finish |
| --- | --- | --- | --- |
| 1 · M3 sync | Refresh links owned by unchanged Java and Markdown files | `graph-tests` → `graph-owners` → `graph-wire` | Database edges match a clean ingest after adding and deleting a target. Untouched chunks reuse vectors. |
| 2 · M1 Java | Split oversized nested blocks at statement boundaries | `java-tests` → `java-spans` → `java-wire` | All original body bytes accounted for, valid citations and no part over budget. |
| 3 · M2 evaluation | Freeze new questions with independently verified targets | `holdout-tests` → `holdout-check` → independent labeling | New labels and lock hashed before ranking experiments. Original 30 questions preserved. |
| 4 · M2 search | Combine matches on different parts of the same artifact | `fusion-tests` → `fusion-sql` | One result, combined score, correct citation and measured effects on both question sets. |

## Start a local task

In PowerShell at the project root, list the tasks, inspect the assembled prompt, then request just the first proposal.

```powershell
ollama list
.\scripts\parser-plan.ps1
.\scripts\parser-plan.ps1 -Task graph-tests -Preview
.\scripts\parser-plan.ps1 -Task graph-tests
```

The [launcher](../scripts/parser-plan.ps1) reads the [task contracts](../scripts/parser-tasks.psd1) and uses the existing [local worker](../scripts/local-worker.ps1). Each call uses Windows Ollama on localhost, an 8,192 token context, up to 3,000 output tokens, automatic GPU placement and one named output. `-Preview` reads the prompt locally without calling a model. Replace `graph-tests` with **one** subsequent task name after its prerequisites pass.

| Installed model | Use |
| --- | --- |
| `qwen2.5-coder:14b` | Default worker for tests, pure helpers and small patch proposals. Run one task at a time. |
| `granite4.2:8b` | Optional second attempt on the same small contract with `-Model granite4.2:8b`. Compare both against the same tests. |
| `qwen3.6:27b-coding` | Slower local fallback when `qwen2.5-coder:14b` fails review twice on one contract. Milestone 3 accepted both of its proposals on the first attempt. |
| `qwen3-embedding:0.6b` | Existing index and evaluation embedder. Keep fixed across comparisons. |

The launcher prints a unique folder under `.build/parser-plan/` containing `task.txt`, `proposal.json` and the Ollama envelope. The worker checks response structure. The launcher checks completion, the expected path and nonempty content. Neither applies changes or executes generated code. A `.patch` response is a proposed diff for review. Inspect the actual edits inside it.

### Handoff to the orchestrator

> Execute only the first unfinished milestone in this plan. Read AGENTS.md and the original build spec. Preserve existing edits. Use local Ollama for the named tasks and run the verification steps independently. Record the evidence and stop at the milestone boundary.

1. Run the test task. Review the proposal against the actual interfaces, fixtures and expected results. Integrate reviewed tests only. For Java, add the fixture before changing the chunker. Run the focused tests and capture the expected failure. A setup error or skipped test gives no evidence of the defect.
2. Run each implementation task separately. Review against the accepted tests, integrate the smallest correct diff, and rerun the focused tests. If a proposal fails review, record why, narrow the prompt and retry locally. If Ollama is unavailable, leave that task pending and report the blocker. No automatic cloud fallback.
3. Keep the scanner, access groups, commit and line citations, stable identifiers and transactional publication intact. Do not log source bodies or secrets. Keep worker files and generated reports under ignored storage. Use existing bootstrapped dependencies, local services and public or synthetic inputs. Keep Bedrock disabled.
4. Run the milestone checks below in **Ubuntu WSL at the repository root**. Database tests require the disposable database from the [integration setup](usage.md#integration-tests). Export `KB_TEST_DB_URL` privately in that shell, with a database name ending in `_test`. Check that PostgreSQL and pgvector are available before the first database test.

```bash
bash scripts/kb-wsl.sh kb version
export KB_ALLOW_TEST_DB=1
```

## 1. Keep impact results correct after sync

**Observed on synthetic files.** A Java caller used `B.save()` and a Markdown guide named the method. When only `B.java` appeared, the simulated incremental graph missed one `calls`, one `uses_type` and two `mentions` links. Deleting the file left the same four links behind. This compared the real registry with the current path replacement rule in memory. The first task verifies the result against PostgreSQL.

[Ingestion](../src/kb/ingest.py) expands known path dependencies before parsing. [Graph construction](../src/kb/parse/registry.py) resolves names against all current chunks but emits links for selected owner files. [Publication](../src/kb/load.py) replaces links by owner path. An unchanged file may acquire a new target that did not exist when it was last parsed.

- **`graph-tests`** adds `tests/integration/test_graph_refresh.py`. Take a snapshot of the committed edges after sync. Then run full ingest at the same commit and compare all edge tuples. Require exact call and mention targets independently so an empty graph on both sides fails.
- **`graph-owners`** adds a pure helper in `src/kb/parse/graph_refresh.py`. Compare old and new source keys, including disappeared keys. Match changed keys in retained docs. On Java or configuration symbol changes, compare old and new Java links for retained callers. Skip that work for body edits with unchanged symbols. Measure elapsed time on a pinned repo because the first implementation may examine every Java file twice.
- **`graph-wire`** proposes changes only to `ingest.py` and `parse/registry.py`. Refresh the extra owners in both graph construction and edge replacement, independent of chunk parsing. Preserve deleted paths, full rebuilds, enrichment and existing dependencies. Bump the graph version so an old index can repair previously stale links.

```bash
bash scripts/kb-wsl.sh pytest -q tests/integration/test_graph_refresh.py
bash scripts/kb-wsl.sh pytest -q tests/integration/test_link_sync.py tests/integration/test_sync.py tests/integration/test_impact.py tests/unit/test_java_links.py tests/unit/test_doc_mentions.py
```

**Pass when** both add and delete match full ingest, an ambiguous same-arity overload drops the guessed call, and removing that overload restores it. Extend the reviewed fixture with the overload case and a separate unaffected owner. Verify a repeated sync does zero work, no unchanged caller or guide is embedded, and a forced failure leaves the previous edges and watermark intact. Keep the existing one-method edit test green. Recheck the pinned table-to-Angular path when both Petclinic repos are indexed.

## 2. Support large nested Java blocks

**Observed on synthetic Java.** At `target_max=80` and `hard_max=180`, 80 consecutive `log(i)` statements became seven method parts. Wrapping them in one `if` triggered `OversizeUnitError`. The [Java parser](../src/kb/parse/java.py) can currently split between direct children of the method body. The project already has a [recursive span splitter](../src/kb/parse/structural.py).

- **`java-tests`** generates a deterministic fixture and tests in `tests/unit/test_java_nested.py`. Save an authored nested fixture under `tests/fixtures/java/` for golden review. Cover Unicode, comments, braced loops, nested conditionals and a giant indivisible literal.
- **`java-spans`** adapts Java block statements to the shared splitter in `src/kb/parse/java_spans.py`. Keep control headers and braces with adjacent source. Never slice a literal or expression to fit.
- **`java-wire`** proposes a fallback only where the current method splitter fails. Include the repeated signature and context header in every budget check. Derive citations from original byte spans. Bump the Java chunker version and inspect the diff for `tests/fixtures/java/chunks.jsonl`. The Java golden lives in `test_java_contracts.py`, outside the generic golden writer.

```bash
bash scripts/kb-wsl.sh pytest -q tests/unit/test_java_nested.py
bash scripts/kb-wsl.sh pytest -q tests/unit/test_java.py tests/unit/test_java_contracts.py tests/unit/test_structural_chunker.py tests/integration/test_sync.py
```

**Pass when** concatenating the payload spans reconstructs the exact original body interior, every statement occurs once in order, and each part cites the lines it contains. Test the small fixture budget and the configured 1,500 token ceiling. Indivisible overflow still raises. For previously supported examples, verify stable keys, IDs and hashes across a blank-line insertion and review every golden change.

## 3. Freeze an independent search benchmark

The [R3 evaluation](build-status.md#validation-and-restored-live-evaluation) found a relevant result in the first ten hits for 29/30 questions with vector search, 27/30 with unconditional hybrid search, and 29/30 with symbol-gated hybrid search. These are development results. One additional success changes this score by 3.33 percentage points. Use a separate set to check whether any apparent improvement generalizes.

- **`holdout-tests`** proposes `tests/unit/test_holdout.py` using synthetic cases. Test duplicated questions, normalized whitespace and case, malformed targets, unknown repos and valid independent queries.
- **`holdout-check`** proposes `src/kb/evaluation/holdout.py`. Check both YAML files for overlapping IDs and questions, validate the target format and return only counts. Keep the existing CLI gate and original labels untouched.
- **Independent labeling.** As a proposed first sample, author 30 additional questions under `eval/heldout.yaml`, with 15 natural-language and 15 exact-name queries. Use new IDs such as `h001` and the same adjacent `eval/corpus-lock.yaml`. Select distinct behaviors from the pinned Petclinic source, including Java, API operations and database definitions where indexed. A reviewer must verify the exact `expect_any` keys against the source and the scanned index without seeing ranked results. Remove paraphrases of development questions before freezing. A text duplicate check alone cannot do this.

```bash
bash scripts/kb-wsl.sh pytest -q tests/unit/test_holdout.py tests/unit/test_eval_cli.py tests/unit/test_eval_compare.py tests/integration/test_evaluation.py
bash scripts/kb-wsl.sh python -m kb.evaluation.holdout
sha256sum eval/golden.yaml eval/heldout.yaml eval/corpus-lock.yaml
```

**Pass when** all labels have independently checked evidence, both sets pass the validation above, and the three hashes are recorded. Confirm targets are visible to the configured evaluation groups using `kb.evaluation.run.load_questions` before scoring. Freeze the candidate design and decision rules below before viewing any held-out scores. Keep ranking prompts free of benchmark questions, answers and per-question results.

## 4. Merge search scores across parts of the same artifact

**Hypothesis from code review.** [Hybrid search](../src/kb/retrieve/hybrid.py) collapses parts separately in vector and keyword search, then combines scores by `source_id`. For a long API operation, vector search can choose part 1 while keywords choose part 2. The two different IDs can compete for two slots. The [current split test](../tests/integration/test_hybrid.py) does not force different winners. Confirm the failure before changing SQL. If it does not reproduce, stop and record the result.

- **`fusion-tests`** stages a real PostgreSQL test with a deterministic query vector, different winning parts, distinct line ranges and an unauthorized group. Capture the development baseline after refreshing the pinned index under the current parser policy.
- **`fusion-sql`** proposes a small diff for `src/kb/retrieve/hybrid.py`. Combine scores by `(repo, path, nkey)` of the resolved source. Keep one contribution per channel. Choose the displayed part by best rank, then vector on ties, then stable ID. Its content and citation must come from the same row. Keep all filters, ranking weights, defaults and access checks fixed.

```bash
bash scripts/kb-wsl.sh pytest -q tests/integration/test_fusion_parts.py
bash scripts/kb-wsl.sh pytest -q tests/integration/test_hybrid.py tests/integration/test_enrichment.py tests/integration/test_mcp.py
```

**Functional check.** Two rank-one matches yield one result with score `2 / (rrf_k + 1)`. Distinct paths with the same key remain distinct. Test a denied group, a retired part, summary resolution and keyword-only mode. No access or citation regression is acceptable.

**Measurement.** Use the same pinned index, Ollama embedding model digest, groups, configuration and cutoff in both runs. Record the current implementation and candidate hashes. Run the development set before and after the patch. After the candidate is fixed, evaluate the saved original and candidate on the held-out set once each. Use isolated copies of the actual working tree for comparisons if needed. A checkout of HEAD may omit local work.

```bash
bash scripts/kb-wsl.sh kb eval --golden eval/golden.yaml --check --json
bash scripts/kb-wsl.sh kb eval --golden eval/heldout.yaml --check --json
```

Run each command separately. Save report IDs even if the strict gate returns exit 1. A quality failure prints metrics. A failed preflight requires resolving the setup problem first. Compare saved full reports for **the same split** with `kb eval-compare` as shown in the [operations guide](usage.md#hybrid-search-and-evaluation). Report hits out of 30, Recall@10, mean reciprocal rank, p50/p95 latency and per-type gains and losses. Record any performance cost.

**Decision.** Keep the fix only if the functional checks pass and the candidate preserves or improves Recall@10 and mean reciprocal rank on both sets versus the original hybrid variant. Otherwise keep the existing SQL and document the losses. The original M2 gate still requires unconditional `ast-hybrid` Recall@10 to **exceed both** `ast-vector` and `baseline-fixed` on the development set. Report the independent result separately. A tie or a symbol-gated win leaves M2 open.

## Finish each milestone

```bash
bash scripts/kb-wsl.sh ruff check src tests scripts
bash scripts/kb-wsl.sh ruff format --check src tests scripts
bash scripts/test-wsl.sh
git diff --check
```

Record the commands, local model, reviewed and rejected proposals, before/after evidence, unresolved limits and next milestone in [build status](build-status.md). Keep earlier user edits intact. If a check fails, isolate or withdraw only this milestone's changes and rerun the failed check. Parser or graph changes invalidate publication policy. After acceptance, refresh affected public repositories with `kb sync --repo NAME --json` from the WSL wrapper and confirm a second sync reports zero files parsed and zero new vectors. A failed publication must leave the previous index readable.

**Later work.** If the strict gate stays open, test one predeclared lexical weight in an opt-in evaluation variant with a fresh independent sample. Defer intent routing until that effect is measured. For language coverage, count skipped, fallback and matched-but-empty files first. Use those counts to choose between JavaScript import links, Kotlin calls and SQLite virtual tables. Give each extension its own fixture, negative cases and precision review.
