# Local code knowledge base rebuild guide

Implementation history and independent reconstruction guide

Prepared November 13 2026

## 1 Purpose and current result

This guide describes how to recreate a local code knowledge base in a new workplace repository without transferring the personal implementation. It covers the architecture, build sequence, contracts, tests, operating procedures, observed failures, and remaining acceptance work. Administrative command examples describe the intended new system; the Python implementation, helper scripts, database migrations, fixtures, model caches, and Git history must be authored or obtained independently on approved workplace infrastructure.

The personal prototype implements milestones M0 through M7: source ingestion, structure-aware parsing, vector and keyword search, incremental updates, a links graph, a read-only MCP interface, vendor version pinning, and context-pack drafting. The last complete historical regression run passed 392 tests. Optional summaries and a CPU reranker were measured and left disabled. The strict M2 gate remains unmet: unconditional hybrid search has not beaten vector-only Recall at 10 on the frozen development questions. This is an implementation-ready prototype with a measured quality limitation, not a fully accepted production service.

Use this guide as an implementation specification and an experiment record. Reproduce the behavioral checks at work rather than importing the old code or assuming its test counts apply to a new implementation. The scope is one workstation and public test repositories. Multi-user authentication, high availability, enterprise authorization, operational recovery guarantees, and production load are outside the validated scope.

### What to take into the workplace

Transfer the approved design document and the lessons learned. Obtain dependencies, public repositories, parser grammars, and model weights through workplace-approved channels. Create new credentials. Do not transfer personal environment files, database dumps, source snapshots, worker transcripts, models, executable archives, or the personal Git repository. Public repository availability does not establish that a particular license or model is approved for the employer's use.

The guide contains commands and configuration field names so the workplace team can reproduce the behavior. It contains no pipeline implementation source. If workplace rules also prohibit design material derived from a personal project, resolve that restriction before using this document.

### Completion ledger

| Milestone | Built behavior | Acceptance status |
| --- | --- | --- |
| M0 | Environment, configuration, migrations, reader security, doctor | Historically passed |
| M1 | Java snapshot through scanned chunks to cited search | Historically passed |
| M2 | Keyword search, RRF, frozen evaluation | Implemented; strict recall gate failed |
| M3 | Queue, sync, reconciliation, crash recovery | Historically passed |
| M4 | Summaries, optional reranker, model re-embedding | Measured; summary and rerank defaults remain off |
| M5 | Additional chunkers and cross-language impact | Historically passed within documented parser limits |
| M6 | Six read-only MCP tools and local agent answers | Historically passed with cited answers |
| M7 | Vendor pins, context drafts, verification and staleness | Automated tests and live drafting passed; live human review remains pending |

## 2 Architecture and deployment choices

The system has six main runtime components: a Git source adapter, a staged filesystem object store, deterministic parsers, local model adapters, PostgreSQL with pgvector, and a read-only MCP server. A CLI coordinates ingestion and updates. A database-backed job queue serializes work per repository. A watcher polls registered repository branches.

The ingestion path is pinned Git commit to immutable snapshot, secret scan, deterministic chunks and edges, optional enrichment, embeddings, then atomic database publication. The query path is an authorized reader connection, query embedding when needed, candidate retrieval, artifact deduplication, optional reranking, and citation rendering. Models do not decide source access permissions.

Keep provider interfaces explicit: SourceRepo for Git operations, ObjectStore for staged files, Embedder for vectors, Generator for structured text, Reranker for optional candidate ordering, and JobQueue for ownership and retries. The local build uses filesystem storage, Ollama, and Postgres. These contracts permit future adapters, but this record does not establish that cloud backends are implemented or validated. Bedrock stays disabled unless separately authorized and implemented.

If the workplace target is the AWS design from the original requirements, preserve these boundaries: approved Bitbucket access replaces public Git cloning; S3 replaces the filesystem object store; Step Functions, Fargate, and SQS can replace the local CLI and queue orchestration; an approved Bedrock embedder or generator replaces Ollama; and Aurora PostgreSQL with pgvector replaces the workstation database. Keep the chunk, citation, publication, and authorization contracts stable. Recheck model dimensions, query instructions, ranking, identity, and network behavior for each replacement. The local results validate the pipeline's behavior, not the quality or operational readiness of those unbuilt adapters.

### Two operating layouts

The first layout uses Python in WSL, Postgres in Docker, and Ollama on Windows. Keep the Python environment, scanner, clones, and generated runtime data inside the Linux filesystem. A source checkout may remain on a Windows drive, but putting high-volume runtime files there caused slow startup and scanner timeouts.

The second layout runs the CLI and watcher in Docker alongside Postgres, reaching Windows Ollama through host.docker.internal. Use separate application data and a separate database for this layout. In the prototype the WSL database is kb and the Docker application database is kb_app. They share a Postgres container, so deleting the Postgres volume destroys both databases. Never treat compose down with volume deletion as an application-only reset.

On the original machine WSL is Ubuntu 22.04.5 with NAT, while the original target was Ubuntu 24.04 with mirrored networking. An existing Linux service occupies port 5432. A development bridge binds WSL loopback ports 15432 and 11434 and forwards only the project database and Windows Ollama traffic. This is a workstation workaround, not a requirement for the workplace architecture. Choose an approved local networking layout, document it, and test both model and database access from the actual runtime.

### Local resources and versions

| Component | Recorded choice | Reconstruction guidance |
| --- | --- | --- |
| Workstation | Windows 11, RTX 5060 Ti 16 GB, 32 GB RAM | Measure model memory and cold starts locally |
| Python | Managed 3.12.16 in the project environment | Pin the workplace interpreter and lock dependencies |
| Postgres | 17.10 in the existing deployment | Pin a supported patch release and image digest at work |
| pgvector | 0.8.2, image tag 0.8.2-pg17 | Verify extension version after startup |
| Embeddings | qwen3-embedding 0.6b, 1024 dimensions | Record actual model digest as well as tag |
| Generator | qwen2.5-coder 14b, 8192 context | Keep generation optional and bounded |
| Local tool agent | gpt-oss 20b | Historically needed 2 to 5 minutes per question |
| Secret scan | gitleaks 8.30.1 | Verify download checksum during bootstrap |
| Package manager | uv 0.13.7 | Bootstrap separately; runtime uses locked offline resolution |
| Reranker | BAAI bge-reranker-v2-m3, CPU | Optional; rejected for the measured workload |

These are recorded implementation inputs, not a claim that they are the newest or universally suitable releases. A workplace rebuild should create its own approved version manifest and rerun the same acceptance tests after substitutions.

## 3 Start from an empty workplace repository

Create the new repository on approved infrastructure. Preserve an immutable requirements document, a separate build-status log, an operations runbook, and a learnings file. Exclude credentials, generated data, model caches, virtual environments, downloaded binaries, transcripts, test output, and distribution archives from version control. Pin shell-script line endings to LF.

Create one Python package and one CLI named kb. Separate modules for configuration, source access, scanning, parser registration, models, enrichment, embedding, loading, jobs, sync, retrieval, citations, MCP, and context packs. Keep numbered SQL migrations, configuration, public-corpus manifests, evaluation labels, and authored fixtures in their own directories. The directory names are organizational conventions; do not depend on the personal repository being present.

Bootstrap must provision the Python environment, pinned dependencies, scanner, token encoding cache, grammar artifacts, and optional model files. Verify checksums and licenses there. Generate the ANTLR parser once during bootstrap or the build, retain required notices, and treat generated parser files as build inputs. Runtime doctor, ingestion, retrieval, and MCP must fail clearly when required artifacts are absent rather than downloading them.

Use the recorded package constraints as a starting list for independent dependency review: tree-sitter-language-pack 0.10.0; SQLGlot 27.29.0; ruamel.yaml 0.18.16; jsonref 1.1.0; ANTLR Python runtime 4.13.2; markdown-it-py 4.0.0; MCP 2.3.0; PyMuPDF 1.28.2. General dependencies include httpx, psycopg with binary support, Pydantic, python-dotenv, PyYAML, Typer, tiktoken, filelock, and packaging. Test and lint with pytest and Ruff. The optional reranker environment historically used sentence-transformers 5.1.2, torch 2.8.0 CPU, and transformers 4.57.1.

The prototype uses PyMuPDF for PDF extraction; the initial spec suggested pymupdf4llm. The implemented MCP 2.3.0 API uses MCPServer rather than the older FastMCP import in the initial spec. Probe the selected package's actual API before implementing adapters. Preserve public parser license notices in both wheel and source archives.

### Environment setup commands

The following commands obtain public infrastructure and models only after their workplace approval. They do not install or copy the personal pipeline. Set the actual database name, ports, credentials, model storage, and package sources according to workplace policy.

```text
PowerShell
wsl --status
docker version
ollama list
ollama pull qwen3-embedding:0.6b
ollama pull qwen2.5-coder:14b

Ubuntu or the approved Python runtime
git --version
uv --version
python --version
gitleaks version
```

Create a Compose definition independently: localhost-bound Postgres port, persistent database volume, pg_isready health check, explicit memory limit, and pgvector image. If adding the application container, make it non-root, give it a separate data volume, and run database creation and migrations as idempotent one-shot services before the watcher. Bootstrap downloads belong in the image build, never its entrypoint.

### Configuration contract

Resolve values in the order process environment, local environment file, then YAML. Relative YAML paths resolve from the project root. Validate configuration without mutating the process environment. Keep owner and reader database URLs separate. Reject unsupported vector dimensions and unconfigured active models before doing work.

Use these initial settings: embedding dimension 1024, embedding input limit 8192, chunk target minimum 200 tokens, target maximum 800, hard maximum 1500, summary threshold 300, vector candidates 50, lexical candidates 50, RRF constant 60, final results 12, polling interval 60 seconds, and default local group public. The prototype estimates tokens with cl100k_base, so the hard budget includes headroom for the embedding model's different tokenizer.

Set summary generation, summary retrieval, and reranking off. Set vector search as the default. Offer explicit keyword and hybrid modes. For symbol-gated hybrid, keyword fusion activates only when an extracted identifier exactly matches a visible symbol. Keep unconditional fusion reproducible under a separate setting or evaluation variant. Do not silently relabel one variant as the other.

## 4 M0 foundation and data contracts

Implement configuration and doctor first. Doctor must call the configured services and models, not merely check that a URL or executable exists. Verify PostgreSQL connectivity and privileges, pgvector version, scanner execution, model presence, embedding dimensions, finite numeric values, nonzero vector norm, and a complete generator response. Missing models cause failure without an automatic pull. Sanitize errors so connection strings, passwords, model inputs, and source text never appear.

Implement checksummed numbered migrations. Serialize initialization with a database lock. Repeating init must do nothing. A missing migration, edited applied migration, or migration exception must fail without partially advancing the migration record. Do not hard-code the current migration count in tests.

### Relational records

| Record | Identity and purpose | Required invariants |
| --- | --- | --- |
| Repository | Repository name; URL, branch, groups, watermark | Nonempty groups; watermark moves only at publication |
| File | Repository and path; Git blob SHA | Exact published file inventory |
| Chunk | Stable chunk ID; natural key; source and evidence | Original commit and locations; current or retired state |
| Embedding | Chunk ID and embedding model | Matching content hash, ACL, current state, 1024 halfvec |
| Edge | Source key, relationship, destination key, source file | Natural-key targets; replaceable per source file |
| Citation | Context item and cited natural key | Cited commit and aggregate cited-content hash |
| Job | Numeric ID; repo, kind, state, attempts, timestamps | One live owner per repository; bounded retries |
| Evaluation | Run ID, variant, model, config, metrics | Frozen inputs and per-question traceability |

For each chunk store the repository, branch-derived identity, path, commit SHA, symbol, natural key, part number, parent, source type, artifact kind, layer, start and end lines, ACL groups, content, embedding text, lexical text, content hash, parser version, current flag, and retirement time. For generated items also store model, prompt version, creation time, domain or vendor, status, and review provenance as applicable.

Use a stable chunk identity derived from repository, branch, path, symbol including parameter types, and part. Use a separate SHA-256 embedding-content hash over normalized embedding text. Commit IDs, source line numbers, and chunker versions must not enter that content hash. Preserve string and numeric literal values during whitespace normalization. Changing an actual rule value must invalidate the vector; moving the same method down a file must not.

Keep links at natural-key level so they survive different chunk partitions. Examples are java:package.Class#method(Type), api:GET /owners/{ownerId}, table:PUBLIC.OWNERS, ts:path#Class.member, and tf:module:resource_type.name. Define deterministic key normalization and part ordering before implementing parsers.

### Reader access controls

Ingestion uses the owner connection; retrieval uses an actual restricted login with no superuser or row-security bypass privileges. Grant only the necessary read privileges. Enforce row-level policies on chunks and embeddings using overlap between row groups and transaction-local caller groups. Missing or empty groups must deny access. Parameterize the group setting and bind it for the current transaction only so pooled or reused connections cannot inherit a previous user's groups.

Protect citation rows through the visibility of their owning item. The prototype edge table has no ACL and the graph can traverse hidden intermediate keys; visible result chunks still pass row security. This is an explicit local limitation. Before workplace multi-user use, decide whether hidden topology traversal or metadata exposure is permitted and redesign edge visibility if required. A local KB_GROUPS environment setting is a trusted-launcher boundary, not enterprise identity management.

### M0 proof

Test initialization twice, concurrent initialization, rollback, altered migration rejection, reader write denial, unset and unrelated groups, and a fresh connection after an authorized query. Use a disposable database whose name ends in _test and require an explicit opt-in URL. An integration suite that skips because no database was supplied does not prove database behavior.

## 5 M1 Java ingestion from commit to citation

Implement SourceRepo with explicit repository registration, clone or approved local clone, fetch, pinned commit resolution, archive, diff, and tree inventory. Never parse the current working tree as if it were the committed snapshot. Reject path traversal and escaping archive entries. Record the indexed commit and license evidence.

Build stage manifests that bind staged outputs to the commit, scanner policy, parser implementation, and configuration. Cache reuse must verify this binding. A parser or policy change invalidates publication freshness and forces a reparse; unchanged embedding hashes may still reuse vectors. Never repair a mismatch by editing a marker manually.

### Six stage contracts

1. Snapshot exports one pinned commit to an immutable staged tree. No build, installer, Terraform, SQL, or repository script is executed.
2. Scan removes denied files and applies gitleaks before any model call. Redact planted secrets before embedding and retain a scan manifest. The fingerprint covers source files even if a nested file is named scan.json; exclude only the intended root manifest.
3. Parse emits deterministic chunk and edge JSON Lines with source locations. It makes no model calls. Keep fixtures and expected output files for each format.
4. Enrich adds deterministic context headers. Optional inferred summaries are separate layer 2 items with provenance; they do not replace the source unit.
5. Embed sends bounded batches, historically 32 inputs, with truncation explicitly disabled. Validate vector count, dimensions, finite numbers, norm, and input-to-output alignment; normalize accepted vectors. Cache by model and content identity.
6. Load uses staging and an atomic publication transaction. Chunks, vectors, file inventory, edges, derived context state, and watermark must become visible together. Build the model-specific vector index after bulk load.

A source citation is repo@commit:path#Lstart-Lend. PDF citations use original page locations. Validate every citation against the original pinned source, not the scanned text's rewritten line layout. Redaction and command masking must preserve offsets where source locations depend on them.

### Java parser and tests

Write authored Java fixtures and a failing test before implementing the parser. Use tree-sitter Java to extract whole methods and class outlines with signatures, annotations, fields, and method signatures. Retain tiny methods separately when needed for directly queryable method keys. Split oversized units only at permitted AST child boundaries with enough repeated signature context; reject indivisible oversized units. A token-safe error is better than silently indexing a truncated method.

Add lexical identifier splitting for camelCase, PascalCase, snake_case, and dotted names. Append the split terms once. Resolve calls only where imports and same-package facts establish the target; ambiguity produces no edge.

Test deterministic output, whole-method boundaries, overload identities, original line citations, maximum token size, exclusions, a planted fake secret intercepted before a counting embedder, and repeated ingestion. On the original pinned Petclinic REST commit a4cb2c86272265c2916023074a771463f7114104, the initial Java-only run produced 648 chunks from 109 files. A repeated run created zero embeddings and reused all 648. This is a historical comparison point, not the expected count after other parsers are enabled.

### M1 operator commands after implementation

```text
kb init
kb doctor --json
kb repo add https://github.com/spring-petclinic/spring-petclinic-rest.git --name petclinic-rest --branch master --groups public
kb ingest --repo petclinic-rest --json
kb ingest --repo petclinic-rest --json
kb search "Where is an owner telephone number validated?" --mode vector
```

The new implementation must enforce or verify the pinned source revision before comparing results. Registering the current branch head is not equivalent to reproducing the historical corpus.

## 6 M2 retrieval and an honest evaluation gate

Implement keyword queries by splitting words and identifiers, removing stop words, and safely combining useful terms with OR. A blanket AND across a natural-language question often matches nothing. Exact symbol matches outrank general text; approximate symbols may use trigram similarity. Keyword-only search must work without an embedding model.

Retrieve vector and lexical candidates in one authorized reader transaction. Use cosine distance over current vectors that match current chunk hashes. Set pgvector iterative scans and ef_search deliberately, and keep source-type, repository, summary, and vendor filters consistent between branches. Model-specific partial indexes require a predicate matching the selected model; insert model names only from validated configuration using safe SQL literal composition.

Unconditional RRF adds 1 divided by the RRF constant plus rank for each branch. Symbol-gated hybrid uses the lexical branch only when an exact visible symbol triggers the gate. Collapse split parts to one artifact by repository, path, and natural key before returning final results. Otherwise one multi-part OpenAPI operation can occupy almost the entire result list. Attach source-backed summaries and parent context without bypassing authorization.

### Freeze evaluation before comparisons

Start with at least 30 development questions labeled from the pinned source, then create a separate held-out set for generalization. Include natural-language, exact-name, cross-language, impact, vendor, and business questions as those capabilities arrive. Record expected natural keys and paths, question and corpus hashes, effective configuration, model identity, implementation hash, publication generation, latency, and each ranked citation. Do not include source bodies or credentials in reports.

Check ground-truth visibility and publication freshness before inference. Hold corpus publication locks for the complete comparison so variants cannot see different generations. Give the fixed-character baseline genuine source-overlap credit, including partial fragments; do not make the baseline artificially weak. Warm models consistently. Distinguish query latency from corpus preparation and distinguish in-memory baseline work from database retrieval.

Recall at 10 is the fraction of questions with any accepted key or path in the first ten results. MRR at 10 is the mean reciprocal rank of the first accepted result, using zero when no result qualifies. Latency percentiles include query embedding. These are useful measurements but do not establish semantic correctness of a generated answer.

| Historical corpus phase | Variant | Recall at 10 | MRR at 10 |
| --- | --- | --- | --- |
| Initial frozen development run | Fixed fragments | 0.9000 | 0.6212 |
| Initial frozen development run | AST vector | 1.0000 | 0.8806 |
| Initial frozen development run | Unconditional hybrid | 0.9667 | 0.7540 |
| Initial frozen development run | Symbol-gated hybrid | 1.0000 | 0.9167 |
| After broader parsing and final corrections | AST vector | 0.9667 | 0.8083 |
| After broader parsing and final corrections | Unconditional hybrid | 0.9000 | 0.7097 |

The November 13 rerun reproduced those final vector and unconditional-hybrid figures. Symbol-gated hybrid measured Recall at 10 of 0.9667 and MRR of 0.8444; the fixed baseline remained 0.9000 and 0.6212. The missed vector question is q001; unconditional hybrid additionally misses q006 and q007. These observations diagnose the open gate without changing labels or corpus scope.

The strict gate requires unconditional hybrid Recall at 10 to exceed both fixed fragments and AST vector. A tie is not a pass. It failed historically. The symbol-gated result is a useful development-set experiment but does not meet that gate. The original development set had no recall headroom when vector was perfect, and later source types introduced competing results. Headers were present in both AST variants, so these runs do not isolate a header ablation.

### Commands and next quality experiment

```text
kb search "OwnerMapper.toOwner" --mode hybrid --repo petclinic-rest
kb search "telephone validation" --mode keyword --repo petclinic-rest
kb eval --variant ast-vector --json
kb eval --variant ast-hybrid --json
kb eval --variant ast-hybrid-symbols --json
kb eval --check --json
```

The last command must return a failing exit code when the strict gate fails. To close M2, first inspect per-question misses and distinguish incomplete labels from ranking errors without changing the frozen comparison. Author separate, source-grounded questions across the intended workplace corpus before tuning; reserve a held-out portion. Evaluate source-type routing, artifact aggregation, lexical candidate quality, and fusion choices as separately named experiments. Report regressions, ties, and uncertainty. Retain vector as default until the approved gate passes. Do not narrow corpus scope, relabel answers, or alter the gate merely to manufacture success.

## 7 M3 incremental sync and crash recovery

Implement the queue before the watcher. Enqueue work, claim it with a short committed transaction and SKIP LOCKED, then hold a session-level advisory lock for repository ownership during long model work. Use a separate short transaction for publication. Holding a database write transaction throughout inference creates avoidable locks and failure exposure. Bound retries, historically to three attempts. Deduplicate pending work while permitting one follow-up when an active job receives a newer update.

Resolve the fetched head and compare it to the published watermark. If unchanged, return without new embeddings. If the old commit is not an ancestor of the new head, reconcile the entire tree by Git blob SHA. Parse NUL-delimited Git change records so spaces, Unicode, renames, and embedded newlines remain valid paths.

For additions and modifications, scan the pinned snapshot before using changed files. Reparse affected files and any cross-file dependents. Compare chunk IDs and content hashes to the published set. New or changed content gets a new embedding; equal content updates commit and citation metadata only. Deletions and old rename paths retire their chunks and embeddings. Rebuild source-file edges, retire dependent summaries, refresh citation-derived state, update file blobs, and move the watermark atomically.

If a model call or publication fails, retain the old published generation and watermark. A retry may reuse safe vectors already cached outside publication. A crashed worker loses its session lock so another worker can reclaim the job; retry attempts must remain bounded. A failed fetch for one repository must not block unrelated repositories.

Watch should reconcile on startup and daily, poll at the configured interval, and use the same job path as explicit commands. Start a permanent watcher only when requested by the operator; test a one-shot mode first.

### Required behavioral tests

- One changed method creates exactly one source embedding; an unchanged class outline must not force unrelated embeddings.
- Whitespace-only formatting creates zero vectors; changed literal values do create a changed hash.
- Inserting a method above another changes citation lines but reuses the unchanged method's vector.
- Deleting a method retires its vector and summary and removes source-file links.
- Renames retire the old path; force pushes converge through reconciliation.
- Termination after vector caching leaves the watermark unchanged; retry publishes one coherent generation.
- Two workers cannot own the same repository concurrently; unrelated repositories can progress.
- An API contract or imported environment edit re-derives dependent links even if the consumer source file did not change.
- Restricted groups see no unauthorized results in any retrieval mode after an update.

```text
kb sync --repo petclinic-rest --json
kb reconcile --repo petclinic-rest --json
kb watch --once
kb worker --once
```

## 8 M4 optional enrichment and model experiments

Generate summaries through a JSON-schema response contract with bounded output, explicit 8192 context, and one validation retry. Validate structure and completeness independently. Cache by source hash, generator identity, and prompt version. Keep source and summary embedding counts separate. A summary is layer 2 inferred material with source provenance; it cannot become a verified business rule merely because it was generated successfully.

Support enriching published chunks without fetching or reparsing. Make source retrieval exclude summaries by default. If summary retrieval is enabled for an experiment, resolve hits back to current authorized source artifacts and deduplicate them.

Bootstrap the optional cross-encoder separately using pinned local model files, safetensors, and no remote-code trust. Runtime loads only local artifacts. Rerank only authorized candidates, historically the best 40. Measure quality and latency before retention. The historical summary comparison reduced MRR by about 0.0056; the CPU reranker reduced recall to 0.933 and MRR to about 0.553 while taking about 24 seconds median. Both remain disabled.

Re-embedding reads existing published chunks, uses the model-keyed cache, publishes the target model atomically, and builds its model-specific index. Do not change the active query model automatically. A new embedding model does not require reparsing. Only enabled, configured 1024-dimensional models are supported by the implemented production schema. A 512-dimensional experiment requires separate storage and validation; it is not a configuration-only switch on a 1024-dimensional table.

```text
kb ingest --repo petclinic-rest --stage enrich --json
kb eval --variant ast-hybrid-summary --json
kb eval --variant ast-hybrid-rerank --json
kb reembed --model qwen3-embedding:0.6b --repo petclinic-rest --json
```

## 9 M5 additional chunkers and cross language impact

Add one chunker at a time. For each, author representative fixtures, observe a failing test, implement the parser, compare deterministic golden output, verify original-source citations, and bump its version when the transformation changes. Real corpus inspection must precede fixture assumptions. Never equate a low parser exception count with complete semantic coverage.

| Format | Main units | Link and correctness requirements |
| --- | --- | --- |
| TypeScript and Angular | Components, services, members, routes | Prove literal URLs; follow bounded imports and constants |
| OpenAPI | Operations, schemas, overview | Resolve references safely; preserve method and route identity |
| SQL DDL | Whole tables and related metadata | Columns, keys, indexes, comments; explicit unsupported failures |
| PL/SQL | Package specs, procedures, functions, triggers | Structural splits; bounded parser subprocess |
| Terraform | Resources, data sources, module calls, variables, outputs | Parse only; never execute infrastructure |
| YAML and properties | Key prefixes and profiles | Preserve profile context; configures links where provable |
| Markdown | Heading sections with heading path | Bound sections; exact natural-key mentions only |
| Avro and JSON Schema | Schemas and mapped topic cards | Producer, consumer, and schema relationships |
| Vendor PDF | Heading text and separate tables | Page citations; no library chatter on protocol stdout |

### Resolve what the source proves

Real Petclinic Java controllers implement generated API interfaces and lack direct mapping annotations. Bind them to OpenAPI operation IDs through proven interface and tag relationships. Record contract files as parser dependencies so a contract edit re-derives unchanged controller edges.

Real Angular services import environment constants and construct local URL variables. Resolve relative named imports, exported constant strings, flat literal objects, class fields, and proven local constants. Treat shadowing, mutation, let bindings, computed objects, spreads, ambiguous names, and imports escaping the repository as unknown. Track consulted modules even when missing so later changes trigger reevaluation.

API route keys differing only in parameter names represent the same route shape. A literal contract server path may establish a route alias from the client-visible prefix to the contract operation. Do not invent aliases from uncertain runtime configuration.

### SQL and Oracle data loss fixes

SQLPlus REM, PROMPT, and SET boundary commands caused valid CREATE TABLE statements to disappear in an apparently successful parse. Mask recognized command lines while preserving character offsets, CRLF, quoted identifiers, ordinary strings, Oracle alternative literals, national nq literals, PostgreSQL dollar literals, and explicit PostgreSQL escape strings. An Oracle string ending with a backslash must not swallow the following declaration under an incorrect escape rule.

GENERATED BY DEFAULT AS IDENTITY is valid SQL, not a generated-file exclusion banner. Unsupported DDL must raise a fixed sanitized error rather than return SQLGlot's generic-command fallback and silently omit the table. Disable parser diagnostics that print source excerpts. Regression tests must assert both whole declaration content and absence of source identifiers in captured logs.

The final bounded Oracle ingestion covers one Customer Orders file with seven complete table definitions plus metadata, totaling 11 chunks. It does not prove support for the whole Oracle sample repository. SQL and PL/SQL are parsed as data and never executed.

### Public corpus measurements

| Corpus and pinned commit | Attempts | Exceptions | Interpretation |
| --- | --- | --- | --- |
| utPLSQL 880b692838890e947ae2cf16ca23057da8d3b867 | 259 | 23 or 8.88 percent | 12 parser or resource failures and 11 indivisible oversized units |
| Terraform VPC b3abd6df2ecf052451a361ed55b8f06f8742a795 | 77 | 2 or 2.60 percent | Oversized complete and wrapper module calls |
| Oracle samples 6660bad68c07bd143430ace58565b3f727e17263 | 88 decoded SQL files | 16 or 18.18 percent | Unsupported syntax fails explicitly; another file is non UTF 8 |

Successful files may still contain no supported units. Record attempted, succeeded, unmatched, failed, and skipped counts separately. Inspect declaration inventories and known required units. The operational Terraform scope is five root files with 97 chunks, not all examples. These parser limitations remain work for a broader workplace corpus.

### Impact semantics and proof

Store relationships such as calls, contains, uses_type, implements, reads, writes, exposes, route_alias, calls_api, configures, schema_of, produces, consumes, and references. An impact query asks what depends on the starting artifact. Follow configures, exposes, produces, and schema_of forward; follow the remaining relationships against their stored dependency direction. Offer an explicit both-directions mode for exploration.

Use cycle detection, deterministic traversal, authorization at returned chunks, and citation deduplication. Expose a result limit and warn when reached; never silently truncate. On Petclinic the Angular client is six hops from the owners table. An undirected walk expands through a hub and reaches the cap too early; the directed walk historically returned the required path below 500 results.

```text
kb repo add https://github.com/spring-petclinic/spring-petclinic-angular.git --name petclinic-angular --branch master --groups public
kb ingest --repo petclinic-angular --json
kb impact "table:PUBLIC.OWNERS" --hops 6 --json
```

Verify that results include the entity, repository, controller, API GET owners operation, and Angular OwnerService.getOwnerById with original pinned citations. The historical Angular commit is 306b4dff711a3633ea512eb6e02ad783059a2aeb. All 30 extracted Angular calls resolved to indexed operations in the bounded corpus. The last recorded impact check returned 388 citation-bearing results; counts changed as parser corrections changed the corpus.

## 10 M6 read only MCP tools and agent acceptance

Expose six tools over stdio: search_code, get_symbol, find_dependents, get_api_contract, get_vendor_integration, and get_business_context. Keep their inputs bounded and structured. Search supports source types, repository, and result count. Symbol lookup returns all parts with authorized outline and inferred summary. Dependents returns relationships. API lookup resolves equivalent path shapes and visible controllers and clients. Vendor lookup respects registry pins. Business context ranks verified items first and labels inferred, draft, and stale material.

Read caller groups from trusted server launch configuration, never a tool argument. Run all lookup paths under the reader role. Missing and unauthorized keys must be indistinguishable. Do not return hidden registry values or network paths merely because a public edge exposes them. Join metadata to a visible chunk before returning it.

Keep stdout exclusively for the MCP protocol. Logs and sanitized errors go to stderr. Catch library advisories that print to stdout, notably PDF libraries, and assert an empty nonprotocol stdout in tests. Record exception types without source content or credentials.

Use the selected MCP SDK's official client to test startup, list tools, valid calls, malformed arguments, group denial, unknown keys, source filters, citations, and sanitized failures. Then connect a local tool-capable model. Validate three questions against pinned source: expected answer substance, correct tool choice, exact citation provenance, and no unsupported claims.

A historical vendor run returned a real adapter citation but omitted the remote error codes. It failed semantic acceptance. After instructions directed the model to pinned request and error documentation first, the answer correctly identified /v2/charges and AP-402, AP-409, AP-429, AP-500 with the tool-provided PDF citation. That rerun used three turns and about 214 seconds. A citation appearing in a tool result is necessary but insufficient evidence that the answer is correct.

### Client launch contract

Run kb serve-mcp as a subprocess with trusted KB_GROUPS, or execute that command inside the running application container with an interactive stdin and no terminal allocation. For WSL clients, use a fully quoted project path and the approved Python environment. For Docker, resolve the actual container name rather than assuming another project's fixed name. Provide separate client configuration examples for VS Code, Claude Code, and Claude Desktop in the newly authored repository.

No MCP tool should ingest, change access controls, merge rules, or run shell commands. Maintenance stays in the operator CLI. A workplace deployment must establish how a trusted launcher maps enterprise identity to groups before serving multiple users.

## 11 M7 vendor documents and reviewed context packs

Create fresh fictional fixtures at work: a vendor version 2 API, a differing version 3 API, a short version 2 error-code PDF with a table, an adapter, and a registry entry pinning version 2. Preserve vendor and version in natural keys. Ranked vendor answers use the pinned version; explicit key lookup may still inspect other versions. Verify both positive version 2 retrieval and exclusion of version 3 from ranked answers.

Create a separate context Git repository with a main branch and a domain selector defining repositories, packages, schemas, and optional entry points. Register only its approved main branch for verified context ingestion. Drafting reads evidence under the destination context repository's access groups so a broadly readable rules repository cannot launder restricted code.

The drafting workflow inventories entry points without an LLM, groups connected evidence, retrieves current source, generates structured rule candidates, verifies natural-key citations, and writes a draft branch. Group related evidence by owning class or capability so sorting does not separate controllers from their contracts. Bound prompts and split oversized groups structurally. Use layer 1 source and already verified layer 4 context as evidence; summaries may aid discovery but cannot be the only support for a rule.

Each candidate records its ID, domain, confidence, generator, prompt version, cited keys, cited commits, conditions, outcome, and exceptions. Statements without resolvable citations become open questions. Model confidence is not reviewer approval. A reviewer must inspect the source and correct or remove overclaims before merging.

On approved merge to main, ingest rules as layer 4 and derive reviewer identity and review time from the merge provenance. Compute verified or stale from aggregate hashes of the cited current parts. Moving a commit without changing cited content does not make a rule stale. Changing or retiring cited content does. Never trust a frontmatter status value to reset stale state on reparse.

```text
kb context-pack --domain owners
git diff main...pack/owners/DATE
kb sync --repo kb-context --json
kb context-pack --domain owners --restale
```

The sync shown here occurs after a deliberate human-reviewed merge. A draft branch is not automatically merged. In the personal build 18 owners rules were drafted, and some overclaimed behavior, including deletion semantics. The branch remains unmerged. Automated tests prove verification and staleness mechanics; a human-approved live pack is still a separate outstanding acceptance step.

For a safe demonstration, author a small reviewed rule from public source, verify every condition and exception, merge through the intended review path, ingest, then change one cited method in a disposable test repository. Assert that the rule becomes stale, unchanged cited content stays verified across commits, and restoring or reviewing new citations follows the intended workflow.

## 12 Chronological implementation record and lessons

M0 established managed Python, local Postgres and pgvector, configuration precedence, migration integrity, reader policies, doctor, artifact checks, and local worker staging. The first recorded integrated run passed 47 tests. Cold starts from the Windows mount led to moving runtime tools and data to Linux storage. The local network bridge was introduced without changing global firewall or WSL settings.

M1 connected real Git snapshots, scanning, Java parsing, headers, Ollama embeddings, loading, and cited retrieval. It reached 87 tests. Re-ingestion reused every vector, a planted fake token was redacted before embedding, and a failed run preserved the published generation.

M2 added keyword search, exact and approximate symbols, RRF, a 30-question frozen development set, fair source-overlap baseline scoring, corpus locks, and report provenance. It reached 108 tests. Unconditional hybrid failed the strict gate. Symbol gating improved development MRR without establishing held-out recall improvement.

M3 added queue ownership, committed claims, session locks, atomic incremental publication, NUL-safe diffs, force-push reconciliation, daily reconciliation, and bounded retries. It reached 133 tests. Live unchanged sync, reconcile, and one-shot watch generated zero embeddings.

M4 added structured generation, summary caches and provenance, an optional offline CPU reranker, and atomic model re-embedding. Measurements rejected enabling summaries and reranking. A stale local worker consuming memory caused generator startup failures; checking process ownership and arguments identified it without restarting global services.

M5 added the remaining parsers and links, then corrected real-corpus assumptions about generated controllers, imported Angular environments, route aliases, and path parameters. The early recovery baseline was 292 tests; the completed M5 run passed 346. Four missing parser goldens were added. Artifact aggregation fixed split parts flooding search. The directed six-hop impact path passed live. New source types also exposed retrieval regressions that remain visible in the record.

M6 added the six-tool MCP service, client launch configurations, protocol-clean output, authorization tests, and local agent acceptance. M7 added vendor pins, PDF tables, registry visibility, context generation, citation validation, and derived staleness. The combined milestone run reached 380 tests, followed by an independent 381-test continuation baseline.

The continuation measured utPLSQL, Terraform, and Oracle parsing; fixed SQLPlus command masking and generated identity detection; rejected SQLGlot generic-command data loss; narrowed operational public-corpus scopes explicitly; corrected Docker bind-mount Git trust; populated Docker vendor data; reran local vendor semantic acceptance; and strengthened source and wheel checks. Additional literal regressions were first reproduced as failures, then fixed. The final recorded historical suite passed 392 tests in 314.92 seconds, with lint, formatting, archive checks, Docker MCP, and live impact checks passing.

### Lessons to carry forward

- Inspect actual source and grammar node shapes before designing fixtures or accepting a parser draft. A plausible AST API can still be wrong.
- Preserve evidence of failures. Parser success with missing declarations is worse than an explicit unsupported-syntax error.
- Re-evaluate after adding source types. A Java-only question set is not a complete label set for APIs, config, docs, or business rules.
- Keep embeddings and publication separate. Cache reusable vectors before publishing; expose only a coherent generation.
- Keep content identity independent of location. Citation updates should not create unnecessary inference work.
- Verify both access and semantics. Authorized citations do not make a wrong business claim correct.
- Keep generated context behind human review. A valid JSON schema and plausible confidence value do not establish a rule.
- Quote paths and use one shell for file operations. A past unquoted cleanup split a path containing spaces and deleted tracked working files; restoration from the pushed commit prevented loss.
- Pin LF explicitly. Host Git line-ending conversion can break WSL scripts and golden files.
- In PowerShell, read task files as plain strings. Provider metadata attached to Get-Content output caused deep JSON serialization to stall; File.ReadAllText avoided it.
- Trust exact Git bind-mount paths only, including the corresponding .git paths where Git uses them. Do not apply a global wildcard ownership exception.
- Derive archive requirements from current source and migrations. Test missing modules, missing launch files, environment files, and build caches as negative cases.

### Local worker process

Use local Ollama workers for bounded implementation or test proposals where practical. The orchestrator defines contracts, reviews proposed files, and independently runs checks. Stage proposals under ignored build directories; never execute model-generated shell commands or apply arbitrary paths automatically. Record model identity, settings, timing, compilation results, accepted changes, and rejected proposals.

Historical drafts from gpt-oss 20b, Granite 3b and 8b, and qwen2.5-coder 14b needed substantial corrections or rejection. Failures included invalid validators, wrong library APIs, assumed-success checks, syntax errors, incorrect archive layouts, and literal-corrupting SQL helpers. Qwen 27b failed CUDA initialization on this machine. The record does not support claiming an accepted autonomous local implementation worker. Local tool-using agents were more successful, though slow and still subject to semantic review.

Use narrow pure-function contracts with known input and output examples and actual API facts. Have the worker propose tests as well as implementation, but keep independent tests that the worker cannot satisfy by merely mirroring its own implementation. Do not silently replace a requested local worker with a cloud agent. If a proposal fails, record the failure and identify orchestrator corrections explicitly.

## 13 Daily operations and release reconstruction

Start the approved local services, wait for database recovery and health, then check model connectivity from the application's actual network namespace. A running container is not a ready database. After an unclean stop, allow Postgres recovery to finish rather than deleting the volume. Confirm the exact test database before starting destructive fixtures.

Run doctor, init, one repository sync, one cited query, and a one-shot worker check before starting the permanent watcher. Use separate owner and reader secrets. Keep runtime logs to command metadata, counts, durations, error types, and sanitized state; never log source bodies or secrets at info level.

Create newly authored wrappers for locked offline command execution and full tests. The historical wrapper set UV_PROJECT_ENVIRONMENT to Linux storage and TIKTOKEN_CACHE_DIR to an explicitly bootstrapped cache. Its full-suite wrapper required KB_TEST_DB_URL and explicitly opted into disposable database use. Recreate the behavior rather than copying these scripts.

```text
Commands after the new CLI and tests exist
kb init
kb doctor --json
pytest tests/unit -q
pytest tests/integration -q
ruff check src tests scripts
ruff format --check src tests scripts
git diff --check
uv build --offline
```

For integration tests, supply the new suite's explicit disposable URL and consent flag; confirm that the suite refuses to start otherwise. A workplace test password should come from approved local secret handling, not this document. The personal prototype's development credentials are deliberately not a workplace configuration.

### Release contents and exclusions

Independently build the wheel and source archive. Verify all implementation modules, numbered migrations, default configuration, scanner policy, generated-parser notices, public fixtures, corpus/evaluation inputs, bootstrap scripts, container launch inputs, and MCP client examples. Historical final verification covered 71 Python modules and three migrations; derive new counts instead of copying them.

Reject environment files beyond the intentional example, credentials, local profiles, build directories, model data, virtual environments, worker transcripts, raw source snapshots, caches, and private draft context. Add negative archive tests by injecting an environment file or removing an implementation module. Compare archive contents to the current tree and record hashes after the evidence record is final.

Read-only bind mounts require explicitly trusted worktree and Git paths. Do not copy an entire context repository merely to make a demo work: inspect the intended public files, create a minimal approved seed, and leave unreviewed branches and history outside the deployment. The original Docker seed contained only a public README and domain selector; it did not contain the unreviewed rule branch.

Do not reset with volume deletion unless the operator intends to erase every database sharing that volume. Export and verify recoverability through approved backup procedures before any destructive maintenance. The prototype is not evidence of a tested enterprise backup or disaster recovery plan.

## 14 Rebuild acceptance checklist

Complete the following in order and record actual commands, evidence paths, limitations, and the next milestone after each step. Stop feature expansion when a milestone's mandatory behavior fails; keep the failed metric visible while investigating.

1. M0: real doctor checks pass, migrations are repeatable and atomic, and the restricted reader denies unset and unauthorized groups and all writes.
2. M1: a pinned public Java repo is scanned before model use; whole-unit citations are valid; repeat ingestion creates zero embeddings; a planted fake token never reaches the embedder.
3. M2: frozen baseline, vector, unconditional hybrid, and symbol-gated results are recorded on the same generation. The strict gate fails loudly unless unconditional hybrid recall exceeds both baselines.
4. M3: the one-method, whitespace, insertion, deletion, rename, force-push, crash, retry, concurrent-owner, and unrelated-repository cases pass against real Git and Postgres.
5. M4: summary and reranker measurements are recorded, rejected features stay off, and failed re-embedding exposes no partial target model or implicit active-model switch.
6. M5: every added format has authored fixtures, observed failing tests, deterministic goldens, size limits, original citations, and reported unsupported inputs. The six-hop table-to-Angular path passes without silent truncation.
7. M6: the official client sees six tools, protocol stderr/stdout are correct, unauthorized calls disclose no hidden data, and three real agent answers pass citation and semantic checks.
8. M7: vendor ranked retrieval respects the active pin, a deliberately reviewed rule loads as verified, and changing cited content marks it stale without a commit-only false positive.
9. Release: locked offline startup works after bootstrap; archives contain all runtime inputs and no secrets or generated runtime state; a fresh environment reproduces the checks.

### Work remaining for full acceptance

The immediate product milestone is M2 quality closure: establish separate held-out evidence and demonstrate the specified unconditional hybrid recall improvement without changing the frozen gate. Broad parser coverage, live human context-pack review, and enterprise security and operational decisions remain separate work. They cannot be closed by a passing unit suite or by this document.

## 15 Prompts for an approved workplace coding agent

Use one milestone per task. The following prompts describe work to author independently; they do not refer to importing a personal repository.

### Foundation prompt

Build only M0 of the attached architecture. Create a Python 3.12 package and kb CLI, configuration validation, local pgvector Postgres setup, checksummed serialized migrations, an owner connection and restricted reader connection, and real doctor probes. Write tests for repeated and concurrent init, migration rollback and modification, deny-by-default groups, write denial, and sanitized errors. Separate bootstrap downloads from runtime. Use local Ollama workers for bounded proposals where practical, stage them for review, and report independently run results. Do not proceed to parsing until these tests pass.

### Parser prompt

Build only the selected format's chunker against the shared chunk and edge contracts. Inspect representative approved public source and the installed parser API first. Write fixtures and an observed failing test before implementation. Preserve whole structural units, original citations, deterministic natural keys, literal-sensitive content hashes, and a hard 1500-token bound with explicit unsupported-unit failure. Record parser omissions and golden diffs. Do not call a model during parsing and do not log source content.

### Sync prompt

Build only M3 using the existing tested ingestion stages. Prove atomic publication, cached-vector retry, NUL-safe Git diffs, force-push reconciliation, per-repository session ownership, bounded retries, and cross-file dependency re-derivation. Run behavioral tests against disposable Git repositories and an explicitly supplied test database. No model call may hold a write transaction open. Record any failure with the previous watermark and visible generation.

### Retrieval prompt

Build a reproducible M2 comparison on frozen source-derived labels and a locked corpus generation. Keep vector, unconditional RRF, and exact-symbol-gated hybrid as distinct variants, collapse split artifacts, enforce the reader role throughout, and record effective settings and ranked citations without source bodies. Do not alter ground truth or acceptance thresholds to pass. Create a separate held-out set before choosing new retrieval settings. A failed strict recall gate must remain a failing exit code.

### Final handoff prompt

After implementing the authorized milestones, run the meaningful unit and real-service tests, doctor, lint, formatting, artifact inclusion and exclusion checks, MCP protocol checks, and cited agent acceptance. Update build status and learnings with actual commands and results. List unresolved quality, parser, security, human review, and operational work explicitly. Do not merge generated rules or claim production readiness on a user's behalf.

## 16 Evidence provenance

The historical figures in this guide come from the project's immutable local build specification and its November 11 to 12 build-status, learnings, and runbook records, checked against configuration, migrations, dependency declarations, public-corpus manifest, and local acceptance reports. Development evaluation labels and corpus locks are separate tracked inputs; detailed runtime reports remain ignored local data.

Public reconstruction references are the official projects for Ollama, pgvector, tree-sitter-language-pack, SQLGlot, ANTLR grammars, the selected MCP Python SDK, PyMuPDF, and sentence-transformers; the approved package versions and licenses must be checked in the workplace dependency review. Public source examples are spring-petclinic/spring-petclinic-rest, spring-petclinic/spring-petclinic-angular, terraform-aws-modules/terraform-aws-vpc, utPLSQL/utPLSQL, and oracle-samples/db-sample-schemas. Their recorded pins and bounded ingestion scopes appear above. No personal repository access is required to use the contracts and checks in this guide.

## 17 Final workstation verification on November 13

The final handoff work restored Docker Desktop, allowed Postgres to finish recovery, restarted the WSL loopback bridge in a persistent session, and checked the actual endpoints. An initial full-suite attempt before bridge readiness produced 317 unit passes and 75 integration setup errors; it is not accepted as a passing validation run. The standalone unit run passed all 317 tests. Both WSL and Docker doctor subsequently passed all 10 checks against the actual configured Qwen embedding and generation models.

After service readiness was established, the complete suite passed all 392 tests in 308.61 seconds, with the 75 real-database integration cases included. Ruff checks passed, all 126 checked files were already formatted, and the Git whitespace check passed. This run confirms the current implementation's tested behavior; it does not override the separate failing retrieval gate or outstanding human review.

The official MCP client listed all six tools and verified the version 2 registry, documents, visible adapter, citation-bearing search, and exclusion of version 3 from ranked vendor results. Protocol stderr was empty. A new depth 6 impact walk returned 388 cited results below the 500-result bound, including the Owner entity, repository, controller, operation, and Angular service.

The frozen evaluation ran all four variants on the same locked corpus. It returned a failing exit code for the strict recall gate, as required: baseline recall 0.9000, vector 0.9667, unconditional hybrid 0.9000, and symbol-gated hybrid 0.9667. No retrieval defaults, question labels, source scopes, or thresholds were changed. The next quality milestone remains a separately evaluated improvement, with held-out questions prepared before selecting new settings.

A local qwen2.5-coder 14b worker supplied a bounded handoff review in about 173 seconds. Its generic checklist and its incorrect suggestion about disabled optional features were not applied. The final guide was authored and checked by the orchestrator against the implementation record. Worker responses and test output remain local ignored evidence, not email attachments.
