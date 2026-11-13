"""Read-only lookups behind the MCP tools; every query runs as kb_reader under RLS.

Missing and unauthorized keys look identical (empty results), so existence never leaks.
"""

import re

import psycopg
from pydantic import BaseModel

from kb.retrieve.graph import TEMPLATE, api_shape

LABELS = {1: "extracted", 2: "inferred", 3: "draft", 4: "verified"}
METHODS = {"GET", "PUT", "POST", "DELETE", "PATCH", "HEAD", "OPTIONS", "TRACE"}
COLUMNS = (
    "chunk_id,nkey,repo,commit_sha,path,start_line,end_line,layer,source_type,artifact_kind,"
    "part,content,parent_id,status"
)


class Artifact(BaseModel):
    nkey: str
    citation: str
    layer: int
    label: str
    source_type: str
    artifact_kind: str
    part: int
    content: str


class Symbol(BaseModel):
    nkey: str
    parts: list[Artifact]
    parent: Artifact | None = None
    summary: Artifact | None = None


class Link(BaseModel):
    nkey: str
    citation: str
    source_type: str
    artifact_kind: str


class ApiContract(BaseModel):
    method: str
    path: str
    operations: list[Artifact]
    exposed_by: list[Link]
    called_by: list[Link]


class Citation(BaseModel):
    nkey: str
    cited_commit: str


class ContextItem(BaseModel):
    nkey: str
    citation: str
    layer: int
    label: str
    status: str | None
    content: str
    citations: list[Citation]


class BusinessContext(BaseModel):
    domain: str
    verified: list[ContextItem]
    drafts: list[ContextItem]


class VendorIntegration(BaseModel):
    vendor: str
    registry: list[Artifact]
    versions: list[str]
    docs: list[Artifact]
    adapters: list[Link]
    network_paths: list[str]


def _reader(config, groups):
    if not groups or any(not group.strip() or "," in group for group in groups):
        raise ValueError("Lookups require explicit valid caller groups")
    conn = psycopg.connect(config.reader_db_url, connect_timeout=20)
    conn.execute("SET TRANSACTION ISOLATION LEVEL REPEATABLE READ READ ONLY")
    conn.execute("SELECT set_config('kb.groups',%s,true)", (",".join(groups),))
    conn.execute("SET LOCAL statement_timeout='15s'")
    return conn


def _citation(row):
    return f"{row[2]}@{row[3]}:{row[4]}#L{row[5]}-L{row[6]}"


def _artifact(row):
    return Artifact(
        nkey=row[1],
        citation=_citation(row),
        layer=row[7],
        label=LABELS[row[7]],
        source_type=row[8],
        artifact_kind=row[9],
        part=row[10],
        content=row[11],
    )


def _first_parts(rows):
    """One row per artifact (nkey, repo, path): the lowest part, preserving query order."""
    seen, kept = set(), []
    for row in rows:
        if (row[1], row[2], row[4]) not in seen:
            seen.add((row[1], row[2], row[4]))
            kept.append(row)
    return kept


def _links(conn, keys):
    rows = conn.execute(
        f"SELECT {COLUMNS} FROM kb_chunk WHERE is_current AND layer<>2 AND nkey=ANY(%s) "
        "ORDER BY nkey,repo,path,part",
        (sorted(keys),),
    ).fetchall()
    return [
        Link(nkey=row[1], citation=_citation(row), source_type=row[8], artifact_kind=row[9])
        for row in _first_parts(rows)
    ]


def get_symbol(config, nkey, *, groups):
    if not nkey.strip() or len(nkey) > 1000:
        raise ValueError("A symbol needs a natural key of at most 1000 characters")
    with _reader(config, groups) as conn:
        rows = conn.execute(
            f"SELECT {COLUMNS} FROM kb_chunk WHERE is_current AND layer<>2 AND nkey=%s "
            "ORDER BY repo,path,part",
            (nkey,),
        ).fetchall()
        parent = summary = None
        if rows and rows[0][12] is not None:
            found = conn.execute(
                f"SELECT {COLUMNS} FROM kb_chunk WHERE is_current AND chunk_id=%s", (rows[0][12],)
            ).fetchone()
            parent = _artifact(found) if found else None
        if rows:
            found = conn.execute(
                f"SELECT {COLUMNS} FROM kb_chunk WHERE is_current AND layer=2 "
                "AND parent_id=ANY(%s) ORDER BY generated_at DESC NULLS LAST,chunk_id LIMIT 1",
                ([row[0] for row in rows],),
            ).fetchone()
            summary = _artifact(found) if found else None
    return Symbol(nkey=nkey, parts=[_artifact(row) for row in rows], parent=parent, summary=summary)


def get_api_contract(config, method, path, *, groups):
    method = method.upper()
    if method not in METHODS:
        raise ValueError("Unknown HTTP method")
    if not path.startswith("/") or len(path) > 500 or any(c.isspace() for c in path):
        raise ValueError("An API path must start with / and contain no whitespace")
    shape = api_shape(f"api:{method} {path}")
    with _reader(config, groups) as conn:
        # A client-visible alias (server prefix + route) maps to the contract route.
        aliases = conn.execute(
            "SELECT src_key,dst_key FROM kb_edge WHERE rel='route_alias' "
            "AND regexp_replace(src_key,%s,'{}','g')=%s",
            (TEMPLATE, shape),
        ).fetchall()
        shapes = {shape} | {api_shape(dst) for _, dst in aliases}
        rows = conn.execute(
            f"SELECT {COLUMNS} FROM kb_chunk WHERE is_current AND artifact_kind='operation' "
            "AND regexp_replace(nkey,%s,'{}','g')=ANY(%s) ORDER BY nkey,repo,path,part",
            (TEMPLATE, sorted(shapes)),
        ).fetchall()
        operations = [_artifact(row) for row in _first_parts(rows)]
        # Aliases of the resolved contract routes are also what clients call.
        alias_shapes = {
            api_shape(row[0])
            for row in conn.execute(
                "SELECT src_key FROM kb_edge WHERE rel='route_alias' "
                "AND regexp_replace(dst_key,%s,'{}','g')=ANY(%s)",
                (TEMPLATE, sorted(shapes)),
            ).fetchall()
        }

        def sources(rel, targets):
            return {
                row[0]
                for row in conn.execute(
                    "SELECT DISTINCT src_key FROM kb_edge WHERE rel=%s "
                    "AND regexp_replace(dst_key,%s,'{}','g')=ANY(%s)",
                    (rel, TEMPLATE, sorted(targets)),
                ).fetchall()
            }

        exposed_by = _links(conn, sources("exposes", shapes))
        called_by = _links(conn, sources("calls_api", shapes | alias_shapes))
    return ApiContract(
        method=method,
        path=path,
        operations=operations,
        exposed_by=exposed_by,
        called_by=called_by,
    )


def get_business_context(config, domain, query=None, *, groups):
    if not re.fullmatch(r"[A-Za-z0-9_.-]{1,200}", domain):
        raise ValueError("A domain is 1-200 letters, digits, dots, dashes or underscores")
    if query is not None and (not query.strip() or len(query) > 500):
        raise ValueError("A context query must be nonblank and at most 500 characters")
    with _reader(config, groups) as conn:
        rows = conn.execute(
            f"SELECT {COLUMNS} FROM kb_chunk WHERE is_current AND layer IN (3,4) AND domain=%s "
            "AND (%s::text IS NULL OR tsv @@ plainto_tsquery('simple',%s)) "
            "ORDER BY layer DESC,nkey,part LIMIT 200",
            (domain, query, query),
        ).fetchall()
        cited = {}
        for item, key, commit in conn.execute(
            "SELECT item_id,nkey,cited_commit FROM kb_citation WHERE item_id=ANY(%s) "
            "ORDER BY item_id,nkey",
            ([row[0] for row in rows],),
        ).fetchall():
            cited.setdefault(item, []).append(Citation(nkey=key, cited_commit=commit))
    verified, drafts = [], []
    for row in rows:
        stale = row[7] == 4 and row[13] == "stale"
        item = ContextItem(
            nkey=row[1],
            citation=_citation(row),
            layer=row[7],
            label="stale" if stale else LABELS[row[7]],
            status=row[13],
            content=row[11],
            citations=cited.get(row[0], []),
        )
        (verified if row[7] == 4 and not stale else drafts).append(item)
    return BusinessContext(domain=domain, verified=verified, drafts=drafts)


def get_vendor_integration(config, vendor, *, groups):
    if not re.fullmatch(r"[a-z0-9][a-z0-9._-]{0,99}", vendor):
        raise ValueError("A vendor id is lowercase letters, digits, dots, dashes or underscores")
    key = f"integration:{vendor}"
    with _reader(config, groups) as conn:
        registry = conn.execute(
            f"SELECT {COLUMNS} FROM kb_chunk WHERE is_current AND nkey=%s ORDER BY repo,path,part",
            (key,),
        ).fetchall()
        linked = {}
        # kb_edge has no ACL: only a caller who can see the registry entry gets its links.
        for rel, target in (
            conn.execute(
                "SELECT rel,dst_key FROM kb_edge WHERE src_key=%s ORDER BY rel,dst_key", (key,)
            ).fetchall()
            if registry
            else []
        ):
            linked.setdefault(rel, set()).add(target)
        # uses_version targets the pinned doc set, vendor:<vendor>:<version>.
        versions = sorted(
            target.split(":")[2]
            for target in linked.get("uses_version", ())
            if target.startswith(f"vendor:{vendor}:") and target.count(":") == 2
        )
        docs = conn.execute(
            f"SELECT {COLUMNS} FROM kb_chunk WHERE is_current AND source_type='vendor' "
            "AND vendor_id=%s AND (cardinality(%s::text[])=0 OR split_part(nkey,':',3)=ANY(%s)) "
            "ORDER BY nkey,part LIMIT 100",
            (vendor, versions, versions),
        ).fetchall()
        adapters = _links(conn, linked.get("integrates_with", set()))
    return VendorIntegration(
        vendor=vendor,
        registry=[_artifact(row) for row in registry],
        versions=versions,
        docs=[_artifact(row) for row in docs],
        adapters=adapters,
        network_paths=sorted(linked.get("network_path", ())),
    )
