from kb.evaluation.baseline import fixed_documents


def test_fixed_character_chunks_preserve_text_and_map_true_line_overlaps():
    text = "a\n" * 600
    docs = fixed_documents(
        "demo",
        "abc",
        "A.java",
        text,
        [("java:A", 1, 600), ("java:A#f()", 490, 510), ("java:A#g()", 550, 590)],
    )
    assert len(docs) == 2
    assert "".join(doc["content"] for doc in docs) == text
    assert docs[0]["citation"] == "demo@abc:A.java#L1-L500"
    assert docs[1]["citation"] == "demo@abc:A.java#L501-L600"
    assert "java:A#f()" in docs[0]["source_nkeys"]
    assert "java:A#g()" not in docs[0]["source_nkeys"]
    assert "java:A#g()" in docs[1]["source_nkeys"]
