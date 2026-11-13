# Local build spec: code knowledge base for AI-DLC

Nov 10, 2026 · @Feroze

## Goal and scope

Build a working, single-workstation version of the code knowledge base: structure-aware chunking, hybrid search, a links graph, chunk-level sync and an MCP server, running on local models and public repos. Every cloud service sits behind an interface, so the same code can later point at Bedrock, S3 and Aurora by changing configuration.

This spec is written to be handed to a coding agent (Claude Code or VS Code agent mode) one milestone at a time.

**The build must prove:**

- AST chunking produces whole methods, tables, procedures and resources, never cut mid-unit.
- Hybrid search (vector + keyword, fused with RRF) beats vector-only search on a golden question set.
- A graph walk answers an impact question across languages: Angular → REST API → Java → table.
- A one-method change re-embeds one chunk, not the file or the repo.
- An agent in VS Code or Claude Desktop answers code questions through MCP, with citations.

**In scope:** Java/Spring Boot, TypeScript/Angular, OpenAPI, Avro/JSON Schema, SQL DDL, PL/SQL, Terraform, YAML config, Markdown docs, vendor API specs and an integration registry.

**Out of scope:** multi-user auth, high availability, production-scale load, and any employer code. Employer code stays on approved infrastructure; this build uses public repos only.

## Target environment

The build targets one Windows workstation with an RTX 5060 Ti 16 GB, a Ryzen 9 5900XT (16 cores) and 32 GB RAM. Code runs in WSL2, Postgres runs in Docker, and models run in the existing Ollama install.

| Component | Choice | Notes |
| --- | --- | --- |
| OS | Windows 11 + WSL2, Ubuntu 24.04 | Move the distro to E: with `wsl --export` / `--import`; keep repos and data inside the WSL filesystem, not `/mnt/e`, for git speed |
| Networking | WSL mirrored networking | Lets WSL reach Ollama at `localhost:11434`; otherwise set `OLLAMA_HOST=0.0.0.0` and use the host IP |
| Containers | Docker Desktop, WSL2 backend | Runs Postgres only |
| Database | `pgvector/pgvector:0.8.2-pg17` | Pin the tag; 0.8+ is needed for iterative index scans |
| Language | Python 3.12, managed with `uv` | One package, one CLI (`kb`) |
| Model server | Ollama on Windows (installed on E:) | `OLLAMA_MAX_LOADED_MODELS=2` keeps the embedder and LLM resident |
| Secret scanner | `gitleaks` binary | Runs before anything is embedded |
| PL/SQL parser | ANTLR4 PlSql grammar, Python target | Needs a JDK once, to generate the parser |

**Models**, sized for 16 GB VRAM (memory figures are approximate; confirm with `ollama ps`):

| Role | Model | Approx. VRAM | Why |
| --- | --- | --- | --- |
| Embeddings, default | `qwen3-embedding:0.6b` | 1–2 GB | 1,024 dims and 32K context; same dimension as Titan V2, so the schema is unchanged |
| Embeddings, A/B | `bge-m3` | 1–2 GB | 1,024 dims, 8K context; a second local baseline |
| Embeddings, cloud parity (optional) | `amazon.titan-embed-text-v2:0` via Bedrock | none | Personal AWS account; compares local vs target model |
| Summaries, context pack | `qwen2.5-coder:14b` (already installed) or `qwen3:14b` | 9–11 GB with 8K context | Plain-English summaries and rule drafts |
| Reranker (milestone 4) | `BAAI/bge-reranker-v2-m3` via sentence-transformers | 1–2 GB | Cross-encoder rerank of the top 40 |

**Three model settings that matter:**

- **No silent truncation.** Ollama's embed endpoint truncates over-length input by default. The embed client sends `truncate: false`, so an oversize chunk fails loudly instead of embedding half a method.
- **Explicit context size.** Set `num_ctx` to 8192 on every LLM call; the default is smaller than a chunk plus its prompt.
- **Query instructions.** Qwen3-Embedding is instruction-aware: prefix queries (not documents) with a one-line task instruction, and measure with and without it in the evaluation harness.

## Architecture

Each AWS service in the target design has a local stand-in behind the same interface, so moving to the cloud is a configuration change, not a rewrite.

&#91;embedded content: local stack · 6 components on one machine\]

The pipeline writes to Postgres and the MCP server reads from it; the MCP server also calls Ollama to embed each query. Only `git fetch` leaves the machine.

| Target (AWS) | Local stand-in | Interface in code |
| --- | --- | --- |
| Bitbucket + webhooks | Local git clones; `kb watch` polls, or a git `post-merge` hook calls `kb sync` | `SourceRepo` |
| S3 (raw snapshots, chunk JSONL) | `./data/raw` and `./data/chunks` on disk, same key layout | `ObjectStore` (`fs` or `s3`) |
| Step Functions, Fargate, SQS FIFO | One Python CLI with a `kb_job` table and `SELECT … FOR UPDATE SKIP LOCKED`, one lock per repo | `JobQueue` |
| Bedrock: Titan V2 embeddings | Ollama `qwen3-embedding:0.6b` (Titan optional) | `Embedder` |
| Bedrock: Claude summaries | Ollama `qwen2.5-coder:14b` | `Generator` |
| Aurora PostgreSQL + pgvector | `pgvector/pgvector:0.8.2-pg17` in Docker | SQL, unchanged |
| Bedrock reranker | Local cross-encoder | `Reranker` |
| MCP server for agents | Same server, stdio transport | MCP tools |

## Project layout, configuration and CLI

One Python package, `kb`, with one module per pipeline stage and one file per chunker; all behaviour is driven by `config/kb.yaml`.

```
kb-local/
  docker-compose.yml          # postgres only
  pyproject.toml              # uv-managed
  config/kb.yaml              # providers, models, budgets, repos
  .env.example                # DB URL, optional AWS profile
  sql/                        # numbered migrations: 001_schema.sql, 002_rls.sql ...
  corpus/repos.yaml           # public test repos to ingest
  corpus/registry/*.yaml      # integration registry, one file per vendor
  src/kb/
    cli.py                    # Typer app: all commands below
    config.py                 # pydantic settings
    store/  fs.py s3.py       # ObjectStore
    source.py                 # SourceRepo: clone, fetch, diff, ls-tree
    scan.py                   # gitleaks gate
    parse/  base.py java.py typescript.py openapi.py events.py ddl.py plsql.py terraform.py config.py docs.py vendor.py
    enrich/ header.py summarize.py
    embed/  base.py ollama.py bedrock.py
    load.py                   # upserts, retire, edges, COPY for bulk
    sync.py                   # watermark diff, reconcile
    jobs.py                   # kb_job queue
    retrieve/ hybrid.py graph.py rerank.py
    mcp_server.py             # FastMCP, stdio
    context_pack/ agent.py prompts/
  eval/   golden.yaml run.py
  data/   raw/ chunks/        # gitignored
  tests/  fixtures/ test_*.py
```

**Configuration** (`config/kb.yaml`):

```yaml
db_url: postgresql://kb:kb@localhost:5432/kb
store: { kind: fs, root: ./data }           # or { kind: s3, bucket: ..., endpoint_url: ... }
embed:
  active: qwen3-embedding:0.6b               # model used for queries
  models:
    qwen3-embedding:0.6b: { provider: ollama, dims: 1024, max_tokens: 8192, query_instruction: "Given a question about a codebase, retrieve the code or document that answers it" }
    bge-m3:               { provider: ollama, dims: 1024, max_tokens: 8192 }
    titan-v2:             { provider: bedrock, model_id: amazon.titan-embed-text-v2:0, dims: 1024, max_tokens: 8192, enabled: false }
generate: { provider: ollama, model: qwen2.5-coder:14b, num_ctx: 8192, temperature: 0.1 }
rerank:   { enabled: false, model: BAAI/bge-reranker-v2-m3, top_n: 40 }
chunking: { target_min: 200, target_max: 800, hard_max: 1500, summary_min_tokens: 300 }
search:   { k_vector: 50, k_keyword: 50, rrf_k: 60, final_k: 12, graph_hops: 2 }
sync:     { poll_seconds: 60, batch_threshold: 5000, retire_purge_days: 30 }
acl:      { default_groups: [public] }
```

**CLI commands:**

| Command | Does |
| --- | --- |
| `kb doctor` | Checks Postgres, pgvector version, Ollama models, gitleaks, config |
| `kb init` | Applies SQL migrations |
| `kb repo add <url> --name --branch --groups` | Registers and clones a repo |
| `kb ingest [--repo R]` | Full load: snapshot, scan, parse, summarize, embed, load |
| `kb sync [--repo R]` | Incremental: diff from watermark, reconcile changed files |
| `kb watch` | Polls all repos every `poll_seconds` and enqueues `sync` jobs |
| `kb reconcile [--repo R]` | Tree check with git blob SHAs; re-parses only mismatched files |
| `kb reembed --model M` | Embeds every current chunk with another model, then builds its index |
| `kb search "q" [--mode hybrid\|vector\|keyword] [--as group]` | Ranked chunks with citations |
| `kb impact <natural key> [--hops 2]` | Graph walk from one artifact |
| `kb eval [--variant name]` | Runs the golden set, writes Recall@10, MRR, latency |
| `kb serve-mcp` | Starts the MCP server on stdio |
| `kb context-pack --domain D` | Drafts a domain pack into the context repo |

## Data model

The schema follows the target design with two local changes: embeddings live in their own table keyed by model, so several models can be compared side by side, and row-level security is enforced from day one.

```sql
-- sql/001_schema.sql
CREATE EXTENSION IF NOT EXISTS vector;
CREATE EXTENSION IF NOT EXISTS pg_trgm;

CREATE TABLE kb_repo (
  repo             text PRIMARY KEY,
  url              text NOT NULL,
  branch           text NOT NULL DEFAULT 'main',
  acl_groups       text[] NOT NULL,
  last_indexed_sha text,              -- the watermark
  last_indexed_at  timestamptz,
  chunker_version  int NOT NULL DEFAULT 1
);

CREATE TABLE kb_file (
  repo text REFERENCES kb_repo, path text, blob_sha text NOT NULL,
  PRIMARY KEY (repo, path)
);

CREATE TABLE kb_chunk (
  chunk_id        text PRIMARY KEY,   -- sha1(repo|branch|path|symbol-with-param-types|part)
  nkey            text NOT NULL,      -- natural key, e.g. java:com.acme.Foo#bar(String)
  source_type     text NOT NULL,      -- code|api|event|db|plsql|iac|config|doc|vendor|context|change
  artifact_kind   text NOT NULL,      -- method|class_outline|summary|operation|table|resource|rule...
  layer           smallint NOT NULL,  -- 1 extracted | 2 inferred | 3 draft | 4 verified
  status          text,               -- layers 3-4: draft|verified|stale
  repo text NOT NULL, path text NOT NULL, commit_sha text NOT NULL,
  symbol text, parent_id text, part int NOT NULL DEFAULT 1,
  start_line int, end_line int, domain text, vendor_id text,
  acl_groups      text[] NOT NULL,
  content         text NOT NULL,      -- what the LLM sees
  embed_text      text NOT NULL,      -- context header + content, or the summary
  lexical_text    text NOT NULL,      -- embed_text + split identifiers
  content_hash    bytea NOT NULL,     -- sha256 of whitespace-normalised embed_text
  chunker_version int NOT NULL,
  generator_model text, prompt_version text, generated_at timestamptz,
  reviewed_by text, reviewed_at timestamptz, review_pr text,
  tsv tsvector GENERATED ALWAYS AS (to_tsvector('simple', lexical_text)) STORED,
  is_current      boolean NOT NULL DEFAULT true,
  retired_at      timestamptz
);
CREATE INDEX ON kb_chunk USING gin (tsv);
CREATE INDEX ON kb_chunk USING gin (symbol gin_trgm_ops);
CREATE INDEX ON kb_chunk (repo, path);
CREATE INDEX ON kb_chunk (nkey);

CREATE TABLE kb_embedding (
  chunk_id     text REFERENCES kb_chunk ON DELETE CASCADE,
  embed_model  text NOT NULL,
  content_hash bytea NOT NULL,        -- hash the vector was made from
  acl_groups   text[] NOT NULL,       -- copied from the chunk, for RLS
  is_current   boolean NOT NULL DEFAULT true,
  embedding    halfvec(1024) NOT NULL,
  PRIMARY KEY (chunk_id, embed_model)
);
-- One partial HNSW index per model, created by `kb reembed` after the bulk load:
-- CREATE INDEX CONCURRENTLY kb_emb_qwen3_06b ON kb_embedding
--   USING hnsw (embedding halfvec_cosine_ops) WITH (m = 16, ef_construction = 64)
--   WHERE embed_model = 'qwen3-embedding:0.6b';

CREATE TABLE kb_edge (
  src_key text, rel text, dst_key text,
  repo text, path text,               -- file the edge came from, for per-file rebuilds
  PRIMARY KEY (src_key, rel, dst_key, repo, path)
);
CREATE INDEX ON kb_edge (dst_key, rel);
CREATE INDEX ON kb_edge (repo, path);

CREATE TABLE kb_citation (            -- what a layer 3-4 item rests on
  item_id      text REFERENCES kb_chunk ON DELETE CASCADE,
  nkey         text NOT NULL,
  cited_commit text NOT NULL,
  cited_hash   bytea NOT NULL,        -- sha256 over the content_hash of every part with that nkey
  PRIMARY KEY (item_id, nkey)
);

CREATE TABLE kb_job (
  id bigserial PRIMARY KEY, repo text NOT NULL,
  kind text NOT NULL,                 -- ingest|sync|reconcile|reembed
  status text NOT NULL DEFAULT 'queued', attempts int NOT NULL DEFAULT 0,
  created_at timestamptz DEFAULT now(), started_at timestamptz, finished_at timestamptz, error text
);

CREATE TABLE kb_eval_run (
  id bigserial PRIMARY KEY, variant text, embed_model text, config jsonb,
  recall_at_10 numeric, mrr numeric, p50_ms int, p95_ms int,
  created_at timestamptz DEFAULT now()
);
```

```sql
-- sql/002_rls.sql: ingest runs as the table owner; search runs as kb_reader
CREATE ROLE kb_reader LOGIN PASSWORD 'kb_reader';
GRANT SELECT ON kb_chunk, kb_embedding, kb_edge, kb_repo TO kb_reader;
ALTER TABLE kb_chunk     ENABLE ROW LEVEL SECURITY;
ALTER TABLE kb_embedding ENABLE ROW LEVEL SECURITY;
CREATE POLICY by_group ON kb_chunk FOR SELECT TO kb_reader
  USING (acl_groups && string_to_array(current_setting('kb.groups', true), ','));
CREATE POLICY by_group ON kb_embedding FOR SELECT TO kb_reader
  USING (acl_groups && string_to_array(current_setting('kb.groups', true), ','));
-- Each search: BEGIN; SET LOCAL kb.groups = 'public,payments'; ...; COMMIT;
-- An unset kb.groups yields NULL, so the default is deny.
```

**Rules the code must keep:**

- A partial index is only used when the query's filter matches its predicate exactly, so the search SQL writes the model name as a literal, taken from the allowlist in `kb.yaml`, never as a bind parameter.
- Retiring a chunk sets `is_current = false` on the chunk and all its embeddings in the same transaction.
- Links point at natural keys, never chunk IDs, so they survive re-chunking.

## Ingestion pipeline

Ingestion is six stages, each reading and writing files under `./data`, so any stage can be re-run alone and a model change never needs a re-parse.

| # | Stage | Input | Output | Contract |
| --- | --- | --- | --- | --- |
| 1 | Snapshot | Repo at a commit | `data/raw/{repo}/{sha}/` | `git archive` of the pinned commit; never the working tree |
| 2 | Scan | Snapshot | Same tree, redacted, plus `scan.json` | `gitleaks detect --no-git`; findings are replaced with `[REDACTED]`; files matching deny patterns (`*.pem`, `*.jks`, `.env*`) are dropped. Nothing passes stage 2 unscanned |
| 3 | Parse | Scanned tree | `data/chunks/{repo}/{sha}/chunks.jsonl`, `edges.jsonl` | One chunker per file type (next section). Deterministic: same input, same bytes out. No LLM |
| 4 | Enrich | `chunks.jsonl` | `summaries.jsonl` | Context header added to every code chunk. Summaries for boundary units and units over `summary_min_tokens`; each is a layer 2 chunk with `generator_model` and `prompt_version` |
| 5 | Embed | Chunks and summaries | `embeddings/{model}.jsonl` | Batches of 32, `truncate: false`, vectors L2-normalised. Skips any `(chunk_id, content_hash)` already embedded for that model |
| 6 | Load | All of the above | Postgres rows | Bulk load uses `COPY` into staging tables, then swaps; the HNSW index is built after the load |

**Chunk record** (one JSON object per line; fields match `kb_chunk`):

```json
{"chunk_id": "9f2c…", "nkey": "java:org.acme.card.LimitValidator#validate(AuthRequest)",
 "source_type": "code", "artifact_kind": "method", "layer": 1,
 "repo": "card-auth", "path": "src/main/java/org/acme/card/LimitValidator.java",
 "commit_sha": "a1b2c3d", "symbol": "org.acme.card.LimitValidator#validate(AuthRequest)",
 "parent_id": "77aa…", "part": 1, "start_line": 41, "end_line": 78,
 "content": "<method source>", "embed_text": "<header + method source>",
 "lexical_text": "<embed_text + 'limit validator validate auth request'>",
 "content_hash": "<sha256 hex>", "chunker_version": 1}
```

**Summary prompt** (`prompt_version: summary-v1`):

```text
Summarise what this code does in 2-4 plain-English sentences for a product owner.
Name the business concept, the inputs, the outcome and any rule or threshold.
Use only what is in the code. Do not mention syntax. No preamble.
```

## Chunkers

Every chunker implements one interface and applies the same split-then-merge rule: keep a unit whole if it fits `target_max`, split it at child nodes if it exceeds `hard_max`, and merge adjacent siblings under `target_min`.

```python
class Chunker(Protocol):
    version: int
    def matches(self, path: str) -> bool: ...
    def parse(self, repo: str, path: str, text: str, sha: str) -> tuple[list[Chunk], list[Edge]]: ...
```

| File type | Library | Chunk units | Natural key | Links emitted |
| --- | --- | --- | --- | --- |
| Java | `tree-sitter-language-pack` (java) | Method; class outline (signature, annotations, fields, method signatures); merged accessors | `java:<fqcn>#<method>(<param types>)` | `calls`, `exposes` (mapping annotations → `api:`), `consumes` / `produces` (`@KafkaListener`, `KafkaTemplate.send` → `topic:`), `reads` / `writes` (`@Table`, `@Query` → `table:`), `tests` |
| TypeScript / Angular | tree-sitter (typescript, html) | Component with its template; service; route config | `ts:<path>#<Class>.<member>` | `calls_api` (`HttpClient` URL literal → `api:`) |
| OpenAPI | `PyYAML` + `jsonref` to inline `$ref`s | One operation with resolved schemas; one overview per API | `api:<METHOD> <path template>` | none; controllers link to it |
| Avro / JSON Schema | `json` | One schema; one topic card where a topic mapping file exists | `event:<namespace>.<name>`, `topic:<name>` | `schema_of` |
| SQL DDL | `sqlglot` | One table: columns, keys, indexes, comments | `table:<SCHEMA>.<NAME>` | `references` (foreign keys) |
| PL/SQL | ANTLR4 PlSql grammar | Package spec; each procedure, function, trigger; large bodies split at `BEGIN` / `EXCEPTION` blocks with the signature repeated | `plsql:<PACKAGE>.<NAME>` | `reads` / `writes` (from DML), `calls` |
| Terraform | tree-sitter (hcl) | Resource, module call, data source; grouped variables and outputs | `tf:<module path>:<type>.<name>` | `depends_on` (references) |
| YAML / properties | `ruamel.yaml` | Top-level key prefix per profile | `config:<repo>:<profile>:<prefix>` | `configures` (matched to `@Value` / `@ConfigurationProperties`) |
| Markdown | `markdown-it-py` | Heading section, 300–600 tokens, with heading path | `doc:<repo>:<path>#<heading path>` | `mentions` (exact natural-key matches only) |
| Vendor PDF | `pymupdf4llm` to Markdown, then the Markdown chunker; each table is its own chunk | `vendor:<vendor>:<version>:<doc>#<heading path>` | none; the registry links to it |  |
| Integration registry | `PyYAML` | One file | `integration:<vendor>` | `integrates_with`, `uses_version`, `network_path` |

**Rules for all chunkers:**

- **Token counts** use the `tiktoken` `cl100k_base` encoding as an estimate. Budgets leave headroom because each model tokenises differently.
- **Identifier splitting** for `lexical_text`: break camelCase, PascalCase, snake\_case and dotted names into lowercase words and append them once.
- **Call resolution** is name-based in this build: resolve a call to a fully qualified key through the file's imports and same-package classes; if ambiguous, emit no link. A wrong link is worse than a missing one.
- **Exclusions:** `target/`, `build/`, `dist/`, `node_modules/`, `*.min.*`, lockfiles, binaries, and any file with a generated-code header.
- **Parse errors:** if tree-sitter reports errors on more than 20% of a file, fall back to one chunk per top-level node and log the file.
- **Each chunker ships with fixtures** under `tests/fixtures/<type>/` and a golden `chunks.jsonl`, so a change in output is a visible diff and a reason to bump `version`.

## Incremental sync and reconciliation

`kb sync` diffs from the repo's watermark to the fetched head, re-parses only changed files, and embeds only chunks whose hash changed, all in one transaction per repo.

**Triggers, in place of a Bitbucket webhook:**

- `kb watch` runs `git fetch` on every repo each `poll_seconds` and enqueues a `sync` job when the remote head differs from the watermark.
- For a repo you commit to locally, a `post-merge` / `post-commit` hook calls `kb sync --repo <name>`.
- Jobs go through `kb_job`; a worker claims one with `FOR UPDATE SKIP LOCKED` and takes `pg_advisory_xact_lock(hashtext(repo))`, so a repo is never synced twice at once.

**Algorithm:**

1. `git fetch`; `head = origin/<branch>`. If `head == watermark`, stop.
2. If `git merge-base --is-ancestor <watermark> <head>` fails (force push), run `reconcile` instead.
3. `git diff --name-status -M <watermark> <head>` → files marked A, M, D or R.
4. For each A/M/R file: export at `head`, scan, parse, enrich.
5. Reconcile against stored chunks for that path:
   - new `chunk_id` → insert and embed
   - same id, different `content_hash` → update and re-embed
   - same id, same hash → update `commit_sha` and line numbers only
   - stored id not in the new set → retire
6. For D files, and the old path of R files: retire every chunk.
7. Delete links where `(repo, path)` is a changed file; insert the new ones.
8. Regenerate a summary only if its source chunk's hash changed.
9. Flag stale context: for each changed or retired `nkey`, recompute its hash and set `status = 'stale'` on any layer 4 item whose `kb_citation.cited_hash` differs.
10. Upsert `kb_file` blob SHAs, then set the watermark. Commit.

The embedding calls in step 5 happen before the transaction opens; the transaction only writes. A failed run leaves the watermark unchanged, and a retry skips vectors that already exist for the same hash.

**Reconcile** (`kb reconcile`, also nightly from `kb watch`): `git ls-tree -r <head>` gives every file's blob SHA; any path whose SHA differs from `kb_file`, or is missing on either side, goes through steps 4–10. Nothing else is touched.

**Full rebuilds are for transformation changes only:**

| Change | Command | Re-parse? |
| --- | --- | --- |
| New embedding model or dimensions | `kb reembed --model M`, then switch `embed.active` | No |
| Chunker version bump | `kb ingest --repo R` per repo | Yes |
| Summary prompt version | `kb ingest --stage enrich` | No |

## Retrieval and MCP server

A search embeds the question, runs vector and keyword search in one SQL statement, fuses them with reciprocal rank fusion, optionally reranks, then expands through parents and links. Every result carries a citation: `repo@sha:path#Lstart-Lend`.

**Hybrid query** (runs as `kb_reader`; `$1` = query vector, `$2` = keyword query):

```sql
BEGIN;
SET LOCAL kb.groups = 'public';                 -- caller's groups
SET LOCAL hnsw.iterative_scan = relaxed_order;  -- keep scanning past filtered rows
SET LOCAL hnsw.ef_search = 100;

WITH v AS (
  SELECT chunk_id, row_number() OVER (ORDER BY d) AS r
  FROM (SELECT chunk_id, embedding <=> $1::halfvec(1024) AS d
        FROM kb_embedding
        WHERE embed_model = 'qwen3-embedding:0.6b' AND is_current
        ORDER BY d LIMIT 50) s
), k AS (
  SELECT chunk_id, row_number() OVER (ORDER BY rank DESC) AS r
  FROM (SELECT chunk_id, ts_rank_cd(tsv, q) AS rank
        FROM kb_chunk, to_tsquery('simple', $2) q
        WHERE is_current AND tsv @@ q
        ORDER BY rank DESC LIMIT 50) s
)
SELECT chunk_id, sum(1.0 / (60 + r)) AS score
FROM (SELECT * FROM v UNION ALL SELECT * FROM k) u
GROUP BY chunk_id ORDER BY score DESC LIMIT 40;
COMMIT;
```

- **Keyword query building:** split the question into words and split identifiers, drop stop words, and join with `|` (OR). An AND query on a natural-language question matches nothing.
- **Exact symbols:** if the question contains a token that looks like an identifier, add a trigram lookup on `symbol` and put exact matches at rank 1 of the keyword list.
- **Summary hits** resolve to their source code chunk through `parent_id`; return the code, with the summary attached.
- **Expansion:** attach each hit's class outline or module summary, then walk links for `graph_hops`, choosing relationships by intent.
- **Layers:** label layer 2 and 3 content as inferred or draft in the output; for business questions rank layer 4 above them.

**Graph walk** (`$1` = starting natural key, `$2` = max hops):

```sql
WITH RECURSIVE walk(key, rel, depth, path) AS (
  SELECT $1::text, NULL::text, 0, ARRAY[$1::text]
  UNION ALL
  SELECT n.nxt, e.rel, w.depth + 1, w.path || n.nxt
  FROM walk w
  JOIN kb_edge e ON w.key IN (e.src_key, e.dst_key)
  CROSS JOIN LATERAL (SELECT CASE WHEN e.src_key = w.key THEN e.dst_key ELSE e.src_key END AS nxt) n
  WHERE w.depth < $2 AND n.nxt <> ALL (w.path)
)
SELECT DISTINCT ON (c.nkey) w.depth, w.rel, c.nkey, c.repo, c.path, c.start_line, c.end_line
FROM walk w JOIN kb_chunk c ON c.nkey = w.key AND c.is_current
ORDER BY c.nkey, w.depth;
```

The join to `kb_chunk` applies row-level security to what is returned. The walk itself can pass through nodes the caller can't see; the target design must decide whether that is acceptable (see open questions).

**MCP server** (`kb serve-mcp`): built with `FastMCP` from the official `mcp` Python SDK, stdio transport. Logs go to stderr; stdout is the protocol. Caller groups come from the `KB_GROUPS` environment variable.

| Tool | Arguments | Returns |
| --- | --- | --- |
| `search_code` | `query`, `source_types?`, `repo?`, `k?` | Ranked chunks with citation, layer and score |
| `get_symbol` | `nkey` | All parts of the symbol, its parent outline and summary |
| `find_dependents` | `nkey`, `hops?`, `rels?` | Graph walk results grouped by relationship |
| `get_api_contract` | `method`, `path` | The operation chunk and the controller that exposes it |
| `get_vendor_integration` | `vendor` | Registry entry, pinned-version docs, adapter code, network path |
| `get_business_context` | `domain`, `query?` | Verified items first, drafts labelled, each with its citations |

Client entry for VS Code or Claude Desktop (launch through `wsl` when the client runs on Windows):

```json
{"mcpServers": {"kb": {"command": "wsl", "args": ["-e", "bash", "-lc", "cd ~/kb-local && uv run kb serve-mcp"], "env": {"KB_GROUPS": "public"}}}}
```

## Context pack agent

`kb context-pack --domain D` drafts business context for one domain from the index and writes it as Markdown into a separate local git repo, `kb-context`, on a new branch. Merging that branch is the review step; the next `kb sync` of `kb-context` ingests merged items as layer 4.

**Procedure:**

1. **Inventory, no LLM.** Query layer 1 for the domain's entry points: controllers, listeners, scheduled jobs, PL/SQL package specs, API operations, topics. Scope comes from `domains/<D>/domain.yaml` (repos, packages, schemas).
2. **Group.** Cluster entry points that share tables, topics or call paths (connected components over `kb_edge`). The LLM names and describes each cluster as a capability.
3. **Extract rules.** For each capability, retrieve its code and summaries and draft business rules, one file each.
4. **Glossary** from entity, table, column and enum names.
5. **Self-check.** Drop any statement whose citations don't resolve to a current `nkey`; move it to `open-questions.md`.
6. **Write** files, commit to branch `pack/<D>/<date>`, print the diff command.

**Item file** (`domains/<D>/business-rules/BR-<D>-<nnn>-<slug>.md`):

```yaml
---
id: BR-VISITS-001
type: business_rule
domain: visits
status: draft            # becomes verified when merged to main
confidence: medium       # high: explicit in code | medium: inferred | low: intent guessed
cites:
  - java:org.acme.visits.VisitService#book(VisitRequest)@a1b2c3d
  - table:PUBLIC.VISITS
generator_model: qwen2.5-coder:14b
prompt_version: rules-v1
---
One-sentence rule, then conditions, outcome and exceptions.
```

**Rule prompt** (`rules-v1`):

```text
You are documenting business rules for the {domain} domain from source code.
Use ONLY the code and summaries provided. For each rule: state it in one plain
sentence; list conditions, outcome and exceptions; cite every symbol or table it
depends on by natural key. Set confidence: high if explicit in code, medium if
inferred from conditions, low if you are guessing intent (say "appears to").
If you cannot cite it, do not state it: list it under open questions.
Never include data values or secrets. Output JSON matching the given schema.
```

**Rules:**

- **Structured output.** Call Ollama with a JSON schema in `format`, validate with pydantic, retry once on failure. A 14B local model drifts without this.
- **Inputs are layer 1 code plus layer 4 items only.** Layer 2 summaries help find code but are never the sole evidence for a rule.
- **Ingesting the context repo:** on `main`, items load as layer 4 with `status = 'verified'`, `reviewed_by` from the merge commit author, and one `kb_citation` row per cite with the hash at the cited commit. On any other branch they are not ingested.
- **Staleness** is step 9 of sync: a changed cited symbol flips the item to `stale`, and `kb context-pack --restale` lists those items with the code diff.

## Test corpus and evaluation

The corpus is public repos that together cover every artifact type, plus a few hand-written fixtures for what public repos lack. Check each repo's licence and current contents before adding it to `corpus/repos.yaml`.

| Artifact type | Suggested source | Notes |
| --- | --- | --- |
| Spring Boot Java, OpenAPI | `spring-petclinic/spring-petclinic-rest` | REST controllers, JPA entities, an OpenAPI spec, SQL DDL |
| Angular front end | `spring-petclinic/spring-petclinic-angular` | Calls the REST API above, so cross-repo `calls_api` links can be tested |
| Terraform | `terraform-aws-modules/terraform-aws-vpc` | Resources, variables, module structure |
| PL/SQL | `utPLSQL/utPLSQL` | Large packages, specs and bodies |
| Oracle DDL | `oracle-samples/db-sample-schemas` | Tables, keys, comments |
| Events | Fixtures in `tests/fixtures/events/` | Two Avro schemas, a topic mapping file, one small producer and consumer class |
| Vendor docs, registry | Fixtures in `corpus/vendor/acme-pay/` | A v2 and a v3 OpenAPI spec, a short PDF with an error-code table, and `corpus/registry/acme-pay.yaml` pinning the adapter to v2 |

**Golden set** (`eval/golden.yaml`), 40–60 questions, tagged by type:

```yaml
- id: q017
  type: exact_name          # find_code | exact_name | cross_language | impact | vendor | business
  question: "Where is the owner's telephone number validated?"
  expect_any: ["java:org.springframework.samples.petclinic.model.Owner"]
  expect_paths: ["src/main/java/**/Owner.java"]
```

A question passes at rank *r* if any expected natural key or path appears at position *r* or better.

**Harness** (`kb eval --variant <name>`): runs every question through `search`, records Recall@10, MRR and p50/p95 latency into `kb_eval_run`, and prints a comparison across variants.

| Variant | Changes one thing |
| --- | --- |
| `baseline-fixed` | Fixed 1,000-character chunks, vector only (the naive baseline to beat) |
| `ast-vector` | AST chunks, vector only |
| `ast-hybrid` | Adds keyword search and RRF |
| `ast-hybrid-header` | Adds context headers |
| `ast-hybrid-summary` | Adds summaries |
| `ast-hybrid-rerank` | Adds the reranker |
| `model-bge-m3`, `model-titan-v2` | Same pipeline, other embedder |
| `dims-512` | Vectors truncated to 512 and re-normalised, where the model supports it |

**Sync tests** (pytest, against a throwaway git repo):

- Change one method body → exactly one chunk re-embedded.
- Reformat a file (whitespace only) → zero embeddings.
- Insert a method above others → line numbers update, zero embeddings for the others.
- Delete a method → its chunk and summary retired; its links gone.
- Rename a file → old path retired, new path present.
- Kill the worker mid-run → watermark unchanged; a rerun converges.
- Change a cited method → the citing layer 4 item becomes `stale`.
- Search as a group without access → zero rows from that repo.

## Build milestones

Eight milestones, each ending in something runnable and a check that passes or fails. Hand them to the coding agent one at a time, with this spec as context; the first three give a usable code search.

| # | Milestone | Deliverables | Done when |
| --- | --- | --- | --- |
| M0 | Environment | `docker-compose.yml`, `pyproject.toml`, migrations, `kb doctor`, `kb init` | `kb doctor` is all green: pgvector ≥ 0.8, both Ollama models respond, gitleaks found |
| M1 | Java end to end | Snapshot, scan, Java chunker, headers, Ollama embedder, loader, `kb ingest`, `kb search --mode vector` | petclinic-rest is ingested; no chunk exceeds `hard_max`; no method is split except by the split rule; a planted fake key in a fixture is redacted |
| M2 | Hybrid search and evaluation | Keyword query builder, RRF SQL, RLS role, `kb eval`, first 30 golden questions, `baseline-fixed` variant | `ast-hybrid` beats `baseline-fixed` and `ast-vector` on Recall@10; the RLS test returns zero rows for a group without access |
| M3 | Incremental sync | `kb sync`, `kb watch`, `kb reconcile`, job queue | All sync tests pass |
| M4 | Summaries and reranker | Enrich stage, layer 2 chunks, optional reranker, `kb reembed` | Summary and rerank variants are recorded in `kb_eval_run`; keep each only if it improves MRR |
| M5 | Remaining chunkers and links | TypeScript, OpenAPI, DDL, PL/SQL, Terraform, config, docs; `kb_edge`; `kb impact` | `kb impact "table:…"` on a petclinic table returns the entity, repository, controller, API operation and Angular service that depend on it |
| M6 | MCP server | Six tools, client config | From VS Code or Claude Desktop, an agent answers three golden questions with correct citations |
| M7 | Vendor corpus and context pack | Vendor and registry chunkers, `kb context-pack`, `kb-context` repo, staleness | The acme-pay question returns v2 docs, not v3; a merged rule loads as layer 4; changing its cited method marks it `stale` |

**Working agreements for the coding agent:**

- Write the fixture and the failing test before each chunker.
- No network calls except `git fetch`, Ollama on localhost, and Bedrock when explicitly enabled.
- Every stage is idempotent: running it twice changes nothing.
- Never log chunk content at info level.

## Open questions

- [ ] Is a personal AWS account acceptable for the optional Titan V2 parity run, or should the build stay fully local?
- [ ] Does `qwen2.5-coder:14b` write summaries good enough to help retrieval, or is a larger or hosted model needed for that one stage? M4's numbers decide.
- [ ] Should the graph walk be allowed to pass through nodes the caller can't see? The local build allows it and filters results; the target design needs a ruling.
- [ ] Is name-based call resolution accurate enough for Java, or is JavaParser with a symbol solver needed for `calls` links?
- [ ] How well does the ANTLR PlSql grammar cope with real legacy packages? Measure the parse-error rate on utPLSQL before relying on it.
- [ ] How much of the local evaluation transfers? Local embedders and Titan V2 rank differently, so local results validate the pipeline and chunking, not the final model choice.

## Sources

- [Qwen3 Embedding on Ollama](https://registry.ollama.ai/library/qwen3-embedding): sizes, context length, adjustable dimensions
- [Qwen3-Embedding model card](https://huggingface.co/Qwen/Qwen3-Embedding-8B-GGUF): 0.6B variant at 1,024 dimensions, instruction-aware queries
- [Ollama embedding model limits](https://localaimaster.com/blog/best-ollama-embedding-models): default truncation behaviour and `num_ctx`
- [pgvector Docker images](https://docs.pgedge.com/pgvector/v0-8-2/additional-installation-methods/): `pgvector/pgvector` tags for 0.8.2 on Postgres 17
- [HNSW indexes and iterative scans in pgvector](https://supabase.com/docs/guides/ai/vector-indexes/hnsw-indexes.md)
- [tree-sitter-language-pack](https://pypi.org/project/tree-sitter-language-pack): prebuilt parsers for Python
- [MCP Python SDK](https://github.com/sd2k/python-sdk): `FastMCP` servers and stdio transport
- [cAST: structural chunking via abstract syntax trees](https://arxiv.org/html/2506.15655v2) (Findings of EMNLP 2025)
- [Amazon Titan Text Embeddings V2](https://aws.amazon.com/blogs/aws/amazon-titan-text-v2-now-available-in-amazon-bedrock-optimized-for-improving-rag) (AWS News Blog)
