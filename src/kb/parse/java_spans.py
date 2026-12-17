"""Statement-level byte ranges for oversized Java method bodies."""

from collections.abc import Callable

from kb.parse.java import OversizeUnitError
from kb.parse.structural import SyntaxSpan, partition_syntax

BLOCKY = frozenset(
    {
        "block",
        "if_statement",
        "for_statement",
        "enhanced_for_statement",
        "while_statement",
        "do_statement",
        "synchronized_statement",
        "try_statement",
        "try_with_resources_statement",
        "switch_expression",
        "switch_block_statement_group",
        "switch_rule",
        "labeled_statement",
    }
)

LOOPS = frozenset(
    {
        "for_statement",
        "enhanced_for_statement",
        "while_statement",
        "do_statement",
        "synchronized_statement",
    }
)

COMMENTS = frozenset({"line_comment", "block_comment"})

MAX_DEPTH = 100


def _span(node, depth) -> SyntaxSpan:
    return SyntaxSpan(
        node.start_byte, node.end_byte, _units(node, depth + 1) if node.type in BLOCKY else ()
    )


def _body(node, depth) -> tuple[SyntaxSpan, ...]:
    if node.type == "block":
        return _units(node, depth)
    else:
        return (_span(node, depth),)


def _units(node, depth) -> tuple[SyntaxSpan, ...]:
    if depth > MAX_DEPTH:
        raise OversizeUnitError("Java block nesting exceeds the split depth budget")
    out = []
    last_row = -1
    for index, child in enumerate(node.children):
        if not child.is_named or child.end_byte <= child.start_byte:
            continue
        field = node.field_name_for_child(index)
        if node.type in ("block", "constructor_body", "switch_block_statement_group"):
            if child.type in COMMENTS:
                if out and child.start_point.row == last_row:
                    out[-1] = SyntaxSpan(out[-1].start, child.end_byte, out[-1].children)
                    last_row = child.end_point.row
            elif child.type != "switch_label":
                out.append(_span(child, depth))
                last_row = child.end_point.row
        elif node.type == "if_statement":
            if field in ("consequence", "alternative"):
                out.extend(_body(child, depth))
        elif node.type in LOOPS:
            if field == "body":
                out.extend(_body(child, depth))
        elif node.type in ("try_statement", "try_with_resources_statement"):
            if field == "body":
                out.extend(_body(child, depth))
            elif child.type in ("catch_clause", "finally_clause"):
                for subchild in child.named_children:
                    if subchild.type == "block":
                        out.extend(_units(subchild, depth + 1))
                        break
        elif node.type == "switch_expression":
            if field == "body":
                out.extend(
                    _span(c, depth)
                    for c in child.named_children
                    if c.end_byte > c.start_byte and c.type not in COMMENTS
                )
        elif node.type == "switch_rule":
            if child.type != "switch_label":
                out.extend(_body(child, depth))
        elif node.type == "labeled_statement":
            if child.type != "identifier":
                out.extend(_body(child, depth))
    return tuple(out)


def split_body(
    block, data: bytes, fits: Callable[[bytes], bool], merge_fits: Callable[[bytes], bool]
) -> list[tuple[int, int]]:
    """Split a Java method body into statement-level byte ranges."""
    if (
        data[block.start_byte : block.start_byte + 1] != b"{"
        or data[block.end_byte - 1 : block.end_byte] != b"}"
        or block.end_byte - block.start_byte < 2
    ):
        raise OversizeUnitError("Java body has no braces to split")
    root = SyntaxSpan(block.start_byte + 1, block.end_byte - 1, _units(block, 0))
    return partition_syntax(root, data, fits, merge_fits=merge_fits)


def span_lines(data: bytes, start: int, end: int) -> tuple[int, int]:
    """Return the start and end line numbers for a byte range in the data."""
    piece = data[start:end]
    lead = len(piece) - len(piece.lstrip())
    trail = len(piece) - len(piece.rstrip())
    if lead == len(piece):
        line = data.count(b"\n", 0, start) + 1
        return (line, line)
    first = data.count(b"\n", 0, start + lead) + 1
    last = data.count(b"\n", 0, end - trail - 1) + 1
    return (first, last)
