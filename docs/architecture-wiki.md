# Architecture

`kb` turns Git repositories into an index that engineers and coding agents can query. It splits source into whole units (a method, a table, an API operation), records how those units depend on each other across languages, and cites every answer to an exact commit and line range. It runs locally on Postgres with pgvector and models served by Ollama.

This page explains how the parts fit together. Commands are in the [operations guide](usage.md); measured results and open issues are in [build status](build-status.md).

## From commit to index

<p align="center"><img src="assets/arch-overview.svg" alt="An indexing run reads one commit: git archive, secret scan, parse, embed only new content, then publish to Postgres in one transaction. Search, impact and the MCP server read from Postgres under row-level security." width="100%"></p>

Every run, whether started by `kb ingest`, `kb sync` or the watcher, follows the same five steps.

1. **Pick the commit.** A repository follows its branch head unless it is pinned to a commit. The evaluation corpus is pinned so that benchmark runs stay comparable.
2. **Snapshot and scan.** `git archive` exports the tree, so working-tree files and symlinks never enter. Key and `.env` files are dropped, gitleaks scans the rest, and each finding is redacted at its exact line and column, so citations still match the repository. The snapshot is checked again just before publication.
3. **Parse.** A sync parses changed files plus the files whose output depends on them, such as a Java caller whose target appeared or disappeared. Each parser returns chunks and typed links.
4. **Embed.** Vectors are keyed by content hash. A chunk whose text has not changed reuses its vector, even after a rename or a rollback.
5. **Publish.** Chunks, vectors and links are copied into temporary tables and swapped in by one transaction, which also advances the repository's indexed commit. If any step fails, readers keep seeing the previous index.

Jobs are leased through Postgres, so a crashed worker's job is picked up by the next one. No write transaction stays open while a model is running.

## What gets parsed

| Source | A chunk is | Links it records |
| --- | --- | --- |
| Java | a method, or a class outline | `calls`, `uses_type`, `implements`, `reads` (JPA tables), `exposes` (Spring routes), `configures` |
| Python | a function, class or module outline | calls and imports that resolve to exactly one binding; literal Flask routes; SQLite tables |
| TypeScript and Angular | a class member or template section | `calls_api` when the request URL is a constant |
| Kotlin, JavaScript, HTML | a function, class or template section | containment only, for now |
| OpenAPI, Avro, JSON Schema | an operation or schema | route aliases from server base paths; generated-interface bindings |
| Postgres and Oracle DDL, PL/SQL | a table or program unit | foreign keys; PL/SQL `reads`, `writes` and `calls` |
| Terraform | a resource or module | `depends_on` |
| YAML and properties | a top-level key | target of Java `@Value` links |
| Markdown, vendor PDFs | a section | `mentions` of exact keys |

Two rules hold across all parsers:

- **Units are never cut mid-expression.** An oversized unit is split at syntax boundaries. A unit that cannot be split raises an error rather than being truncated.
- **Unproven links are left out.** If a name is shadowed, an overload is ambiguous or a URL is computed, no link is recorded. In impact analysis, a missing link is easier to live with than a wrong one.

## Following a dependency

<p align="center"><img src="assets/arch-impact-path.svg" alt="Six stored links lead from the OWNERS table to the Angular service that calls it: reads, uses_type, calls, exposes, route_alias, calls_api. The last hop crosses from petclinic-rest into petclinic-angular." width="760"></p>

`kb impact 'table:PUBLIC.OWNERS'` answers "what could break if this table changes?". The figure shows one of the paths it finds, taken from the live index: six stored links from the table to the Angular service that calls it, crossing from one repository into another.

Each link is a row (source key, relation, target key), owned by the file that produced it. A walk follows dependents. Four relations point forward instead: `configures`, `exposes`, `produces` and `schema_of`. Route parameter names are ignored when matching, so `/owners/{id}` and `/owners/{ownerId}` count as one route. When a walk reaches its 500-result limit, it says so; results are never dropped silently.

## Storage and access

Everything lives in Postgres 17.

| Table | Holds |
| --- | --- |
| `kb_repo` | each repository's URL, branch, optional pin, access groups and indexed commit |
| `kb_file` | the Git blob behind every indexed path |
| `kb_chunk` | chunk text, natural key, line range, layer and full-text index |
| `kb_embedding` | one `halfvec(1024)` per chunk and model |
| `kb_edge` | typed links between natural keys |
| `kb_citation` | which code each reviewed business rule cites, and its hash at review time |
| `kb_job` | the work queue |

Each repository carries access groups. Reads run as `kb_reader`, a role that cannot bypass row-level security, and the caller's groups are set per transaction. A symbol you may not see looks exactly like one that does not exist. The MCP server takes its groups from its own environment, never from the request.

Each embedding model gets its own partial HNSW index, so a second model can be built and compared without touching the first. Vector queries use pgvector's iterative scan, so that row-level filtering cannot starve a top-k search.

## Search

`kb search` runs a vector search and a keyword search, keeps the best part of each artifact in both lists, and merges them with reciprocal rank fusion. An artifact gets one combined score even when the two lists picked different parts of it, and the result shows the higher-ranked part. By default, the keyword side counts only when the query contains a token that matches an indexed symbol.

Results at the pinned Petclinic commit, December 17, 2026. The development set is the 30 questions the system was tuned on. The held-out set is 30 different questions, labeled from the source and reviewed separately, which nothing was tuned on.

| Variant | Development Recall@10 | Development MRR@10 | Held-out Recall@10 | Held-out MRR@10 |
| --- | ---: | ---: | ---: | ---: |
| Fixed-size chunks, vector only | 0.900 | 0.621 | 0.867 | 0.632 |
| Syntax chunks, vector only | 1.000 | 0.812 | 1.000 | 0.893 |
| Syntax chunks, hybrid | 0.900 | 0.711 | 0.900 | 0.776 |
| Syntax chunks, hybrid with symbol gate (default) | 1.000 | 0.848 | 1.000 | 0.926 |
| Syntax chunks, hybrid with keywords at half weight (opt-in) | 0.933 | 0.729 | 0.933 | 0.812 |

With 30 questions, one question moves recall by 3.3 points. The default gated hybrid ranks best on both sets. The original acceptance bar, unconditional hybrid beating vector search on recall, is still not met.

Halving the keyword side's weight (`search.keyword_weight: 0.5`) was tested once on a third, fresh set of 30 questions across Petclinic, its Angular client and a Terraform VPC module. The weight was fixed before the questions were written.

| Fresh set | Recall@10 | MRR@10 |
| --- | ---: | ---: |
| Syntax chunks, vector only | 1.000 | 0.856 |
| Syntax chunks, hybrid | 0.933 | 0.814 |
| Syntax chunks, hybrid with keywords at half weight | 0.967 | 0.841 |
| Syntax chunks, hybrid with symbol gate (default) | 1.000 | 0.881 |

The half weight lifts unconditional hybrid on every set without losing a question, so it stays available as an opt-in. Vector search already finds every target in all three sets, so these questions cannot show hybrid beating it.

Generated summaries and cross-encoder reranking are built but switched off: on this corpus, neither passed its retention check.

## Business rules

`kb context-pack` drafts business rules for a domain with a local model. Each rule cites the code it depends on, and the draft is committed to a branch in a separate `kb-context` repository. A person reviews and merges it. A rule that cites code which no longer exists, or which the context repository cannot see, is dropped into open questions instead.

Every result reports where it came from:

| Layer | Meaning |
| --- | --- |
| 1 | extracted from source |
| 2 | generated summary (off by default) |
| 3 | drafted rule, not yet reviewed |
| 4 | reviewed rule: `verified`, or `stale` once the code it cites changes |

## Interfaces

- **CLI.** `kb search`, `kb impact`, `kb sync`, `kb watch`, `kb eval` and `kb eval-compare`, among others. See the [operations guide](usage.md).
- **MCP.** Six read-only tools over stdio: `search_code`, `get_symbol`, `find_dependents`, `get_api_contract`, `get_vendor_integration` and `get_business_context`.

## Running it

There are two local setups, both running the same code. One uses WSL with a project virtual environment; the other uses Docker Compose, which runs Postgres, migrations and the watcher. Ollama serves `qwen3-embedding:0.6b` for vectors and `qwen2.5-coder:14b` for drafts.

Embedder, generator, object store and reranker sit behind swappable interfaces. An Amazon Bedrock Titan V2 embedder exists: it has the same 1,024 dimensions, is tested offline, and is disabled. S3 storage and Bedrock generation are not built yet, and nothing has run on AWS.

## Where the code lives

| Area | Modules in `src/kb/` |
| --- | --- |
| CLI, watcher, MCP | `cli.py`, `watch.py`, `mcp_server.py`, `doctor.py`, `config.py` |
| Ingestion and jobs | `ingest.py`, `sync.py`, `load.py`, `jobs.py`, `policy.py`, `reembed.py` |
| Source and secret scan | `source.py`, `gitdiff.py`, `scan.py`, `span_redact.py` |
| Parsers | `parse/registry.py`, `parse/structural.py`, one module per language |
| Link extraction | `parse/java_links.py`, `parse/python_links.py`, `parse/ts_scope.py`, `parse/api_links.py`, `parse/doc_mentions.py`, `parse/graph_refresh.py` |
| Retrieval | `retrieve/hybrid.py`, `retrieve/vector.py`, `retrieve/graph.py`, `retrieve/rerank.py` |
| Models and context | `providers.py`, `embed/`, `generate/`, `enrich/`, `context_pack.py`, `citations.py` |
| Evaluation | `evaluation/` |

## Not done yet

- The search acceptance bar above.
- Call and import resolution for Kotlin and JavaScript.
- SQLite virtual tables, and some other `CREATE` forms.
- S3 storage, Bedrock generation and any AWS deployment.
