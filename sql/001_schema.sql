-- sql/001_schema.sql
CREATE EXTENSION IF NOT EXISTS vector;
CREATE EXTENSION IF NOT EXISTS pg_trgm;

CREATE TABLE kb_repo (
  repo             text PRIMARY KEY,
  url              text NOT NULL,
  branch           text NOT NULL DEFAULT 'main',
  acl_groups       text[] NOT NULL CHECK (cardinality(acl_groups) > 0),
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
  layer           smallint NOT NULL CHECK (layer BETWEEN 1 AND 4),
  status          text,               -- layers 3-4: draft|verified|stale
  repo text NOT NULL REFERENCES kb_repo, path text NOT NULL, commit_sha text NOT NULL,
  symbol text, parent_id text, part int NOT NULL DEFAULT 1 CHECK (part > 0),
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
  retired_at      timestamptz,
  CHECK (start_line IS NULL OR start_line > 0),
  CHECK (end_line IS NULL OR (start_line IS NOT NULL AND end_line >= start_line))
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
