"""Lossless oversized HTML templates with JavaScript/CSS grammar injection."""

from tree_sitter_language_pack import get_parser

from kb.parse.structural import SyntaxSpan, partition_syntax, syntax_span
from kb.tokens import token_count


def _shift(span, offset):
    return SyntaxSpan(
        span.start + offset,
        span.end + offset,
        tuple(_shift(child, offset) for child in span.children),
    )


def template_chunks(builder, repo, path, text, sha):
    key = f"ts:{path}#template"
    header = f"Repository: {repo}\nPath: {path}\nLanguage: HTML\nSymbol: {key}\nKind: template\n\n"

    def make(content, first, last, part):
        return builder.make(
            repo,
            path,
            sha,
            nkey=key,
            kind="template",
            content=content,
            start_line=first,
            end_line=last,
            part=part,
            language="HTML",
            canonical=content,
        )

    if token_count(header + text.strip()) <= builder.settings.hard_max:
        nonblank = [i for i, line in enumerate(text.splitlines(), 1) if line.strip()]
        return [make(text.strip(), nonblank[0], nonblank[-1], 1)]
    data = text.encode()
    root = get_parser("html").parse(data).root_node

    def injected(node):
        if node.type != "raw_text" or node.parent is None:
            return None
        language = {"script_element": "javascript", "style_element": "css"}.get(node.parent.type)
        if language is None:
            return None
        # A different script MIME type or a template expression may not be JavaScript.
        # An erroneous injected tree is never used to imply semantic structure.
        child = get_parser(language).parse(data[node.start_byte : node.end_byte]).root_node
        if child.has_error:
            return None
        return (_shift(syntax_span(child), node.start_byte),)

    spans = partition_syntax(
        syntax_span(root, children=injected),
        data,
        lambda b: token_count(header + b.decode()) <= builder.settings.hard_max,
        merge_fits=lambda b: token_count(header + b.decode()) <= builder.settings.target_max,
    )
    return [
        make(
            data[start:end].decode(),
            data.count(b"\n", 0, start) + 1,
            data.count(b"\n", 0, end - 1) + 1,
            part,
        )
        for part, (start, end) in enumerate(spans, 1)
    ]
