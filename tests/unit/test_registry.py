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
