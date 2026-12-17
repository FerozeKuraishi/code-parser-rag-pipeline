<p align="center">
  <img src="assets/wiki-01-hero-banner.svg" alt="Code Parser & RAG Pipeline — Architecture Wiki & System Blueprint" width="100%">
</p>

<p align="center">
  <a href="../README.md"><strong>← Repository Overview</strong></a> ·
  <a href="#part-i--high-level-architecture"><strong>Part I: High-Level Architecture</strong></a> ·
  <a href="#part-ii--detailed-architecture"><strong>Part II: Detailed Deep Dives</strong></a> ·
  <a href="visual-guide.md">Visual Guide</a> ·
  <a href="usage.md">Operations Guide</a> ·
  <a href="build-status.md">Measured Evidence</a>
</p>

---

> [!NOTE]
> **How to read this Architecture Wiki:** Start with **Part I** for the executive system context, the 4-layer epistemic trust model, and the 1-to-1 local-to-AWS Bedrock topology. Continue into **Part II** for module-level contracts, the 6-stage atomic ingestion pipeline, cAST structural splitting, PostgreSQL Row-Level Security (`RLS`), single-statement pre-RRF hybrid SQL, and operational state machines. Each section pairs a custom architectural blueprint with an expandable interactive Mermaid specification.

## Architecture Map

| Tier | Section | Core Questions Answered |
| :--- | :--- | :--- |
| **Part I · High-Level** | [1.1 System Context & Four-Layer Trust](#11-system-context--four-layer-trust-model) | What enters the pipeline, where trust boundaries sit, and how consumers query it? |
| **Part I · High-Level** | [1.2 Local GPU vs. AWS Cloud Topologies](#12-dual-deployment-topology-local-gpu-workstation-vs-aws-cloud) | How does the 16 GB GPU workstation build map 1-to-1 onto AWS Bedrock, Titan V2, S3, and Aurora? |
| **Part II · Deep Dive** | [2.1 Six-Stage Atomic Ingestion Pipeline](#21-six-stage-atomic-ingestion-secret-gate--vector-cache) | How do crash leases, `gitleaks` span redaction, PG-first vector caching, and `COPY` swaps work? |
| **Part II · Deep Dive** | [2.2 cAST Splitting & Cross-Language Graph](#22-lossless-cast-structural-splitting--cross-language-dependency-graph) | How are 15+ formats parsed whole and linked across 6 hops from SQL tables to Angular clients? |
| **Part II · Deep Dive** | [2.3 Relational Schema, HNSW & RLS Enclave](#23-relational-data-model-partial-hnsw--row-level-security-enclave) | How do `halfvec(1024)` partial HNSW indexes coexist with strict `kb_reader` Row-Level Security? |
| **Part II · Deep Dive** | [2.4 Pre-RRF Hybrid SQL & Context Lifecycle](#24-single-statement-hybrid-rrf-sql--context-pack-review-lifecycle) | Why collapse split parts *before* RRF ranking, and how does human-merged staleness tracking work? |
| **Part II · Deep Dive** | [2.5 Package & Module Responsibility Matrix](#25-python-package--module-responsibility-matrix) | How are the 84 Python modules organized inside `src/kb/`? |

---

## Part I — High-Level Architecture

### 1.1 System Context & Four-Layer Trust Model

<p align="center">
  <img src="assets/wiki-02-high-level-context.svg" alt="Part I — High-Level System Context and Four-Layer Trust Model" width="100%">
</p>

#### Five Non-Negotiable Architectural Invariants

| # | Architectural Invariant | Enforcement Mechanism in Code |
| :-: | :--- | :--- |
| **1** | **Whole structural units, never torn text** | `ParserRegistry` dispatches 15+ deterministic AST/grammar chunkers. Oversized declarations partition on concrete syntax boundaries (`structural.py`) and fail closed (`OversizeUnitError`) rather than silently truncating. |
| **2** | **Models never decide authorization** | Repository `acl_groups` are enforced inside PostgreSQL Row-Level Security (`kb_reader` role with `NOBYPASSRLS` and transaction-local `SET LOCAL kb.groups`). Unauthorized and non-existent symbols return identical empty results. |
| **3** | **Fail-closed secret gate before inference** | `GitSourceRepo.snapshot()` exports via `git archive` (ignoring working trees and symlinks), drops `*.pem`, `*.jks`, `*.p12`, `*.pfx`, `.env*`, runs `gitleaks`, redacts exact line/column spans (`span_redact.py`), and re-scans before parsing or embedding. |
| **4** | **Zero DB write transactions during inference** | `PostgresJobQueue` commits its claim and holds a session advisory lock while model calls execute; `load.publish()` opens a write transaction only at the end for a sub-second `COPY` temp-table swap. |
| **5** | **Epistemic provenance on every answer** | Every search and MCP hit is labeled **Layer 1 (`extracted`)**, **Layer 2 (`inferred` summary)**, **Layer 3 (`draft` rule)**, or **Layer 4 (`verified` / `stale` rule)** alongside an immutable `repo@commit:path#Lstart-Lend` citation. |

<details>
<summary><strong>🔍 Interactive Diagram — High-Level System Context &amp; Epistemic Trust Flow (Mermaid)</strong></summary>

```mermaid
flowchart LR
    subgraph Inputs["External Source Inputs"]
        GitRepos["Application Git Repos (Java, Python, Kotlin, TS, JS, SQL, HCL)"]
        VendorSpecs["Vendor API Specs & PDFs + Integration Registry"]
        ContextRepo["Domain Context Git Repo (kb-context)"]
    end

    subgraph Platform["Code Knowledge Base Platform (kb)"]
        Ingest["Ingestion, Secret Gate & Incremental Sync"]
        Parsers["Deterministic AST Chunkers & Link Extractors"]
        EvidenceDB[("PostgreSQL 17 + pgvector + pg_trgm + RLS")]
        MCP["Read-Only MCP Server & Query Engine"]
    end

    subgraph Models["Swappable Model Providers"]
        EmbedModel["1024-dim Embedder (Local Qwen3 0.6B or Bedrock Titan V2)"]
        GenModel["Structured Generator (Local Qwen2.5-Coder 14B or Bedrock)"]
    end

    subgraph Consumers["Human & Agent Consumers"]
        Agents["IDE & CLI Coding Agents (VS Code, Claude Code, Local Ollama)"]
        Devs["Engineers & Operators (kb CLI: search, impact, eval)"]
        Reviewers["Domain Reviewers (PR Merge Verifies Layer 4 Rules)"]
    end

    GitRepos -->|"Immutable git archive at pinned or branch SHA"| Ingest
    VendorSpecs -->|"Version-pinned specs & ruled PDF tables"| Ingest
    ContextRepo -->|"Merged main rules & domain.yaml scope"| Ingest
    Ingest -->|"gitleaks redacted snapshot"| Parsers
    Parsers -->|"Whole structural units + typed edges"| Ingest
    Ingest <-->|"Vectors & optional summaries"| EmbedModel
    Ingest <-->|"Structured JSON drafts"| GenModel
    Ingest -->|"Single-transaction COPY swap"| EvidenceDB
    Agents <-->|"6 read-only stdio MCP tools (KB_GROUPS fixed)"| MCP
    Devs <-->|"CLI queries & offline eval-compare"| MCP
    MCP <-->|"Query embedding"| EmbedModel
    MCP -->|"kb_reader role under RLS"| EvidenceDB
    MCP -->|"Draft branch pack/domain/date"| ContextRepo
    Reviewers -->|"Review & --no-ff merge"| ContextRepo
```

</details>

---

### 1.2 Dual Deployment Topology: Local GPU Workstation vs. AWS Cloud

<p align="center">
  <img src="assets/wiki-03-dual-topology.svg" alt="Part I — Dual Deployment Topology: Local GPU Build vs. AWS Cloud" width="100%">
</p>

> [!TIP]
> **Zero-Schema-Change Cloud Cutover:** Both `qwen3-embedding:0.6b` (local Ollama) and `amazon.titan-embed-text-v2:0` (Amazon Bedrock) emit normalized **1,024-dimensional** embeddings. `kb_embedding` stores `(chunk_id, embed_model)` composite primary keys with per-model partial HNSW indexes, allowing side-by-side `kb reembed` and `kb eval-compare` benchmarking before switching `embed.active`.

#### 1-to-1 Local-to-AWS Production Parity Matrix

| Architectural Boundary | Local Workstation Build (Active Default) | Target AWS Cloud Production (`providers.py` Swap) | Migration Impact |
| :--- | :--- | :--- | :--- |
| **Source Ingestion (`SourceRepo`)** | Public HTTPS & `--local` clones; `kb watch` branch poller; `pinned_sha` locks | Enterprise Bitbucket/GitHub + AWS Secrets Manager ephemeral `GIT_ASKPASS` + webhooks | **Unchanged** commit/line citations |
| **Artifact Staging (`ObjectStore`)** | `FSObjectStore` on Linux SSD (`raw/`, `chunks/`, `eval/`) | `S3ObjectStore` bucket prefixes; Postgres-first vector lookup avoids `N+1` S3 `GetObject` calls | **Unchanged** JSONL stage records |
| **Embeddings (`Embedder`, 1024-d)** | `OllamaEmbedder` (`qwen3-embedding:0.6b`, 1,024 dims, `Instruct:` query prefix) | `BedrockEmbedder` (`amazon.titan-embed-text-v2:0`, 1,024 dims, `normalize: true`, bounded thread pool / S3 Batch) | **Zero SQL changes** (`halfvec(1024)`) |
| **Structured LLM (`Generator`)** | `OllamaGenerator` (`qwen2.5-coder:14b`, JSON schema `format`, 1 retry) | Amazon Bedrock `Converse` API with forced Pydantic JSON tool schema (Claude / Nova) | **Unchanged** provenance columns |
| **Reranking (`Reranker`)** | `CrossEncoderReranker` (`BAAI/bge-reranker-v2-m3`, configurable `cpu`/`cuda`) | Amazon Bedrock `rerank` API (`amazon.rerank-v1:0` / Cohere Rerank) — keeps Fargate container slim | **Unchanged** `Reranker` protocol |
| **Vector & Graph DB (`sql/`)** | `pgvector/pgvector:0.8.2-pg17` in Docker (`kb` for WSL, `kb_app` for containers) | Amazon Aurora PostgreSQL 17 (`pgvector` + `pg_trgm` + identical `001`–`004` migrations & RLS) | **Unchanged** SQL queries & RLS |

---

## Part II — Detailed Architecture

### 2.1 Six-Stage Atomic Ingestion, Secret Gate & Vector Cache

<p align="center">
  <img src="assets/wiki-04-ingestion-pipeline.svg" alt="Part II — Six-Stage Ingestion, Secret Gate and Atomic Publication" width="100%">
</p>

#### Key Engineering Guarantees in the Ingestion Path
- **Crash-Recoverable Per-Repo Leases (`jobs.py`)**: Workers claim jobs with `FOR UPDATE SKIP LOCKED` and acquire a session-scoped `pg_try_advisory_lock(hashtext('kb-job:' || repo))`. If a worker container crashes mid-embedding, PostgreSQL automatically releases the TCP session lock so the next worker reclaims the job immediately; transient errors back off exponentially via `next_run_at`.
- **Enforced Commit Pinning (`pinned_sha`)**: Setting `kb repo pin --name <repo> --sha <40-hex>` locks ingestion, `sync`, `reconcile`, and `watch` to an exact revision. Rolling a drifted repo backward triggers non-ancestor `kb_file` blob reconciliation, restoring the frozen snapshot while reusing 100% of matching vectors from `kb_embedding`.
- **Coordinate-Targeted Secret Redaction (`span_redact.py`)**: Rather than running global `str.replace()` across a file (which can corrupt matching substrings inside valid identifiers on other lines), redaction targets the exact `StartLine`/`EndLine`/`StartColumn` window from `gitleaks`, preserves exact newline counts so citations never shift, and supports ISO-8859-1 `.properties` resources.
- **Postgres-First Content-Hash Vector Reuse (`embed/cache.py`)**: Before reading stage files or calling an embedding model, `prepare_vectors()` executes a single bulk query (`SELECT DISTINCT ON (content_hash) ... FROM kb_embedding WHERE embed_model = %s AND content_hash = ANY(%s)`). Unchanged methods—even across file renames, branch rollbacks, or repositories—reuse existing vectors in one SQL round-trip.
- **Post-Commit Policy Binding (`policy.py`)**: `publication.json` records SHA-256 digests of the `gitleaks` binary, `scan.py` + `span_redact.py`, `gitleaks.toml`, every parser module in `src/kb/parse/`, `corpus/repos.yaml`, and token budgets. The old marker is unlinked *before* `publish()` commits so an interrupted policy upgrade always forces a safe re-scan/re-parse while still reusing vectors.

<details>
<summary><strong>🔍 Interactive Diagram — Full End-to-End Ingestion &amp; Publication Sequence (Mermaid)</strong></summary>

```mermaid
sequenceDiagram
    autonumber
    participant W as CLI / kb-watch
    participant Q as PostgresJobQueue (kb_job)
    participant G as GitSourceRepo & gitleaks
    participant P as ParserRegistry & Policy
    participant C as VectorCache & Embedder
    participant DB as PostgreSQL (load.publish)

    W->>Q: enqueue(repo, kind) + claim()
    Note over Q: FOR UPDATE SKIP LOCKED + pg_try_advisory_lock(kb-job:repo), then COMMIT lease
    Q-->>W: Claim (session lock held, no open write txn)
    W->>DB: Read kb_repo (branch, watermark, pinned_sha, acl_groups), kb_file & current kb_chunk
    alt pinned_sha is set
        W->>G: resolve_commit(branch, pinned_sha)
    else branch-following repo
        W->>G: fetch & rev-parse origin/branch
    end
    W->>G: git archive(sha) -> drop *.pem/*.jks/.env* -> gitleaks -> span_redact.py -> verify 0 leaks
    W->>P: expand_dependencies(changed_paths) -> parse changed files -> build cross-file edges
    W->>C: prepare_vectors(chunks) -> bulk SELECT from kb_embedding -> embed only new hashes
    W->>DB: BEGIN + pg_advisory_xact_lock(repo) + COPY into ON COMMIT DROP temp tables
    W->>DB: Retire removed rows, swap per-file edges, mark_stale citations, advance watermark, COMMIT
    W->>P: Write publication.json (policy SHA-256 + dependency map)
    W->>Q: complete(claim) & release session advisory lock
```

</details>

---

### 2.2 Lossless cAST Structural Splitting & Cross-Language Dependency Graph

<p align="center">
  <img src="assets/wiki-05-cast-and-graph.svg" alt="Part II — cAST Structural Splitting and Cross-Language Dependency Graph" width="100%">
</p>

#### Supported Languages, Artifacts & Extracted Graph Edges

| Domain | Formats & Grammars | Extracted Semantic Units (`nkey`) | Emitted `kb_edge` Relationships |
| :--- | :--- | :--- | :--- |
| **JVM Backend** | Java / Spring Boot (`tree-sitter`), Kotlin & `.kts` (`tree-sitter`) | `java:<fqcn>#<method>(<types>)`, `kt:<path>#<Class>.<fn>(<types>)`, class outlines | `contains`, `calls`, `uses_type`, `implements`, `exposes`, `reads`, `produces`, `consumes`, `configures` |
| **Python & Embedded SQL** | Python 3 (`ast` + `tree-sitter`), static `sqlite3` DDL (`sqlglot`) | `py:<module>.<Class>.<def>`, module/class outlines, `table:<path>:<line>:<TABLE>` | `contains`, lexical scope-proven `calls` & imports, literal Flask `exposes`, SQLite `references`, `src/` dep tracking |
| **Web & Frontend** | TypeScript / Angular, JavaScript (`.js`/`.jsx`/`.mjs`), large HTML (`JS`/`CSS` injections) | `ts:<path>#<Class>.<member>`, `js:<path>#<fn>`, lossless split templates | `contains`, scope-proven `HttpClient` `calls_api` (resolves imported `environment` constants; rejects `let`/mutations) |
| **APIs & Schemas** | OpenAPI / Swagger (`jsonref`), Avro (`.avsc`), JSON Schema, Topic Maps | `api:<METHOD> <path>`, `event:<ns>.<name>`, `topic:<name>` | Generated `*Api` `operationId` controller bindings, server prefix `route_alias`, `schema_of` |
| **Databases & IaC** | PostgreSQL & Oracle DDL (`sqlglot` + `sqlplus.py`), PL/SQL (`ANTLR4`), Terraform (`HCL`) | `table:<SCHEMA>.<NAME>`, `plsql:<PKG>.<UNIT>`, `tf:<mod>:<type>.<name>` | Foreign-key `references`, PL/SQL `reads`/`writes`/`calls`, Terraform `depends_on`, config `configures` |
| **Vendor & Context** | Markdown (`MentionIndex`), Vendor PDFs (lazy `PyMuPDF`), Registries, `kb-context` rules | `doc:...`, `vendor:<id>:<ver>:<doc>#<unit>`, `integration:<id>`, `context:<dom>:<id>` | Sublinear prefix-indexed `mentions`, registry `uses_version` / `integrates_with` / `network_path`, rule `cites` |

> [!IMPORTANT]
> **Conservative Static Analysis Principle:** Both `python_links.py` and `ts_scope.py` follow full lexical scope chains. Lambda parameters, `except` aliases, `match` captures, walrus bindings, mutated `let` bindings, `@staticmethod`/`@classmethod` receivers, wildcard imports, and ambiguous dual-root modules deliberately **omit** edges rather than guessing—because in impact analysis, a false dependency edge is worse than a missing one.

---

### 2.3 Relational Data Model, Partial HNSW & Row-Level Security Enclave

<p align="center">
  <img src="assets/wiki-06-schema-rls.svg" alt="Part II — Relational Data Model, HNSW and Row-Level Security Boundary" width="100%">
</p>

#### Database Performance & Security Design Choices
1. **Per-Model Partial HNSW Indexes (`halfvec(1024)`)**: Storing vectors in `halfvec(1024)` cuts vector memory footprint in half compared to `vector(1024)` with negligible recall difference. Each model gets its own partial cosine HNSW index (`WHERE embed_model = '<allowlisted-literal>'`), letting `kb reembed --model titan-v2` build a new model's index online without disturbing live `qwen3-embedding:0.6b` traffic.
2. **Relaxed Iterative HNSW Scans Under RLS**: Because PostgreSQL applies RLS filters *during* index scans, restrictive group filters can starve fixed top-`k` HNSW probes. Every vector query sets `SET LOCAL hnsw.iterative_scan = relaxed_order` and `SET LOCAL hnsw.ef_search = 100` (pgvector 0.8+), continuing graph traversal until `4 * k` authorized candidates are collected.
3. **Functional OpenAPI Route-Shape Indexes (`004`)**: Partial B-tree indexes on `regexp_replace(key, '\{[^}/]*\}', '{}', 'g') WHERE key LIKE 'api:%'` allow `kb impact` and `get_api_contract` to unify `/pettypes/{typeId}` and `/pettypes/{petTypeId}` via index lookups instead of sequential table scans.
4. **Defense-in-Depth Citation & Edge Privacy (`002`, `003`)**: `kb_citation` enforces an RLS `EXISTS` policy against `kb_chunk`, ensuring callers never discover what a restricted business rule cites. Public `kb_edge` paths are joined back to `kb_chunk` under `kb_reader` before any artifact or vendor metadata is returned.

<details>
<summary><strong>🔍 Interactive Diagram — Full PostgreSQL Entity-Relationship Schema (Mermaid)</strong></summary>

```mermaid
erDiagram
    kb_repo ||--o{ kb_file : "tracks blob SHAs"
    kb_repo ||--o{ kb_chunk : "owns chunks"
    kb_chunk ||--o{ kb_embedding : "ON DELETE CASCADE"
    kb_chunk ||--o{ kb_citation : "ON DELETE CASCADE (item_id)"
    kb_chunk ||--o{ kb_chunk : "parent_id (outline / summary)"

    kb_repo {
        text repo PK
        text url
        text branch
        text_array acl_groups
        text last_indexed_sha
        text pinned_sha
        timestamptz last_indexed_at
        int chunker_version
    }
    kb_file {
        text repo PK,FK
        text path PK
        text blob_sha
    }
    kb_chunk {
        text chunk_id PK
        text nkey
        text source_type
        text artifact_kind
        smallint layer
        text status
        text repo FK
        text path
        text commit_sha
        text symbol
        text parent_id
        int part
        int start_line
        int end_line
        text_array acl_groups
        bytea content_hash
        tsvector tsv
        boolean is_current
        timestamptz retired_at
    }
    kb_embedding {
        text chunk_id PK,FK
        text embed_model PK
        bytea content_hash
        text_array acl_groups
        boolean is_current
        halfvec_1024 embedding
    }
    kb_edge {
        text src_key PK
        text rel PK
        text dst_key PK
        text repo PK
        text path PK
    }
    kb_citation {
        text item_id PK,FK
        text nkey PK
        text cited_commit
        bytea cited_hash
    }
    kb_job {
        bigserial id PK
        text repo
        text kind
        text status
        int attempts
        timestamptz next_run_at
        text error
    }
```

</details>

---

### 2.4 Single-Statement Hybrid RRF SQL & Context-Pack Review Lifecycle

<p align="center">
  <img src="assets/wiki-07-hybrid-rrf-and-lifecycle.svg" alt="Part II — Single-Statement Hybrid RRF SQL and Context-Pack Review Lifecycle" width="100%">
</p>

#### Why Pre-RRF Split-Part Deduplication & Symbol Gating Matter
- **Pre-RRF Artifact Collapsing**: Large OpenAPI operations or procedures split into multiple parts (`part = 1..11`) sharing `(repo, path, nkey)`. `retrieve/hybrid.py` fetches `4 * k` raw candidates and collapses sibling parts via `DISTINCT ON (repo, path, nkey)` **inside both the vector CTE and the keyword CTE before assigning ranks `r = 1..50`**, preventing a single 11-part API spec from consuming 11 RRF rank slots and starving concise code methods.
- **Exact-Symbol Gate (`search.keyword_gate = exact_symbol`)**: Natural-language `OR` queries across multi-format repositories can boost verbose message bundles or specs over source methods. With `exact_symbol` gating, lexical RRF fusion activates automatically when a query token matches an indexed symbol (`OwnerMapper.toOwner`, `findByLastName`), improving MRR@10 on the frozen development set from `0.8083` (vector-only) to **`0.8444`** while preserving pure semantic ordering on prose questions.
- **Zero-Trust MCP Server (`kb serve-mcp`)**: Exposes six read-only, closed-world tools (`search_code`, `get_symbol`, `find_dependents`, `get_api_contract`, `get_vendor_integration`, `get_business_context`) over `stdio`, sharing one persistent `Embedder` HTTP pool across calls, locking `KB_GROUPS` from the server environment, and sanitizing all unexpected exceptions to class names only.

<details>
<summary><strong>🔍 Interactive Diagrams — Job Queue Lease &amp; Context-Pack State Machines (Mermaid)</strong></summary>

```mermaid
stateDiagram-v2
    [*] --> queued : enqueue(repo, kind) deduplicates pending jobs
    queued --> running : claim() when next_run_at <= now() and session lock acquired
    running --> succeeded : publish() committed and complete() called
    running --> queued : transient error with attempts < 3 (exponential backoff)
    running --> running : worker crashes (advisory lock drops and next worker reclaims)
    running --> failed : attempts >= 3 (stores exception class name only)
    succeeded --> [*]
    failed --> [*]
```

```mermaid
stateDiagram-v2
    [*] --> Inventory : Read domain.yaml scope (repos, packages, schemas, entry_points)
    Inventory --> ConnectedGroups : Cluster entry points over behavioral kb_edge links
    ConnectedGroups --> DraftGeneration : Read RLS-bounded Layer 1 and Layer 4 evidence
    DraftGeneration --> SelfCheck : Structured JSON rules-v1 draft (Pydantic + 1 retry)
    SelfCheck --> OpenQuestions : Cited nkey missing or invisible to context repo groups
    SelfCheck --> DraftBranch : All cited nkeys resolve onto branch pack/domain/date
    DraftBranch --> Layer4Verified : Human reviews PR and merges (--no-ff) to main
    Layer4Verified --> Layer4Verified : Unrelated edits or line shifts (cited_hash unchanged)
    Layer4Verified --> Layer4Stale : Cited symbol content_hash changes or retires on publish
    Layer4Stale --> DraftBranch : kb context-pack --restale shows diff for reviewer update
```

</details>

---

### 2.5 Python Package & Module Responsibility Matrix

| Subsystem | Modules (`src/kb/`) | Primary Architectural Role |
| :--- | :--- | :--- |
| **CLI, Watcher & MCP** | `cli.py`, `mcp_server.py`, `watch.py`, `doctor.py`, `config.py` | Single Typer CLI, 6-tool read-only MCP stdio server, branch/pin poller with retired-chunk purge, 10-point live health probe, and validated Pydantic config |
| **Ingestion, Sync & Jobs** | `ingest.py`, `sync.py`, `reembed.py`, `jobs.py`, `load.py`, `policy.py`, `db.py` | Crash-recoverable advisory queue leases, `pinned_sha` enforcement, `ON COMMIT DROP` `COPY` swaps, SHA-256 policy markers, and checksummed SQL migrations |
| **Source & Secret Gate** | `source.py`, `gitdiff.py`, `scan.py`, `span_redact.py` | Safe `git archive` extraction, NUL-delimited rename-aware diffs, `gitleaks` gate, and line/column coordinate-targeted secret redaction |
| **cAST & Code Chunkers** | `parse/registry.py`, `structural.py`, `structural_pack.py`, `java.py`, `python.py`, `typescript.py`, `html.py`, `tree_languages.py` | Lossless recursive syntax partitioning, greedy sibling packing, outline isolation, and Java / Python / TypeScript / HTML / Kotlin / JavaScript chunkers |
| **Contract, DB & Doc Chunkers** | `parse/openapi.py`, `ddl.py`, `sqlplus.py`, `plsql*.py`, `hcl.py`, `config.py`, `event.py`, `markdown.py`, `vendor*.py`, `pdf.py`, `context.py` | `$ref`-inlined OpenAPI, Postgres/Oracle DDL with SQLPlus masking, bounded-subprocess ANTLR4 PL/SQL, Terraform HCL, Avro/JSON Schema, lazy-loaded PyMuPDF tables, and Layer 4 rules |
| **Static Linkers** | `parse/java_links.py`, `python_links.py`, `python_sqlite.py`, `ts_scope.py`, `api_links.py`, `doc_mentions.py` | Conservative lexical scope binding, static SQLite DDL extraction, Angular constant URL resolution, `*Api` `operationId` binding, and sublinear `MentionIndex` doc links |
| **Retrieval & Graph** | `retrieve/hybrid.py`, `vector.py`, `keywords.py`, `graph.py`, `symbols.py`, `results.py`, `rerank.py` | Single-statement pre-RRF part-dedup hybrid SQL, iterative HNSW vector search, 6-hop directional impact BFS with OpenAPI route equivalence, and CPU/CUDA cross-encoder |
| **Providers, Context & Eval** | `providers.py`, `embed/cache.py`, `embed/ollama.py`, `embed/bedrock.py`, `generate/ollama.py`, `enrich/summarize.py`, `context_pack.py`, `scope_match.py`, `citations.py`, `evaluation/*.py` | Local/AWS provider factories, Postgres-first vector cache, Ollama & Bedrock Titan V2 adapters, RLS-bounded context-pack drafting, content-hash staleness, and paired offline `eval-compare` |

---

<p align="center">
  <strong>Built for deterministic code understanding · Proven across 589 automated tests · Ready for local GPU &amp; AWS Cloud.</strong>
</p>
