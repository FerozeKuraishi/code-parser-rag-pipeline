from kb.parse.registry import expand_dependencies, snapshot_documents


def test_java_properties_latin1_is_supported_without_misreading_utf8(tmp_path):
    (tmp_path / "messages.properties").write_bytes("label=café\n".encode("iso-8859-1"))
    (tmp_path / "application.properties").write_bytes("label=café\n".encode())
    documents = snapshot_documents(tmp_path)
    assert documents["messages.properties"] == documents["application.properties"] == "label=café\n"


def test_dependencies_expand_transitively_and_keep_unrelated_files_unchanged():
    dependencies = {
        "api.yml": ["schema.json"],
        "consumer.md": ["api.yml"],
        "other.ts": ["other.html"],
    }
    assert expand_dependencies({"schema.json"}, dependencies) == {
        "schema.json",
        "api.yml",
        "consumer.md",
    }
    assert expand_dependencies(None, dependencies) is None


def test_one_undecodable_file_is_skipped_not_fatal_to_the_whole_snapshot(tmp_path, caplog):
    from kb.parse.registry import snapshot_documents

    (tmp_path / "good.sql").write_text("CREATE TABLE owners (id INTEGER PRIMARY KEY);\n")
    (tmp_path / "legacy.sql").write_bytes("-- donn\xe9es\nSELECT 1;\n".encode("latin-1"))
    skipped = []
    documents = snapshot_documents(tmp_path, skipped=skipped)
    assert set(documents) == {"good.sql"} and skipped == ["legacy.sql"]
    assert "legacy.sql" in caplog.text and "donn" not in caplog.text  # path only, no content
