"""kb context-pack: draft one domain's business rules from the index into the kb-context repo.

1. Inventory (no model): entry points in the domain scope from domains/<D>/domain.yaml.
2. Group (no model): connected components over behavioral links between entry points.
3. Extract: a local model drafts a named capability and its rules per group, from layer 1 code
   and existing layer 4 items only, under a JSON schema validated by pydantic (one retry).
4. Glossary from table and entity names (no model).
5. Self-check: a rule whose cites are not current keys from its own evidence is dropped into
   open-questions.md instead.
6. Files go to a new branch pack/<D>/<date>; merging it is the review step.

Evidence is read as kb_reader with the context repo's own groups, so a pack can never move code
into a context repo whose readers could not already see that code.
"""

import re
import subprocess
from collections import defaultdict
from dataclasses import dataclass
from datetime import date
from fnmatch import fnmatchcase
from pathlib import Path
from typing import Literal

import psycopg
import yaml
from pydantic import BaseModel, Field

from kb.citations import nkey_hash
from kb.tokens import token_count

PROMPT_VERSION = "rules-v1"
RULES_PROMPT = """You are documenting business rules for the {domain} domain from source code.
Use ONLY the code and summaries provided. For each rule: state it in one plain
sentence; list conditions, outcome and exceptions; cite every symbol or table it
depends on by natural key. Set confidence: high if explicit in code, medium if
inferred from conditions, low if you are guessing intent (say "appears to").
If you cannot cite it, do not state it: list it under open questions.
Never include data values or secrets. Output JSON matching the given schema."""
CAPABILITY = (
    "Also name the business capability these entry points form (a few words) and describe it "
    "in one or two sentences. Cite natural keys exactly as they appear after 'Key:' below."
)
GROUPING = ("reads", "writes", "calls", "exposes", "consumes", "produces", "references")
DOMAIN = re.compile(r"[a-z0-9][a-z0-9_-]{0,50}")
AUTHOR = ["-c", "user.name=kb context-pack", "-c", "user.email=context-pack@localhost"]


class Rule(BaseModel):
    statement: str = Field(min_length=10, max_length=500)
    conditions: list[str] = Field(default_factory=list, max_length=10)
    outcome: str = Field(default="", max_length=500)
    exceptions: list[str] = Field(default_factory=list, max_length=10)
    confidence: Literal["high", "medium", "low"]
    cites: list[str] = Field(min_length=1, max_length=10)


class CapabilityDraft(BaseModel):
    capability: str = Field(min_length=3, max_length=120)
    description: str = Field(default="", max_length=600)
    rules: list[Rule] = Field(default_factory=list, max_length=8)
    open_questions: list[str] = Field(default_factory=list, max_length=10)


@dataclass
class PackResult:
    branch: str
    rules: int
    open_questions: int
    diff_command: str


def _git(path, *args, check=True):
    return subprocess.run(
        ["git", "-C", str(path), *args], capture_output=True, text=True, check=check, timeout=120
    ).stdout


def _context_repo(config, name):
    with psycopg.connect(config.db_url, connect_timeout=20) as conn:
        row = conn.execute(
            "SELECT url,branch,acl_groups FROM kb_repo WHERE repo=%s", (name,)
        ).fetchone()
    if row is None or not Path(row[0]).is_absolute():
        raise ValueError("Register the context repository with `kb repo add --local` first")
    return Path(row[0]), row[1], list(row[2])


def _scope(path, branch, domain):
    try:
        raw = _git(path, "show", f"{branch}:domains/{domain}/domain.yaml")
    except subprocess.CalledProcessError:
        raise ValueError(
            "The context repo has no domains/<domain>/domain.yaml on its branch"
        ) from None
    scope = yaml.safe_load(raw)
    if (
        not isinstance(scope, dict)
        or not isinstance(scope.get("repos"), list)
        or not scope["repos"]
    ):
        raise ValueError("domain.yaml must list the repos in scope")
    # entry_points (optional) narrows a domain to natural-key glob patterns.
    lists = {key: scope.get(key) or [] for key in ("repos", "packages", "schemas", "entry_points")}
    if any(
        not isinstance(v, list) or not all(isinstance(i, str) for i in v) for v in lists.values()
    ):
        raise ValueError("domain.yaml repos, packages and schemas must be lists of strings")
    return lists


def _reader(config, groups):
    conn = psycopg.connect(config.reader_db_url, connect_timeout=20)
    conn.execute("SET TRANSACTION ISOLATION LEVEL REPEATABLE READ READ ONLY")
    conn.execute("SELECT set_config('kb.groups',%s,true)", (",".join(groups),))
    return conn


def _in_scope(key, scope):
    if key.startswith("java:") and scope["packages"]:
        return any(key[5:].startswith(package + ".") for package in scope["packages"])
    if key.startswith("table:") and scope["schemas"]:
        return any(key.upper().startswith(f"TABLE:{s.upper()}.") for s in scope["schemas"])
    return True


def inventory(conn, scope):
    """Entry points: exposing/consuming/producing units, API operations and scoped tables."""
    keys = {
        row[0]
        for row in conn.execute(
            "SELECT DISTINCT e.src_key FROM kb_edge e JOIN kb_chunk c ON c.nkey=e.src_key "
            "AND c.is_current AND c.layer=1 WHERE e.rel IN ('exposes','consumes','produces') "
            "AND c.repo=ANY(%s)",
            (scope["repos"],),
        )
    }
    keys |= {
        row[0]
        for row in conn.execute(
            "SELECT DISTINCT nkey FROM kb_chunk WHERE is_current AND layer=1 AND repo=ANY(%s) "
            "AND (artifact_kind='operation' OR (source_type='db' AND artifact_kind='table'))",
            (scope["repos"],),
        )
    }
    patterns = scope.get("entry_points") or []
    return sorted(
        key
        for key in keys
        if _in_scope(key, scope)
        and (not patterns or any(fnmatchcase(key, pattern) for pattern in patterns))
    )


def group(conn, entries, scope, *, max_size=12):
    """Connected components of entry points over behavioral links (no hub types)."""
    parent = {key: key for key in entries}

    def root(key):
        while parent[key] != key:
            parent[key] = parent[parent[key]]
            key = parent[key]
        return key

    neighbours = defaultdict(set)
    for src, dst in conn.execute(
        "SELECT src_key,dst_key FROM kb_edge WHERE rel=ANY(%s) AND repo=ANY(%s)",
        (list(GROUPING), scope["repos"]),
    ):
        neighbours[src].add(dst)
        neighbours[dst].add(src)
    # Entries sharing a neighbour (a table, topic or callee) or linked directly join a group.
    for key in entries:
        for other in neighbours[key] | {n2 for n in neighbours[key] for n2 in neighbours[n]}:
            if other in parent and other != key:
                parent[root(other)] = root(key)
    groups = defaultdict(list)
    for key in entries:
        groups[root(key)].append(key)

    def anchor(key):
        # Keep an operation next to the controller class that exposes it when splitting.
        if key.startswith("api:"):
            owners = sorted(n.split("#")[0] for n in neighbours[key] if n.startswith("java:"))
            return (owners[0] if owners else key, key)
        return (key.split("#")[0], key)

    chunks = []
    for members in sorted(groups.values(), key=lambda m: m[0]):
        ordered = sorted(members, key=anchor)
        chunks += [ordered[i : i + max_size] for i in range(0, len(ordered), max_size)]
    return chunks


def evidence(conn, keys, domain, *, budget=6000):
    """Layer 1 code for the group and its direct links, plus reviewed layer 4 items."""
    linked = set(keys)
    for src, dst in conn.execute(
        "SELECT src_key,dst_key FROM kb_edge WHERE rel=ANY(%s) AND (src_key=ANY(%s) "
        "OR dst_key=ANY(%s))",
        (list(GROUPING), list(keys), list(keys)),
    ):
        linked |= {src, dst}
    rows = conn.execute(
        "SELECT nkey,repo,commit_sha,path,min(start_line),max(end_line),"
        "string_agg(content, E'\\n' ORDER BY part) FROM kb_chunk "
        "WHERE is_current AND layer=1 AND nkey=ANY(%s) GROUP BY nkey,repo,commit_sha,path "
        "ORDER BY nkey",
        (sorted(linked),),
    ).fetchall()
    rows += conn.execute(
        "SELECT nkey,repo,commit_sha,path,start_line,end_line,content FROM kb_chunk "
        "WHERE is_current AND layer=4 AND domain=%s AND coalesce(status,'verified')='verified' "
        "ORDER BY nkey",
        (domain,),
    ).fetchall()
    units, used = [], 0
    ordered = sorted(rows, key=lambda row: (row[0] not in keys, row[0]))  # Entry points first.
    for key, repo, commit, path, start, end, content in ordered:
        text = f"Key: {key}\nCitation: {repo}@{commit}:{path}#L{start}-L{end}\n{content}\n"
        cost = token_count(text)
        if used + cost > budget:
            continue
        units.append((key, commit, text))
        used += cost
    return units


def self_check(draft, current_keys):
    """Keep a rule only if every cite resolves to a current key the readers can see."""
    kept, questions = [], list(draft.open_questions)
    for rule in draft.rules:
        cites = [cite.strip() for cite in rule.cites]
        if all(cite in current_keys for cite in cites):
            kept.append(rule.model_copy(update={"cites": cites}))
        else:
            questions.append(f"{rule.statement} (unresolved citations: {', '.join(cites)})")
    return kept, questions


def _slug(text):
    words = re.findall(r"[a-z0-9]+", text.lower())[:6]
    return "-".join(words) or "rule"


def _clean(text):
    """Single-paragraph text without control characters or front matter delimiters."""
    text = " ".join("".join(c if c.isprintable() else " " for c in text).split())
    return text.replace("---", "-")


def _item(identifier, domain, capability, rule, commits, model):
    meta = {
        "id": identifier,
        "type": "business_rule",
        "domain": domain,
        "capability": _clean(capability),
        "status": "draft",
        "confidence": rule.confidence,
        "cites": [
            f"{cite}@{commits[cite][:12]}" if commits.get(cite) else cite for cite in rule.cites
        ],
        "generator_model": model,
        "prompt_version": PROMPT_VERSION,
    }
    body = [_clean(rule.statement), ""]
    if rule.conditions:
        body += ["Conditions:", *[f"- {_clean(c)}" for c in rule.conditions], ""]
    if rule.outcome:
        body += [f"Outcome: {_clean(rule.outcome)}", ""]
    if rule.exceptions:
        body += ["Exceptions:", *[f"- {_clean(e)}" for e in rule.exceptions], ""]
    header = yaml.safe_dump(meta, sort_keys=False, allow_unicode=True)
    return f"---\n{header}---\n" + "\n".join(body).rstrip() + "\n"


def _glossary(conn, keys):
    terms = {}
    for key in sorted(keys):
        if key.startswith("table:") or (key.startswith("java:") and "#" not in key):
            name = key.split(":", 1)[1].rsplit(".", 1)[-1]
            words = re.sub(r"([a-z0-9])([A-Z])", r"\1 \2", name).replace("_", " ").lower()
            terms.setdefault(words, key)
    lines = ["# Glossary", "", "Generated from table and entity names; edit before merging.", ""]
    return "\n".join(lines + [f"- **{t}**: `{k}`" for t, k in sorted(terms.items())]) + "\n"


def context_pack(config, domain, *, generator=None, context_repo="kb-context", today=None):
    if not DOMAIN.fullmatch(domain):
        raise ValueError("A domain is lowercase letters, digits, dashes or underscores")
    path, branch, groups = _context_repo(config, context_repo)
    if _git(path, "status", "--porcelain").strip():
        raise ValueError("The context repo has uncommitted changes; commit or stash them first")
    scope = _scope(path, branch, domain)
    owned = generator is None
    if owned:
        from kb.generate.ollama import OllamaGenerator

        generator = OllamaGenerator(config)
    rules, questions, cited_keys, all_evidence = [], [], {}, set()
    try:
        with _reader(config, groups) as conn:
            entries = inventory(conn, scope)
            current = {
                row[0]
                for row in conn.execute(
                    "SELECT DISTINCT nkey FROM kb_chunk WHERE is_current AND layer=1"
                )
            }
            commits_now = dict(
                conn.execute(
                    "SELECT DISTINCT ON (nkey) nkey,commit_sha FROM kb_chunk "
                    "WHERE is_current AND layer=1 ORDER BY nkey,part"
                ).fetchall()
            )
            for members in group(conn, entries, scope):
                units = evidence(conn, members, domain)
                if not units:
                    continue
                keys = {key for key, _, _ in units}
                all_evidence |= keys
                prompt = (
                    RULES_PROMPT.format(domain=domain)
                    + "\n"
                    + CAPABILITY
                    + "\n\nEntry points: "
                    + ", ".join(members)
                    + "\n\n"
                    + "\n".join(text for _, _, text in units)
                )
                draft = generator.generate(prompt, CapabilityDraft)
                kept, open_items = self_check(draft, current)
                commits = {key: commits_now.get(key) for rule in kept for key in rule.cites}
                rules += [(draft.capability, rule, commits) for rule in kept]
                questions += [f"{draft.capability}: {_clean(q)}" for q in open_items]
                cited_keys.update(commits)
            glossary = _glossary(conn, all_evidence)
    finally:
        if owned:
            generator.close()
    return _write(path, branch, domain, rules, questions, glossary, config, today or date.today())


def _write(path, base, domain, rules, questions, glossary, config, day):
    prefix = f"BR-{domain.upper()}-"
    existing = _git(path, "ls-tree", "-r", "--name-only", base, f"domains/{domain}/business-rules/")
    numbers = [int(m[1]) for m in re.finditer(re.escape(prefix) + r"(\d{3,})", existing)]
    start = max(numbers, default=0) + 1
    branch = f"pack/{domain}/{day.isoformat()}"
    suffix = 1
    while _git(path, "branch", "--list", branch).strip():
        suffix += 1
        branch = f"pack/{domain}/{day.isoformat()}-{suffix}"
    original = _git(path, "rev-parse", "--abbrev-ref", "HEAD").strip()
    _git(path, "checkout", "-q", "-b", branch, base)
    try:
        folder = path / "domains" / domain
        (folder / "business-rules").mkdir(parents=True, exist_ok=True)
        model = config.generate.model
        for offset, (capability, rule, commits) in enumerate(rules):
            identifier = f"{prefix}{start + offset:03d}"
            name = f"{identifier}-{_slug(rule.statement)}.md"
            (folder / "business-rules" / name).write_text(
                _item(identifier, domain, capability, rule, commits, model), encoding="utf-8"
            )
        (folder / "glossary.md").write_text(glossary, encoding="utf-8")
        listed = [f"- {_clean(q)}" for q in questions] or ["- None."]
        (folder / "open-questions.md").write_text(
            "# Open questions\n\nStatements without resolvable citations.\n\n"
            + "\n".join(listed)
            + "\n",
            encoding="utf-8",
        )
        _git(path, "add", f"domains/{domain}")
        _git(
            path, *AUTHOR, "commit", "-q", "-m", f"Draft {domain} context pack ({len(rules)} rules)"
        )
    finally:
        _git(path, "checkout", "-q", original)
    return PackResult(
        branch=branch,
        rules=len(rules),
        open_questions=len(questions),
        diff_command=f"git -C '{path}' diff {base}...{branch}",
    )


def restale(config, domain, *, context_repo="kb-context", clones=None):
    """Stale layer 4 items for a domain, with the cited code's change since it was cited."""
    if not DOMAIN.fullmatch(domain):
        raise ValueError("A domain is lowercase letters, digits, dashes or underscores")
    _, _, groups = _context_repo(config, context_repo)
    with _reader(config, groups) as conn:
        rows = conn.execute(
            "SELECT item.nkey,item.path,cite.nkey,cite.cited_commit,cite.cited_hash,code.repo,"
            "code.commit_sha,code.path FROM kb_chunk item "
            "JOIN kb_citation cite ON cite.item_id=item.chunk_id "
            "LEFT JOIN LATERAL (SELECT repo,commit_sha,path FROM kb_chunk c WHERE c.nkey=cite.nkey "
            "AND c.is_current AND c.layer=1 ORDER BY part LIMIT 1) code ON true "
            "WHERE item.is_current AND item.layer=4 AND item.domain=%s AND item.status='stale' "
            "ORDER BY item.nkey,cite.nkey",
            (domain,),
        ).fetchall()
        # Staleness is about content, not commits: unchanged cited code is not reported.
        hashes = {row[2]: nkey_hash(conn, None, row[2])[0] for row in rows}
    store = Path(config.store.root)
    report = []
    for item, item_path, key, cited, cited_hash, repo, current, code_path in rows:
        if hashes[key] is not None and bytes(cited_hash) == hashes[key]:
            continue
        diff = ""
        clone = Path((clones or {}).get(repo) or store / "repos" / (repo or ""))
        if repo and cited and code_path and clone.is_dir():
            diff = _git(clone, "diff", f"{cited}..{current}", "--", code_path, check=False)
        report.append(
            {
                "item": item,
                "path": item_path,
                "cited": key,
                "cited_commit": cited,
                "current_commit": current,
                "diff": diff,
            }
        )
    return report
