"""Resolve layer 2 matches to their visible source and retain inferred provenance."""

from kb.models import SearchHit, SummaryAttachment


def render_hits(rows, *, distance=False):
    hits = []
    for row in rows:
        summary = (
            SummaryAttachment(content=row[9], generator_model=row[10], prompt_version=row[11])
            if row[9] is not None
            else None
        )
        hit = SearchHit(
            chunk_id=row[12],
            nkey=row[0],
            citation=f"{row[1]}@{row[2]}:{row[3]}#L{row[4]}-L{row[5]}",
            content=row[6],
            layer=row[7],
            score=1 - float(row[8]) if distance else float(row[8]),
            summary=summary,
        )
        hits.append(hit)
    return hits
