from pathlib import Path

import pytest
from tree_sitter_language_pack import get_parser

from kb.parse.java import OversizeUnitError
from kb.parse.structural import SyntaxSpan, pack_spans, partition_syntax, syntax_span


def test_adjacent_spans_pack_without_changing_source_or_order():
    data = b"aa bb cc dd"
    assert pack_spans(data, [(0, 3), (3, 6), (6, 9), (9, 11)], lambda b: len(b) <= 6) == [
        (0, 6),
        (6, 11),
    ]


@pytest.mark.parametrize("spans", [[(-1, 2)], [(0, 20)], [(0, 3), (2, 5)], [(0, 2), (3, 4)]])
def test_packer_rejects_invalid_or_disconnected_spans(spans):
    with pytest.raises(ValueError):
        pack_spans(b"abcdef", spans, lambda _: True)


@pytest.mark.parametrize("language", ["python", "kotlin", "javascript", "html"])
def test_shared_engine_preserves_every_source_byte_and_respects_budget(language):
    if language == "python":
        data = ("def example():\n" + "    value = 1\n" * 45 + "    return value\n").encode()
    elif language == "kotlin":
        data = ("fun example() {\n" + '    println("value")\n' * 45 + "}\n").encode()
    elif language == "javascript":
        data = ("function example() {\n" + '    console.log("value");\n' * 45 + "}\n").encode()
    else:
        data = ("<main>\n" + "<p>Example text</p>\n" * 45 + "</main>\n").encode()
    tree = get_parser(language).parse(data)
    spans = partition_syntax(syntax_span(tree.root_node), data, lambda b: len(b) <= 160)
    assert len(spans) > 1
    assert b"".join(data[start:end] for start, end in spans) == data
    assert all(0 < end - start <= 160 for start, end in spans)


def test_oversize_terminal_fails_without_source_in_error():
    with pytest.raises(OversizeUnitError) as error:
        partition_syntax(SyntaxSpan(0, 100), b"private" * 20, lambda b: len(b) < 30)
    assert "private" not in str(error.value)


def test_packer_may_keep_a_large_child_when_only_the_soft_merge_budget_is_exceeded():
    assert pack_spans(b"abcdefghij", [(0, 8), (8, 10)], lambda b: len(b) <= 4) == [(0, 8), (8, 10)]


def test_authored_language_fixtures_have_valid_grammars():
    fixtures = Path(__file__).parents[1] / "fixtures/structural"
    for filename, language in [("sample.kt", "kotlin"), ("sample.js", "javascript")]:
        assert (
            not get_parser(language).parse((fixtures / filename).read_bytes()).root_node.has_error
        )
