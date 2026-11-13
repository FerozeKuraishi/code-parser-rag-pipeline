-- sql/002_rls.sql: ingest runs as the table owner; search runs as kb_reader
-- Development-only credential; do not reset an existing role's password.
DO $$
BEGIN
  IF NOT EXISTS (SELECT FROM pg_roles WHERE rolname = 'kb_reader') THEN
    CREATE ROLE kb_reader LOGIN NOSUPERUSER NOCREATEDB NOCREATEROLE NOINHERIT
      NOBYPASSRLS PASSWORD 'kb_reader';
  ELSIF EXISTS (
    SELECT FROM pg_roles WHERE rolname = 'kb_reader' AND (rolsuper OR rolbypassrls)
  ) THEN
    RAISE EXCEPTION 'Existing kb_reader role must not bypass row security';
  END IF;
END $$;
GRANT USAGE ON SCHEMA public TO kb_reader;
GRANT SELECT ON kb_chunk, kb_embedding, kb_edge, kb_repo TO kb_reader;
ALTER TABLE kb_chunk     ENABLE ROW LEVEL SECURITY;
ALTER TABLE kb_embedding ENABLE ROW LEVEL SECURITY;
CREATE POLICY by_group ON kb_chunk FOR SELECT TO kb_reader
  USING (acl_groups && string_to_array(current_setting('kb.groups', true), ','));
CREATE POLICY by_group ON kb_embedding FOR SELECT TO kb_reader
  USING (acl_groups && string_to_array(current_setting('kb.groups', true), ','));
-- Each search: BEGIN; SET LOCAL kb.groups = 'public,payments'; ...; COMMIT;
-- An unset kb.groups yields NULL, so the default is deny.
