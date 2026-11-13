-- sql/003_citation_read.sql: business-context lookups return each item's citations.
-- A citation is visible only together with its item: the subquery runs under kb_chunk's
-- reader policy, so a caller never learns what a hidden item cites. Ingest (table owner)
-- is unaffected because owners bypass row security unless it is forced.
GRANT SELECT ON kb_citation TO kb_reader;
ALTER TABLE kb_citation ENABLE ROW LEVEL SECURITY;
CREATE POLICY by_item ON kb_citation FOR SELECT TO kb_reader
  USING (EXISTS (SELECT 1 FROM kb_chunk c WHERE c.chunk_id = kb_citation.item_id));
