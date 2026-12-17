from pathlib import Path

from kb.config import Chunking
from kb.parse.typescript import TypeScriptChunker
from kb.tokens import token_count


def test_oversized_html_preserves_source_citations_and_embedded_script():
    fixture = (Path(__file__).parents[1] / "fixtures/structural/template.html").read_text()
    paragraphs = "".join(f"<p>Résumé item {i}</p>\n" for i in range(150))
    statements = "".join(f"value += {i};\n" for i in range(200))
    text = fixture.replace("  <section>", paragraphs + "  <section>").replace(
        "return value + 1;", statements + "return value + 1;"
    )
    parser = TypeScriptChunker(
        settings=Chunking(target_min=30, target_max=160, hard_max=250), groups=["private"]
    )
    chunks, edges = parser.parse("demo", "view.html", text, "sha")
    assert len(chunks) > 2
    assert "".join(c.content for c in chunks) == text
    assert [c.part for c in chunks] == list(range(1, len(chunks) + 1))
    assert len({c.chunk_id for c in chunks}) == len(chunks)
    assert not edges
    for c in chunks:
        assert c.nkey == "ts:view.html#template" and c.acl_groups == ["private"]
        assert token_count(c.embed_text) <= 250
        assert 1 <= c.start_line <= c.end_line <= len(text.splitlines())
        assert c.citation == f"demo@sha:view.html#L{c.start_line}-L{c.end_line}"


def test_small_html_keeps_existing_identity_and_content():
    text = "\n<p>hello</p>\n"
    chunks, _ = TypeScriptChunker().parse("demo", "view.html", text, "sha")
    assert len(chunks) == 1 and chunks[0].part == 1
    assert chunks[0].content == text.strip()
    assert chunks[0].start_line == chunks[0].end_line == 2
