-- sql/004_repo_pin_and_indexes.sql: optional repository commit pins, job retry backoff,
-- and functional B-tree partial indexes for OpenAPI route-shape equivalence lookups.
ALTER TABLE kb_repo
  ADD COLUMN IF NOT EXISTS pinned_sha text
  CHECK (pinned_sha IS NULL OR pinned_sha ~ '^[0-9a-f]{40}$');

ALTER TABLE kb_job
  ADD COLUMN IF NOT EXISTS next_run_at timestamptz NOT NULL DEFAULT now();

CREATE INDEX IF NOT EXISTS kb_edge_src_api_shape_idx
  ON kb_edge (regexp_replace(src_key, '\{[^}/]*\}', '{}', 'g'))
  WHERE src_key LIKE 'api:%';

CREATE INDEX IF NOT EXISTS kb_edge_dst_api_shape_idx
  ON kb_edge (regexp_replace(dst_key, '\{[^}/]*\}', '{}', 'g'))
  WHERE dst_key LIKE 'api:%';

CREATE INDEX IF NOT EXISTS kb_chunk_nkey_api_shape_idx
  ON kb_chunk (regexp_replace(nkey, '\{[^}/]*\}', '{}', 'g'))
  WHERE is_current AND nkey LIKE 'api:%';
