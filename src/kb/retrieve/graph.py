"""Bounded breadth-first impact traversal; returned artifacts remain reader-RLS filtered."""

import re
from collections import defaultdict

import psycopg
from pydantic import BaseModel

# One path template segment; Python `re` and Postgres ARE read this pattern identically.
TEMPLATE = r"\{[^}/]*\}"
_TEMPLATE = re.compile(TEMPLATE)


def api_shape(key):
    """Route identity per OpenAPI: templated paths differing only in names are identical."""
    return _TEMPLATE.sub("{}", key) if key.startswith("api:") else None


def _route_peers(conn, frontier, visited):
    """Same-shape API keys are one node, so they share the depth/rel of their frontier peer."""
    shapes = {}
    for key in sorted(frontier):
        shape = api_shape(key)
        if shape is not None:
            shapes.setdefault(shape, visited[key])
    if not shapes:
        return set()
    rows = conn.execute(
        "SELECT key FROM ("
        "SELECT src_key AS key FROM kb_edge WHERE src_key LIKE 'api:%%' "
        "UNION SELECT dst_key FROM kb_edge WHERE dst_key LIKE 'api:%%' "
        "UNION SELECT nkey FROM kb_chunk WHERE is_current AND nkey LIKE 'api:%%') keys "
        "WHERE regexp_replace(key, %s, '{}', 'g') = ANY(%s) ORDER BY key LIMIT 1001",
        (TEMPLATE, sorted(shapes)),
    ).fetchall()
    if len(rows) > 1000:
        raise ValueError("Impact route equivalence exceeded its budget")
    added = set()
    for (key,) in rows:
        shape = api_shape(key)
        if key not in visited and shape in shapes:
            visited[key] = shapes[shape]
            added.add(key)
    return added


class ImpactHit(BaseModel):
    nkey: str
    citation: str
    depth: int
    rel: str | None
    source_type: str
    artifact_kind: str
    layer: int


# An edge `src -rel-> dst` normally means src depends on dst (reads, calls, uses_type, contains:
# a parent depends on its children, calls_api, route_alias...). For these, dst depends on src.
FORWARD = ("configures", "exposes", "produces", "schema_of")
DIRECTIONS = {"dependents", "both"}


def _edge_query(direction):
    if direction == "both":
        return "(src_key=ANY(%(keys)s) OR dst_key=ANY(%(keys)s))"
    # Dependents: follow each relation against its dependency arrow, so a change propagates
    # to what is affected by it rather than to everything it touches.
    return (
        "((dst_key=ANY(%(keys)s) AND rel<>ALL(%(forward)s)) "
        "OR (src_key=ANY(%(keys)s) AND rel=ANY(%(forward)s)))"
    )


def impact(config, nkey, *, groups, hops=8, rels=None, limit=200, direction="dependents"):
    if not nkey.strip() or len(nkey) > 1000 or not 0 <= hops <= 16 or not 1 <= limit <= 500:
        raise ValueError("Impact needs a key, 0-16 hops and a limit between 1 and 500")
    if direction not in DIRECTIONS:
        raise ValueError("Impact direction must be dependents or both")
    if not groups or any(not value.strip() or "," in value for value in groups):
        raise ValueError("Impact requires explicit valid caller groups")
    if rels is not None and (len(rels) > 30 or any(not value or len(value) > 64 for value in rels)):
        raise ValueError("Invalid relationship filter")
    visited, frontier = {nkey: (0, None)}, {nkey}
    with psycopg.connect(config.reader_db_url, connect_timeout=20) as conn:
        conn.execute("SET TRANSACTION ISOLATION LEVEL REPEATABLE READ READ ONLY")
        conn.execute("SELECT set_config('kb.groups',%s,true)", (",".join(groups),))
        conn.execute("SET LOCAL statement_timeout='15s'")
        for depth in range(1, hops + 1):
            if not frontier or rels == []:
                break
            frontier |= _route_peers(conn, frontier, visited)
            rows = conn.execute(
                "SELECT src_key,rel,dst_key FROM kb_edge WHERE "
                + _edge_query(direction)
                + " AND (%(rels)s::text[] IS NULL OR rel=ANY(%(rels)s)) "
                "ORDER BY src_key,rel,dst_key LIMIT 50001",
                {"keys": sorted(frontier), "forward": list(FORWARD), "rels": rels},
            ).fetchall()
            if len(rows) > 50_000:
                raise ValueError("Impact frontier exceeded its edge budget")
            upcoming = {}
            for source, rel, target in rows:
                if direction == "both":
                    reached = [
                        key
                        for key, side in ((target, source), (source, target))
                        if side in frontier
                    ]
                else:
                    reached = [target] if rel in FORWARD else [source]
                for key in reached:
                    if key not in visited:
                        upcoming.setdefault(key, (depth, rel))
            if len(visited) + len(upcoming) > 5000:
                raise ValueError(
                    "Impact traversal exceeded the node budget; reduce hops or relationships"
                )
            visited.update(upcoming)
            frontier = set(upcoming)
        if hops and rels != []:
            _route_peers(conn, frontier, visited)  # Final hop: include equivalent operations.
        if len(visited) > 5000:
            raise ValueError(
                "Impact traversal exceeded the node budget; reduce hops or relationships"
            )
        rows = conn.execute(
            "SELECT nkey,repo,commit_sha,path,start_line,end_line,source_type,artifact_kind,layer "
            "FROM kb_chunk WHERE is_current AND layer<>2 AND nkey=ANY(%s) "
            "ORDER BY nkey,repo,path,part",
            (list(visited),),
        ).fetchall()
    hits = {}
    for row in rows:
        hit = ImpactHit(
            nkey=row[0],
            citation=f"{row[1]}@{row[2]}:{row[3]}#L{row[4]}-L{row[5]}",
            depth=visited[row[0]][0],
            rel=visited[row[0]][1],
            source_type=row[6],
            artifact_kind=row[7],
            layer=row[8],
        )
        # Split parts can share one citation; impact reports artifacts, not chunk parts.
        hits.setdefault((hit.nkey, hit.citation), hit)
    return sorted(hits.values(), key=lambda hit: (hit.depth, hit.nkey, hit.citation))[:limit]


def grouped_dependents(config, nkey, *, groups, hops=2, rels=None, limit=200):
    result = defaultdict(list)
    hits = impact(
        config, nkey, groups=groups, hops=hops, rels=rels, limit=limit, direction="dependents"
    )
    for hit in hits:
        if hit.depth:
            result[hit.rel].append(hit.model_dump())
    return dict(result)
