"""Vendor PDF to Markdown with page markers; ruled tables become standalone Markdown tables.

PyMuPDF is used directly (its `find_tables` emits Markdown) rather than pymupdf4llm, whose
current releases pull in an ONNX layout model; see docs/build-status.md (M7).
"""

import contextlib
import io
import logging
from collections import Counter
from functools import lru_cache

PAGE = "<!-- page {} -->"
MAX_PAGES = 200


@lru_cache(maxsize=1)
def _pymupdf():
    try:
        import pymupdf
    except ImportError:
        raise RuntimeError(
            "PyMuPDF is required to parse vendor PDF documents; install optional PDF support"
        ) from None
    # MuPDF notices would otherwise print to stdout and corrupt JSON or MCP output.
    pymupdf.set_messages(pylogging=True, pylogging_level=logging.DEBUG)
    pymupdf.TOOLS.mupdf_display_errors(False)
    pymupdf.TOOLS.mupdf_display_warnings(False)
    return pymupdf


def _lines(page, tables, pymupdf):
    boxes = [pymupdf.Rect(table.bbox) for table in tables]
    for block in page.get_text("dict")["blocks"]:
        for line in block.get("lines", []):
            box = pymupdf.Rect(line["bbox"])
            if any(box.intersects(table) for table in boxes):
                continue
            spans = [span for span in line["spans"] if span["text"].strip()]
            if spans:
                text = " ".join("".join(span["text"] for span in spans).split())
                yield box, max(span["size"] for span in spans), text


def pdf_to_markdown(raw: bytes) -> str:
    pymupdf = _pymupdf()
    try:
        doc = pymupdf.open(stream=raw, filetype="pdf")
    except (RuntimeError, ValueError):
        raise ValueError("Unreadable PDF document") from None
    with doc:
        if doc.page_count > MAX_PAGES:
            raise ValueError("PDF exceeds the vendor document page budget")
        pages = []
        for page in doc:
            # find_tables print()s an advisory to stdout; keep stdout protocol-clean.
            with contextlib.redirect_stdout(io.StringIO()):
                tables = page.find_tables().tables
            pages.append((page, tables, list(_lines(page, tables, pymupdf))))
        # Body size is the size carrying the most characters; larger text is a heading.
        sizes = Counter()
        for _, _, lines in pages:
            for _, size, text in lines:
                sizes[round(size)] += len(text)
        body = sizes.most_common(1)[0][0] if sizes else 10
        out = []
        for number, (_, tables, lines) in enumerate(pages, 1):
            out.append(PAGE.format(number))
            items = []
            for box, size, text in lines:
                if size >= body * 1.6:
                    text = "# " + text
                elif size >= body * 1.25:
                    text = "## " + text
                items.append((round(box.y0, 1), round(box.x0, 1), text))
            for table in tables:
                box = pymupdf.Rect(table.bbox)
                items.append((round(box.y0, 1), round(box.x0, 1), table.to_markdown().strip()))
            for _, _, text in sorted(items):
                out.extend(["", text])
            out.append("")
        return "\n".join(out).strip() + "\n"
