# Workplace code knowledge base implementation guide

Architecture contracts implementation steps and lessons learned

Updated November 14 2026

## 1 Purpose and current result

This guide describes how to build a local code knowledge base in a new workplace environment. It covers architecture, implementation contracts, milestone order, tests, operations, failure diagnosis, and release evidence. It is self-contained design guidance: it does not require access to the original workstation, personal Git repository, private projects, helper scripts, or generated data. Author or obtain implementation assets through approved workplace channels.

The reference implementation built milestones M0 through M7: source ingestion, structure-aware parsing, vector and keyword search, incremental updates, a links graph, a read-only MCP interface, vendor version pinning, and context-pack drafting. Later work added shared structural splitting, Python, Kotlin, JavaScript, large HTML templates, static SQLite declarations, conservative Python binding resolution, and offline paired evaluation diagnostics. Optional summaries and a CPU reranker were measured and left disabled.

The latest recorded complete regression run passed 568 tests, including 81 real-database cases. That result does not close retrieval acceptance: unconditional hybrid has not beaten vector-only Recall at 10 on the frozen development set. A later upstream update also exposed a separate reproducibility defect: evaluation repositories follow branch heads instead of enforcing the locked commit, so the live evaluation currently refuses the mismatched corpus. Explicit commit pinning is required next and is not implemented. Section 17 separates the latest evidence from earlier measurements; sections 19 and 20 give the correction tests and remaining sequence.

Use the contracts to implement and test one milestone at a time. Reproduce the behavioral checks on the new environment; historical counts and timings are reference evidence rather than acceptance results for the rebuild. The validated scope is a local workstation and public test repositories. Multi-user authentication, high availability, enterprise authorization, operational recovery guarantees, and production load require separate design and validation.

### What to take into the workplace

Use this guide and approved public references as the starting inputs. Obtain dependencies, repositories, grammars, and model weights through workplace-approved channels, and create new credentials. Keep personal environment files, database dumps, source snapshots, worker transcripts, caches, and unrelated Git history out of the rebuild. Record licenses and model-use conditions with the selected inputs.

Command examples specify the interface the new implementation should provide. They are runnable only after the corresponding CLI and fixtures exist. Repository names such as petclinic-rest and the fictional vendor acme-pay are public test examples. Replace paths, endpoint addresses, group names, model choices and deployment names with the new environment's recorded values. This guide contains no pipeline implementation bodies, credentials or private source.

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
| Language extensions | Python, Kotlin, JavaScript, HTML and SQLite adapters | Regression and local compatibility checks passed within stated limits |
| R1 | Python binding precision and import dependency tracking | Complete; negative cases and real sync checks passed |
| R2 | Offline paired evaluation diagnostics | Complete; compatible saved runs compared and incompatible runs rejected |
| Evaluation commit pins | Enforce frozen source revisions across ingest and watcher | Required next; not implemented |

### Workplace input worksheet

Fill this out before implementation so scripts and prompts do not inherit workstation assumptions.

| Input | Record for the new build |
| --- | --- |
| Execution layout | Linux, WSL plus host services, or containers; actual network namespaces |
| Storage | Workspace root, runtime data root, environment, scanner and model cache locations |
| Database | Host, port, owner and reader secret references, application database and disposable test database |
| Models | Embedder and generator identifiers, downloaded digests, dimensions, context limits and hardware budget |
| Source policy | Approved repositories, licenses, groups, inclusion scope, branch-following versus fixed revision |
| Evaluation | Corpus commits, label hashes, development and held-out sets, variant definitions and acceptance gate |
| Publication | Parser and scanner policy identities, model identity, generation and watermark rules |
| Operations | Startup order, watcher owner, logs, retention, backup and restart procedures |
| Review | Who approves context rules, handles quality failures and accepts release evidence |

Choose one operating layout first. Add a second only with separate data and explicit verification; two deployments on one host must not share mutable index state accidentally.

## 2 Architecture and deployment choices

The system has six main runtime components: a Git source adapter, a staged filesystem object store, deterministic parsers, local model adapters, PostgreSQL with pgvector, and a read-only MCP server. A CLI coordinates ingestion and updates. A database-backed job queue serializes work per repository. A watcher polls registered repository branches.

The ingestion path is pinned Git commit to immutable snapshot, secret scan, deterministic chunks and edges, optional enrichment, embeddings, then atomic database publication. The query path is an authorized reader connection, query embedding when needed, candidate retrieval, artifact deduplication, optional reranking, and citation rendering. Models do not decide source access permissions.

Keep provider interfaces explicit: SourceRepo for Git operations, ObjectStore for staged files, Embedder for vectors, Generator for structured text, Reranker for optional candidate ordering, and JobQueue for ownership and retries. The local build uses filesystem storage, Ollama, and Postgres. These contracts permit future adapters, but this record does not establish that cloud backends are implemented or validated. Bedrock stays disabled unless separately authorized and implemented.

If the workplace target is the AWS design from the original requirements, preserve these boundaries: approved Bitbucket access replaces public Git cloning; S3 replaces the filesystem object store; Step Functions, Fargate, and SQS can replace the local CLI and queue orchestration; an approved Bedrock embedder or generator replaces Ollama; and Aurora PostgreSQL with pgvector replaces the workstation database. Keep the chunk, citation, publication, and authorization contracts stable. Recheck model dimensions, query instructions, ranking, identity, and network behavior for each replacement. The local results validate the pipeline's behavior, not the quality or operational readiness of those unbuilt adapters.

### Two operating layouts

The first layout uses Python in WSL, Postgres in Docker, and Ollama on Windows. Keep the Python environment, scanner, clones, and generated runtime data inside the Linux filesystem. A source checkout may remain on a Windows drive, but putting high-volume runtime files there caused slow startup and scanner timeouts.

The second layout runs the CLI and watcher in Docker alongside Postgres, reaching Windows Ollama through host.docker.internal. Use separate application data and a separate database for this layout. In the prototype the WSL database is kb and the Docker application database is kb_app. They share a Postgres container, so deleting the Postgres volume destroys both databases. Never treat compose down with volume deletion as an application-only reset.

Check actual OS, networking mode and occupied ports before selecting endpoints. A WSL NAT deployment may need an explicit loopback bridge to a host model service or database; a container deployment may reach the host through host.docker.internal. Treat a bridge as an optional layout-specific component. Document its listener addresses, destination ports, owner and restart procedure, then test both model and database access from the actual runtime. Do not change global networking settings to solve an unverified endpoint problem.

### Local resources and versions

| Component | Recorded choice | Reconstruction guidance |
| --- | --- | --- |
| Workstation | Reference GPU had 16 GB VRAM; host had 32 GB RAM | Measure VRAM, RAM, concurrent models and cold starts locally |
| Python | Managed 3.12.16 in the project environment | Pin the workplace interpreter and lock dependencies |
| Postgres | 17.10 in the existing deployment | Pin a supported patch release and image digest at work |
| pgvector | 0.8.2, image tag 0.8.2-pg17 | Verify extension version after startup |
| Embeddings | qwen3-embedding 0.6b, 1024 dimensions | Record actual model digest as well as tag |
| Generator | qwen2.5-coder 14b, 8192 context | Keep generation optional and bounded |
| Local tool agent | gpt-oss 20b | Historically needed 2 to 5 minutes per question |
| Later coding worker | qwen3.6 27b coding | Some narrow proposals passed review; larger model does not imply correctness |
| Secret scan | gitleaks 8.30.1 | Verify download checksum during bootstrap |
| Package manager | uv 0.13.7 | Bootstrap separately; runtime uses locked offline resolution |
| Reranker | BAAI bge-reranker-v2-m3, CPU | Optional; rejected for the measured workload |

These are recorded implementation inputs, not a claim that they are the newest or universally suitable releases. A workplace rebuild should create its own approved version manifest and rerun the same acceptance tests after substitutions.

## 3 Start from an empty workplace repository

Create the new repository on approved infrastructure. Preserve an immutable requirements document, a separate build-status log, an operations runbook, and a learnings file. Exclude credentials, generated data, model caches, virtual environments, downloaded binaries, transcripts, test output, document exports and distribution archives from version control. Track the document sources. Pin shell-script and authored fixture line endings to LF.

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

Design a distinct optional fixed-commit setting for evaluation sources. Branch name, published watermark, and corpus-lock assertion are different concepts: a lock assertion can reject drift without preventing it. A fixed source must resolve the same target in ingest, sync, reconcile, queue execution and watcher startup. This contract is a required rebuild improvement; the reference implementation has not implemented the setting. Do not invent a working --commit flag in operating instructions until the new CLI supports and tests it.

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
kb repo add https://github.com/spring-petclinic/spring-petclinic-rest.git \
  --name petclinic-rest --branch master --groups public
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

The reference implementation now provides offline paired comparison (`kb eval-compare BASELINE CANDIDATE`). Recreate it with the report contract in section 19: recompute metrics from rows, report per-type metrics, gains, losses, rank changes and shared misses, and reject incompatible inputs. Its output and errors contain no hits, source or configuration values. Keep the evaluated corpus at its locked commit: tracking a moving branch makes the frozen comparison unrunnable when upstream changes. Explicit source pinning remains a required follow-up, distinct from the completed comparison command.

## 7 M3 incremental sync and crash recovery

Implement the queue before the watcher. Enqueue work, claim it with a short committed transaction and SKIP LOCKED, then hold a session-level advisory lock for repository ownership during long model work. Use a separate short transaction for publication. Holding a database write transaction throughout inference creates avoidable locks and failure exposure. Bound retries, historically to three attempts. Deduplicate pending work while permitting one follow-up when an active job receives a newer update.

Resolve the repository's target revision and compare it to the published watermark. Branch-following sources resolve the fetched head; a future fixed-commit source must retain its configured commit regardless of branch movement. If the resolved revision is unchanged and publication policy and access groups are current, return without new embeddings. A same-commit policy or ACL change must still refresh publication correctly. If the old commit is not an ancestor of the new target, reconcile the entire tree by Git blob SHA. Parse NUL-delimited Git change records so spaces, Unicode, renames, and embedded newlines remain valid paths.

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
- Adding, deleting or introducing an ambiguous alternative imported module re-derives unchanged Python callers; link-only changes reuse existing embeddings.
- A parser or scanner policy change on the same commit refreshes publication. Reverting a policy after a crash must not validate the old generation through a leftover marker.
- A same-commit group change refreshes chunk and embedding access without publishing mixed permissions.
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
kb repo add https://github.com/spring-petclinic/spring-petclinic-angular.git \
  --name petclinic-angular --branch master --groups public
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

The sync shown here occurs after a deliberate human-reviewed merge. A draft branch is not automatically merged. In the reference build 18 owners rules were drafted, and some overclaimed behavior, including deletion semantics. The branch remains unmerged. Automated tests prove verification and staleness mechanics; a human-approved live pack is still a separate outstanding acceptance step.

For a safe demonstration, author a small reviewed rule from public source, verify every condition and exception, merge through the intended review path, ingest, then change one cited method in a disposable test repository. Assert that the rule becomes stale, unchanged cited content stays verified across commits, and restoring or reviewing new citations follows the intended workflow.

## 12 Transferable implementation and operating lessons

Keep the build log chronological, but organize the reusable guide by decisions and behavior. A new team needs to know what to reproduce, what failed, and what remains uncertain. A growing test count is useful evidence of a specific source revision; it is not a requirement that a fresh implementation have exactly the same number of tests.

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

Early broad drafts needed substantial corrections or rejection: invalid validators, wrong library APIs, assumed-success checks, syntax errors, incorrect archive layouts, and literal-corrupting SQL helpers. A later revision successfully used local workers for small import-candidate, scope-binding and route helpers after independent checks and concrete repair rounds. Another local model drafted evaluation tests and an implementation whose undefined helper and null-digest handling were corrected during review. This supports bounded local assistance with independent validation, not an assumption of autonomous correctness. A model failing GPU initialization in one configuration does not prove every model of the same size unusable; measure the actual selected model and offload settings.

Use narrow pure-function contracts with known input and output examples and actual API facts. Have the worker propose tests as well as implementation, but keep independent tests that the worker cannot satisfy by merely mirroring its own implementation. Do not silently replace a requested local worker with a cloud agent. If a proposal fails, record the failure and identify orchestrator corrections explicitly.

Make noninteractive worker arguments mandatory and fail immediately when task, model or output location is absent. Retain the raw response envelope before parsing the proposal. Bound context, output, retries and timeout; record actual duration and GPU offload settings. A small worker can run on CPU while model-serving resources are occupied, or use an explicitly selected GPU allocation when idle. Locality alone does not make every prompt suitable for the model or machine.

Validate the test harness itself. One helper checker treated a None return as success and hid real failures; require the expected explicit result and test the checker's rejection paths. Re-run affected acceptance decisions after repairing the harness. Passing a worker-authored test does not replace independently authored behavioral checks.

### Environment and process diagnosis

| Symptom | Check before changing the system | Transferable lesson |
| --- | --- | --- |
| Slow scanner or imports | Runtime environment and binary location | Keep high-volume runtime files on the native Linux filesystem in WSL |
| Integration setup errors | Database recovery, listener, bridge and actual URL from the test process | Process startup is separate from service readiness |
| Model cold-load timeout | Exact worker processes, RAM and VRAM use, local model response | A stale project worker can starve inference; identify ownership before stopping anything |
| Task serialization stalls | Plain string versus PowerShell provider metadata | Read model task files with File.ReadAllText before JSON serialization |
| Nested shell command behaves unexpectedly | PowerShell substitution, path conversion and quoting | Put multi-step work in a script; use one shell for file operations |
| Git rejects a read-only mount | Worktree and actual .git path ownership | Trust only explicitly configured paths; avoid wildcard trust |
| Changed source has no runtime effect | Installed module path and image build inputs | A bind mount does not replace an already installed package |
| CLI returns quickly after ingest | Job ID, claim state, finish time and publication | Queue submission time is not ingestion throughput |
| Apparent CRLF or citation defect | Raw bytes and actual pinned fixture lines | Verify the problem before changing source or normalizing fixtures |

For file operations, quote paths, preserve NUL-delimited inventories and verify resolved targets before recursive moves or deletion. Detect line endings from bytes instead of a shell-dependent pattern. Avoid constructing shell commands from serialized JSON. Keep literal escape sequences intact when writing code through multiple shells. Check repository authentication before an authorized push, and never expose credentials while diagnosing it.

### Retrieval and coverage diagnosis

Source filters can change usefulness more than an extra ranking stage. In a public application demonstration, numerous configuration translations competed with code; a code filter improved a five-question smoke check from four to five correct top-five hits. That small sample is diagnostic evidence, not general retrieval acceptance. Measure filtering or intent routing as separately named experiments and retain the frozen unfiltered comparison.

Use exact relevance criteria. An accessor in a relevant class is not evidence for a question about the class's validation annotations. Count graph endpoint references separately from endpoint keys with indexed contract chunks. Record matched files emitting zero units separately from exceptions and unmatched files. A parser with no exceptions can still miss the core implementation language or silently omit declarations.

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

Independently build the wheel and source archive. Verify all implementation modules, numbered migrations, default configuration, scanner policy, generated-parser notices, public fixtures, corpus/evaluation inputs, bootstrap scripts, container launch inputs, and MCP client examples. The latest reference check covered 79 modules and three migrations; derive new counts from the release tree instead of hard-coding them.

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

First implement explicit evaluation commit pins and restore the locked snapshot so the existing gate can run again. Then pursue M2 quality closure with independently labeled held-out evidence and the specified unconditional hybrid recall improvement, keeping the frozen gate unchanged. Kotlin/JavaScript resolved links, unsupported SQLite forms, broader legacy parser coverage, live context-pack review, and enterprise security and operations remain separate milestones. A passing unit suite does not close these items.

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

The reference figures in this guide cover November 11 through November 14, 2026. They come from the immutable build specification, build-status, learnings, runbook and revision records, checked against configuration, migrations, dependency declarations, public-corpus manifests and local reports. They are reported historical evidence; this documentation update does not claim to have rerun the pipeline suite. Development labels and corpus locks are separate tracked inputs. Detailed runtime reports and worker transcripts remain local ignored data rather than workplace handoff attachments.

Public reconstruction references are the official projects for Ollama, pgvector, tree-sitter-language-pack, SQLGlot, ANTLR grammars, the selected MCP Python SDK, PyMuPDF, and sentence-transformers; the approved package versions and licenses must be checked in the workplace dependency review. Public source examples are spring-petclinic/spring-petclinic-rest, spring-petclinic/spring-petclinic-angular, terraform-aws-modules/terraform-aws-vpc, utPLSQL/utPLSQL, and oracle-samples/db-sample-schemas. Their recorded pins and bounded ingestion scopes appear above. No personal repository access is required to use the contracts and checks in this guide.

## 17 Latest reference validation and remaining limits

| Area | Latest recorded evidence | Meaning for a workplace rebuild |
| --- | --- | --- |
| Full regression | 568 passed in 367.88 seconds; 487 unit and 81 database tests | Re-run equivalent behavior against the new implementation and disposable database |
| Focused completion recheck | 117 Python-link, evaluation and CLI tests passed | R1 and R2 are complete rather than pending proposals |
| Static checks | Ruff lint, formatting and Git whitespace checks passed | Protect authored fixtures from source autofixes |
| Package checks | Offline wheel/source build; 79 modules and three migrations verified | Derive inclusion requirements from the actual release tree |
| Runtime checks | Docker and WSL doctor each 10 of 10; installed files matched checkout | Check the installed package, not just the source directory |
| Publication policy | Registry version 23; five Docker and six WSL repositories current | Refresh policy after parser changes and reuse content-identical vectors |
| Retrieval quality | Strict M2 recall gate remains unmet | Implementation tests and doctor do not prove rank quality |
| Live frozen evaluation | Refuses corpus mismatch after upstream branch movement | Add enforced commit pins before treating the gate as reproducible |
| Reviewed context | Draft generated; live review branch unmerged | Human verification remains an independent step |

The registry number, repository count, module count and timings identify the reference evidence only. They are not constants to embed in the new system. Earlier 392-test and 451-test runs describe earlier implementation phases. The most recent recorded full suite is the 568-test run; no subsequent pipeline behavior change was recorded before its focused completion recheck.

The last comparable frozen runs measured baseline Recall at 10 of 0.9000, AST vector 0.9667, unconditional hybrid 0.9000, and symbol-gated hybrid 0.9667. They predate the live corpus drift and remain usable for compatible offline comparison. Do not claim these measurements describe the newer branch-head index.

## 18 Extending language coverage through shared structure

The language gap was in pipeline integration. The already pinned Tree-sitter bundle could load Python, Kotlin and JavaScript grammars, but the registry did not dispatch those file types into the chunk, hash, citation, graph and publication contracts. An AST is a representation of syntax produced by a language grammar. The cAST approach supplies a reusable recursive split and merge algorithm; each language still needs a grammar and an adapter. Grammar availability does not establish complete parsing or semantic graph coverage. The public algorithm reference is https://arxiv.org/abs/2506.15655.

### Reconstruction steps in the order implemented

1. Inventory file extensions in a pinned, approved source snapshot. Run the secret gate first. Count matched files, files emitting chunks, unmatched files, exceptions, source definitions and emitted units separately. A document-only success can conceal a missing implementation language.
2. Write authored fixtures and an observed failing test for a shared range engine. Adapt concrete syntax nodes to nonempty byte ranges and ordered children. Assign comments and whitespace gaps to adjacent children so splitting preserves every original byte. Recursively divide an oversized node, then greedily merge adjacent ranges toward the soft target. Include all headers and repeated context when checking the hard token budget. Preserve an intact child that fits the hard bound. Reject a terminal node that cannot fit; never truncate it. Bound input size and tree depth, and sanitize failures.
3. Give a local worker a narrow packing contract with exact examples for gaps, overlapping ranges, soft budgets and byte preservation. Review its proposed file before applying it. In this run local Qwen 14b ignored the merge budget and accepted disconnected ranges; independent tests rejected the proposal. The orchestrator corrected the helper and validated the implementation. This remains evidence that local proposals require review, not an autonomous-worker success claim.
4. Register Python first. Parse with Python AST for lexical definitions and with its concrete grammar for byte boundaries. Emit module and class outlines, functions, async and nested definitions, constants and executable module blocks. Keep definition keys independent of line numbers and commits. Remove function bodies from outlines so one ordinary method edit changes one embedding. Hash AST structure and comments so indentation changes remain significant while formatting alone reuses vectors. Retain original source ranges when a rendered outline or repeated signature supplies context.
5. Add conservative Python links from known modules and lexical call targets, record missing source dependencies for later re-derivation, and support literal Flask application routes. Test shadowed arguments, local imports, enclosing writes, duplicate module names and wildcard imports. Apply generated-file exclusion during cross-file metadata extraction as well as dispatch. Omit unresolved receivers and unregistered Blueprint paths. Repeated module assignments need distinct identities. Ambiguous duplicate function identities fail explicitly. Resolve names through Python's scope chain: count lambda parameters, exception aliases, match captures, walrus and comprehension targets as bindings; evaluate decorators and defaults in the enclosing scope; never let a class body shadow its methods' globals; trust a module name only when it has exactly one binding. Link `self.method()` only from an undecorated instance method to a method bound once by `def`. Record root and `src/` module and package candidates for every dotted import prefix, and never fall back from an ambiguous module to its package. Emit Flask routes only for direct module-level functions with a single literal rule and known methods. Prove with real database sync tests that adding, removing or duplicating an imported module re-derives an unchanged caller with zero new embeddings.
6. Address oversized HTML separately. Keep the existing identity for small templates. Partition large templates through HTML nodes, injecting JavaScript or CSS structure into script and style text only when the corresponding grammar parses cleanly. Prove exact reassembly, Unicode preservation and original citation bounds. An invalid injected tree does not justify invented semantic structure.
7. Add thin Kotlin and JavaScript adapters over the same range engine. Register Kotlin source and Gradle Kotlin scripts, plus JavaScript, JSX and the common module extensions. Emit declaration and source units with containment; distinguish Kotlin overloads by parameter types. Retain JavaScript AST structure in hashes because a newline after return can change automatic semicolon insertion. Tag recovered syntax as parse_fallback rather than claiming a resolved declaration. Resolved Kotlin and JavaScript import, call and API graphs are still separate future work.
8. Parse embedded SQLite declarations explicitly. Require a sqlite3 import as the dialect signal and a standalone static string whose original spelling maps directly to its decoded value. Tokenize SQL to find statement boundaries without splitting literal semicolons; parse supported CREATE TABLE statements with the pinned SQL parser. Emit database chunks with the owning Python definition as parent and original Python line citations. Scope keys to the lexical declaration owner rather than claiming a known runtime database. Link foreign-key references only when the destination is proven in that scope. Omit dynamic SQL, escaped strings without exact mapping and unsupported declarations, and report coverage counters. Virtual table syntax needs an additional adapter; the official reference is https://www.sqlite.org/fts5.html. No SQL or application code executes during this process.
9. Run deterministic golden checks and real database tests before accepting the extension. Exercise the complete scan, parse, embed, publish, search and sync path with authored source. Prove zero new vectors on repeat, one vector for one ordinary method edit, no vectors for formatting alone, group denial, current commit citations and retention of the previous generation after a planted model failure. Keep the retrieval quality gate separate from parser tests.
10. Build and verify the wheel, source archive and Docker image with the new adapters. Rebuild the container image because a read-only source mount does not update its installed Python package. Re-parse published repositories under the new parser policy; reuse unchanged vectors and preserve atomic publication. Do not edit publication markers to bypass freshness checks.

### Measured coverage and limits

At the language-extension stage, the regression suite passed 451 tests in 355.81 seconds, including 373 unit and 78 real-database cases. The database tests exercise one-method embedding reuse for Python, Kotlin and JavaScript. The image was rebuilt with the generated-file exclusion fix, both runtime doctors passed, and policy refresh reused unchanged vectors. The later R1/R2 revision raised the complete suite to 568 tests, as recorded in section 17.

An isolated local compatibility audit of a Python server and an Android project produced 790 and 341 candidate chunks respectively. All 42 Python files, four JavaScript files, nine HTML templates, 18 Kotlin source files and three Gradle Kotlin scripts parsed without exceptions. Every candidate citation stayed within its original source file, all private ACLs propagated, and maximum embedding texts were 1354 and 727 tokens against a hard bound of 1500. The Android result includes 324 code chunks. These are compatibility measurements, not retrieval recall or semantic-link precision.

The server audit extracted 13 SQLite table declarations from seven candidate literals. Two virtual-table statements and one other CREATE statement remained unextracted and were reported. Their source remains in Python code chunks; they do not receive a fabricated database declaration. Dynamic expressions, escaped literal mappings, deeper runtime dispatch and unresolved graph links require explicit future adapters and tests. No private implementation bodies were sent to cloud AI, imported or executed, embedded, or registered in a shared public index. Temporary snapshots were removed, and both source checkouts remained unchanged.

The final acceptance record must retain these limits even when all regression tests pass. Universal language support, a measured retrieval improvement and enterprise readiness do not follow from registering additional grammars.

## 19 Reproducing the Python and evaluation corrections

These two correction milestones are complete in the reference implementation. Include their acceptance behavior in a workplace reconstruction rather than repeating the original defects. Use new authored examples and disposable repositories; no private application is required.

### Python binding and route precision

Treat name resolution as a proof obligation. Record every binding in the relevant scope before deciding that an imported name or receiver identifies a call target. Preserve supported ordinary imported calls, instance calls, nested calls and literal framework routes while omitting uncertainty. This is a deliberate precision tradeoff; it is not measured universal Python correctness.

| Case | Expected behavior and regression check |
| --- | --- |
| Lambda parameters, exception aliases and match captures | A shadowed import produces no call edge |
| Walrus targets, comprehension targets and conditional bindings | Do not reuse a same-named global target through an uncertain scope |
| Rebinding through global or wildcard imports | Omit affected uncertain targets, including writes outside the local function |
| Class body names | They are not enclosing lexical bindings for ordinary methods |
| Decorators and default arguments | Resolve calls in the enclosing scope where the header executes |
| Instance receiver | Link only an undecorated method with an ordinary self parameter to a method bound once by def; omit receiver or attribute rebinding |
| Static methods, class methods and decorated receivers | Do not assume that a parameter named self establishes an instance |
| Flask application | Require a proven absolute Flask import and an application assigned once |
| Flask route decorator | Require a direct module-level function, one literal rule and known methods; reject uncertain unpacking and methods on verb shortcuts |
| Positive retention | Keep ordinary imports, supported receivers, stacked literal routes and valid method aliases |

Cross-file dependency tracking must record possible future sources as well as the currently resolved source. For every dotted import prefix, record module-file and package-initializer candidates in both the repository root and the supported src root. For example, a prefix pkg.helpers has root and src alternatives for pkg/helpers.py and pkg/helpers/__init__.py, alongside candidates for earlier prefixes. Resolve relative candidates within the importing package, preserve valid repository roots with non-identifier directory names, and reject escaping paths. Apply generated-file and path exclusions before parsing dependency metadata as well as during normal dispatch.

If the longest module candidate is ambiguous, omit the link; do not fall back to its package and invent a plausible target. An ambiguous module contributes no symbols. Keep these integration checks:

1. Ingest a caller with a missing imported submodule. Add the submodule beside an existing package, then sync. The unchanged caller gains its proven link; only newly introduced content needs embeddings.
2. Remove that submodule, then sync. The caller loses the link without re-embedding its unchanged content.
3. Add a competing source-root module so resolution becomes ambiguous. The old link disappears. Remove the competitor and verify that the link returns with zero new embeddings.
4. Add an excluded generated dependency containing invalid Python. Metadata extraction must honor the exclusion and must not parse it.

Observe the failing assertions before implementing each correction. A graph policy version bump must refresh published links, while unchanged content hashes retain vectors. Verify graph results, citation commits, embeddings generated and reused, and the published watermark with real database tests.

### Offline paired evaluation diagnostics

The comparison command consumes two saved evaluation reports and needs no database, model service or source checkout. It diagnoses a ranking change; it does not execute searches, certify statistical significance or decide the strict acceptance gate.

```text
kb eval-compare BASELINE_REPORT.json CANDIDATE_REPORT.json --json
```

Validate each input before comparing. Require nonempty report provenance, positive run identity, a locked corpus, valid label and implementation hashes, index identity, embedding configuration, cutoff, question count and unique question IDs. Check question types, finite numeric values, nonnegative latency, binary hit values and reciprocal ranks consistent with ranks inside the cutoff. Booleans must not pass as numeric scores. A model_digest field, when present, must be nonempty; an explicit null is malformed.

Require equal label hash, corpus commits, indexed generation identity, embedding model and settings, cutoff, optional model digest, and question-ID-to-type mapping. Different pipeline hashes and variant names are allowed because the purpose is to compare a controlled implementation change on the same inputs. Reject a dropped question, changed type, incompatible corpus, different index or asymmetric digest provenance. Do not compare earlier index generations merely because the questions have the same names.

Recompute metrics from the question rows rather than trusting report summaries. Return overall and per-type metrics, deltas, gained hits, lost hits, improved ranks, regressed ranks and shared misses. Never echo source bodies, hit payloads, connection settings or arbitrary configuration in output or errors. Bound input file size; the reference CLI uses 20 MB. Use fixed sanitized malformed-input and incompatible-input errors.

Test both baseline and candidate validation independently. A test that mutates both sides together can conceal a compatibility defect. Include invalid latency, NaN and infinity, booleans, duplicate or missing questions, inconsistent reciprocal ranks, null digests, changed provenance, forged aggregate summaries and sensitive extra fields. Test actual CLI exit codes and absence of sensitive text.

On compatible saved reference runs, symbol gating preserved recall and improved MRR by about 0.036 through three exact-name rank improvements, with no lost hits. Unconditional hybrid reduced recall by about 0.067 and MRR by about 0.099 relative to vector, losing two questions. The lesson is to inspect which question types changed before choosing a ranking experiment. Those development results remain separate from held-out evidence.

## 20 Remaining milestones and their acceptance contracts

The following are planned work, not capabilities established by the preceding passing tests. Implement one bounded milestone at a time and record a separate decision for its acceptance.

### Enforced evaluation revision pins

Give evaluation repositories an explicit fixed-commit policy while preserving normal branch-following behavior for ordinary sources. Do not rely on the current remote branch temporarily matching a recorded SHA. Do not repair drift by changing the frozen labels or corpus lock.

Write tests first for initial registration, ingest, sync, reconcile, watcher startup, queued execution and retry after failure. Advance the upstream branch and verify that a pinned repository still publishes its configured commit, while an unpinned control follows the new branch. Cover unavailable commits, invalid revision values, force-pushed branches, policy changes on the same commit and pin changes with an atomic watermark. No failure may silently fall back to a newer head. Record the commit resolved by every entry path.

After enforcement exists, restore the locked evaluation source through the supported ingestion path, refresh its publication policy, and run the unchanged evaluation gate. Record a failed quality result honestly. This milestone restores reproducibility; it does not promise a retrieval improvement.

### Held out measurement and one retrieval experiment

Create independently labeled questions across the intended artifact types before selecting a ranking change. Keep the existing development labels and thresholds frozen and retain separate held-out results. Improve evaluation provenance with a deterministic implementation-file manifest and the actual embedding-model digest. These provenance improvements are still follow-up work; optional digest comparison does not prove that existing report generation captures a model's downloaded identity.

Change one ranking behavior per variant, such as lexical candidate construction or source-type routing. Measure aggregate results, per-type gains and regressions, latency and shared misses. Report the strict existing gate and the held-out result separately. A tiny smoke set or a useful exact-symbol result is insufficient evidence to accept unconditional hybrid.

### Language and legacy coverage

Add Kotlin and JavaScript import, call and API resolution one adapter at a time, with negative ambiguity fixtures, cross-file dependency tests and a manually checked precision sample. Structural containment already exists; resolved graph semantics require additional proof.

Persist SQLite coverage counters in normal ingestion reports, then add one supported CREATE form per fixture-driven milestone. Virtual tables require their own handling. Do not execute SQL to discover schema behavior. Broader PL/SQL, Oracle and oversized Terraform support likewise needs complete-unit checks and explicit unsupported cases; reducing exception counts by dropping syntax is unacceptable.

### Reviewed business context and workplace deployment

Have a person inspect source-backed rule conditions and exceptions before merging a live pack. Prove verification and staleness through the intended review path. Before multiple users or production workloads, resolve enterprise identity-to-group mapping, hidden graph traversal, source access policy, backup restoration, monitoring, concurrency and load requirements. These are separate acceptance areas rather than consequences of a successful local demo.

### Reusable agent task contract

For each implementation task, give the agent the milestone objective, allowed paths, existing interfaces, invariants, representative fixtures, required negative cases, local worker policy, allowed runtime services and exact completion checks. Ask for observed failures before fixes and independently executed checks afterward. Require a record of rejected worker proposals, orchestrator corrections, limitations and the next milestone. Preserve the original specification and existing unrelated changes. Keep downloads in bootstrap and Bedrock disabled unless explicitly authorized.

A suitable next task is: implement only enforced evaluation revision pins; preserve branch-following sources; write upstream-movement and watcher tests first; restore the frozen snapshot through normal publication; run the unchanged gate; record both reproducibility and quality outcomes. Do not combine that task with ranking tuning or new language links.

## 21 Release evidence and document maintenance

Make the handoff reproducible from tracked inputs. Each release record should identify the source commit, any uncommitted diff hash, dependency lock hash, interpreter and package versions, image digest, parser and scanner policies, corpus revisions, label hashes, embedding-model identity, effective variant settings and publication generations. Include actual commands, timestamps, exit codes, suite counts and evidence locations. Record skipped tests and missing services explicitly. Hash the built wheel, source archive and installed files against the same source snapshot.

Verify the installed package from inside each runtime: resolve its actual module location, compare hashes for changed modules and registry dispatch, then check publication freshness for every registered repository. A successful build command alone does not establish that the watcher is running the new image. Reconcile through the normal job path after a parser-policy change; unchanged content should reuse embeddings. Never rewrite freshness markers to bypass the policy.

Use this final release sequence after the authorized milestone checks pass:

1. Record the exact source state, including uncommitted changes. Preserve unrelated work. A dirty checkout must not be described as a reproducible committed release.
2. Check service readiness from the runtime, run doctor and initialization, and supply an explicit disposable test database for integration tests.
3. Run meaningful unit and real-service regressions, lint, formatting and whitespace checks. Protect authored parser fixtures from automatic rewrites. Re-run affected checks after a genuine implementation change.
4. Build archives offline. Derive required modules and migrations from source. Verify notices, fixtures, corpus inputs, defaults and launch files; exercise negative inclusion and exclusion cases.
5. Refresh the installed runtime, compare package hashes, and verify parser policy and coherent repository publication. Separate embeddings caused by upstream source edits from those caused by a policy change.
6. Run the official MCP client, access-denial cases, a cited impact path and semantic agent checks. Run the frozen retrieval gate on its exact locked inputs and preserve any failure.
7. Update the build log, learnings, operations runbook and portable guide. Record the next milestone and human review items. Do not claim the documentation refresh reran historical implementation checks.
8. Generate shareable documents from the updated source. Compare exported text with the source, scan for personal paths and credentials, inspect metadata, render every page and review the page images. An older Word or PDF export is not current simply because its filename is unchanged.

Keep the tracked Markdown as the authoritative portable source and generated exports in ignored output directories. Track a manifest linking source revision or document hash, export hash, build command and verification result. If a renderer is unavailable, state which format remains unverified and deliver a verified format. Do not mark visual QA complete based solely on successful text extraction.

For a new workplace implementation, write its own dated evidence section and preserve the reference measurements as labeled background. This keeps useful lessons while preventing historical passes, parser compatibility counts or model self-reports from becoming unsupported claims about the new build.
