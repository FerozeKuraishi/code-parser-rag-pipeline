"""Regenerate the fictional acme-pay v2 error-code PDF fixture (deterministic bytes).

bash scripts/kb-wsl.sh python scripts/make-vendor-pdf.py
"""

from pathlib import Path

import pymupdf

TARGET = Path(__file__).parents[1] / "corpus/vendor/acme-pay/v2/error-codes.pdf"
ROWS = [
    ("AP-402", "Card declined", "Do not retry; ask for another card"),
    ("AP-409", "Duplicate idempotency key", "Return the original charge"),
    ("AP-429", "Rate limited", "Retry after the Retry-After header"),
    ("AP-500", "Processor unavailable", "Retry with exponential backoff"),
]


def main():
    doc = pymupdf.open()
    page = doc.new_page(width=595, height=842)
    page.insert_text((56, 80), "Acme Pay v2 Error Codes", fontsize=20, fontname="hebo")
    page.insert_text(
        (56, 112),
        "Charges API errors returned in the error.code field of v2 responses.",
        fontsize=11,
    )
    page.insert_text((56, 150), "Charge errors", fontsize=15, fontname="hebo")
    left, top, widths, height = 56, 170, (90, 170, 220), 26
    header = ("Code", "Meaning", "Client action")
    for row_index, row in enumerate((header, *ROWS)):
        y = top + row_index * height
        x = left
        for width, value in zip(widths, row, strict=True):
            page.draw_rect(pymupdf.Rect(x, y, x + width, y + height), color=(0, 0, 0), width=0.8)
            page.insert_text(
                (x + 6, y + 17), value, fontsize=10, fontname="hebo" if row_index == 0 else "helv"
            )
            x += width
    doc.set_metadata(
        {
            "title": "Acme Pay v2 Error Codes",
            "author": "Acme Pay (fictional fixture)",
            "creationDate": "D:20261112000000Z",
            "modDate": "D:20261112000000Z",
            "producer": "kb-local fixture",
            "creator": "scripts/make-vendor-pdf.py",
        }
    )
    TARGET.write_bytes(doc.tobytes(garbage=4, deflate=True, no_new_id=True))
    print(f"wrote {TARGET.relative_to(TARGET.parents[4])} ({TARGET.stat().st_size} bytes)")


if __name__ == "__main__":
    main()
