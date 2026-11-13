from kb.parse.ddl import DDLChunker


def test_non_ddl_dialects_do_not_block_table_loading_and_alter_fks_attach():
    text = """DROP TABLE owners IF EXISTS;
INSERT IGNORE INTO owners VALUES(1,'sample');
CREATE TABLE owners(id INTEGER IDENTITY PRIMARY KEY);
CREATE TABLE pets(owner_id INTEGER);
ALTER TABLE pets ADD CONSTRAINT fk_owner FOREIGN KEY(owner_id) REFERENCES owners(id);
COMMENT ON TABLE owners IS 'Business owner details';
"""
    chunks, edges = DDLChunker().parse("demo", "schema.sql", text, "sha")
    assert {c.nkey for c in chunks} == {"table:PUBLIC.OWNERS", "table:PUBLIC.PETS"}
    assert any(
        e.src_key == "table:PUBLIC.PETS" and e.dst_key == "table:PUBLIC.OWNERS" for e in edges
    )
    assert "Business owner details" in next(c.content for c in chunks if c.nkey.endswith("OWNERS"))
