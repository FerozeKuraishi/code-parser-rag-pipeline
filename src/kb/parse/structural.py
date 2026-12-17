"""Shared lossless syntax-tree splitting; adapters supply budgets and semantic metadata."""

from collections.abc import Callable
from dataclasses import dataclass

from kb.parse.java import OversizeUnitError
from kb.parse.structural_pack import pack_spans


@dataclass(frozen=True)
class SyntaxSpan:
    start: int
    end: int
    children: tuple["SyntaxSpan", ...] = ()


def syntax_span(node, *, children=None, depth=0):
    """Adapt a concrete syntax tree without discarding anonymous tokens or source gaps."""
    if depth > 160:
        raise ValueError("Syntax tree exceeds its structural depth budget")
    nested = children(node) if children is not None else None
    if nested is None:
        nested = tuple(
            syntax_span(child, children=children, depth=depth + 1)
            for child in node.children
            if child.end_byte > child.start_byte
        )
    return SyntaxSpan(node.start_byte, node.end_byte, tuple(nested))


def partition_syntax(
    root: SyntaxSpan,
    data: bytes,
    fits: Callable[[bytes], bool],
    *,
    merge_fits: Callable[[bytes], bool] | None = None,
) -> list[tuple[int, int]]:
    """Recursively split oversized nodes, then greedily merge their adjacent children.

    Output ranges cover every original byte in root, including comments and whitespace.
    fits must include all adapter headers/context in its hard-budget calculation. merge_fits
    may set a smaller soft target; an intact child below the hard budget remains whole.
    """

    def split(node, start, end, depth):
        if not 0 <= start < end <= len(data) or depth > 160:
            raise ValueError("Invalid or excessively deep structural source range")
        if fits(data[start:end]):
            return [(start, end)]
        if not node.children:
            raise OversizeUnitError("Indivisible syntax unit exceeds the hard token budget")
        result, cursor = [], start
        for index, child in enumerate(node.children):
            if not cursor <= child.start < child.end <= end:
                raise ValueError("Syntax children overlap or escape their source range")
            stop = end if index == len(node.children) - 1 else child.end
            result.extend(split(child, cursor, stop, depth + 1))
            cursor = stop
        return pack_spans(data, result, merge_fits or fits)

    if root.start == root.end:
        return []
    return split(root, root.start, root.end, 0)
