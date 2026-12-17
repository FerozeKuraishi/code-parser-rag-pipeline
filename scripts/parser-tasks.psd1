@{
    'graph-tests' = @{
        Output = 'tests/integration/test_graph_refresh.py'
        Inputs = @()
        Prompt = @'
Complete this short integration test module. Return all code including these imports:
import psycopg
import pytest
from test_ingestion import CountingEmbedder, pipeline  # noqa: F401
from kb.ingest import ingest_repo
from kb.sync import sync_repo
pytestmark = pytest.mark.integration

def edges(cfg):
    with psycopg.connect(cfg.db_url) as conn:
        return set(conn.execute(
            "SELECT path,src_key,rel,dst_key FROM kb_edge WHERE repo='fixture'"
        ).fetchall())

@pytest.mark.parametrize("adding", [True, False])
def test_target_change(pipeline, adding):  # noqa: F811
    cfg, source, git, repo = pipeline
    cfg.generate.summaries_enabled = False
    args = dict(source=source, embedder=CountingEmbedder())
    target = repo / "B.java"
    body = "package demo; class B { void save() {} }"
    (repo / "Caller.java").write_text("package demo; class Caller { B b; void run() { b.save(); } }")
    (repo / "guide.md").write_text("# Guide\njava:demo.B#save()\n")

Finish this function in order. No other fixtures, mock data or files.
1. If not adding, write body to target before the initial commit.
2. git("add", ".") then git("commit", "-m", "initial"). Call ingest_repo(cfg, "fixture", **args).
3. Write target if adding else unlink it. Repeat both git calls with message "change".
4. sync_repo(cfg, "fixture", **args). Save incremental = edges(cfg).
5. Call sync_repo again. Assert its result.files and result.embedded are both zero.
6. Call ingest_repo(cfg, "fixture", **args) again to rebuild. Assert incremental == edges(cfg).
7. End the test with these exact lines, preserving indentation:
    expected = {
        ("Caller.java", "java:demo.Caller#run()", "calls", "java:demo.B#save()"),
        ("guide.md", "doc:fixture:guide.md#Guide", "mentions", "java:demo.B#save()"),
    }
    if adding:
        assert expected <= incremental
    else:
        assert expected.isdisjoint(incremental)
'@
    }
    'graph-owners' = @{
        Output = 'src/kb/parse/graph_refresh.py'
        Inputs = @('src/kb/models.py', 'src/kb/parse/doc_mentions.py')
        Prompt = @'
Write one pure helper extra_graph_paths(repo, documents, before, after, changed) -> set[str].
documents is the scanned {path: text} snapshot. before and after are lists of Chunk for one repo.
changed is a set of Git-changed and dependency-expanded paths. Return only additional unchanged
paths present in documents whose graph output can differ, without mutating inputs. No file IO.
Filter to this repo and layer 1. For ordinary Markdown source_type doc, use MentionIndex on the
symmetric difference of old and new nkey sets, checking every retained part excluding self. A key
still supplied by another chunk is still present. For unchanged .java paths skip all work unless the
set of (source_type,artifact_kind,nkey) for java: keys or config chunks changes. If it changes,
compare exact old/new (src_key,rel,dst_key) sets from kb.parse.java_links.extract_edges(repo, path,
documents[path], chunks) -> list[Edge] using old then new layer 1 chunks, once per Java path per side.
This handles added, deleted and ambiguous overloads, including previously unresolved references.
Never return unrelated paths. Do not handle API-contract binding or change parsing here.
'@
    }
    'graph-wire' = @{
        Output = 'graph-wiring.patch'
        Inputs = @('src/kb/ingest.py')
        StartAt = 'def ingest_repo('
        Prompt = @'
Return a small unified diff proposal for src/kb/ingest.py and src/kb/parse/registry.py only.
Use a local import from kb.parse.graph_refresh of extra_graph_paths(repo, documents, before, after,
changed) -> set[str]. This pure helper selects unchanged Markdown and Java owners needing graph
refresh. Call after the parse loop using existing and chunks as before and after, only for stage all
with a nonempty changed set. Pass parsed_paths union extra to graph(), and changed union extra to
publish(changed_paths=...), preserving None for full replacement and deleted paths for cleanup.
publish replaces all edges owned by those paths in one transaction. Both extra file types have
graph-derived edges only. Keep the parse loop, dependency manifests for untouched files, counts,
reuse and enrich-only behavior. No changes to load.py or other files. In registry.py change the
one line GRAPH_VERSION = 3 to GRAPH_VERSION = 4 with a brief comment about graph refresh.
'@
    }
    'java-tests' = @{
        Output = 'tests/unit/test_java_nested.py'
        Inputs = @('tests/unit/test_java.py', 'tests/unit/test_java_contracts.py')
        Prompt = @'
Propose an independent pytest module. Use a deterministic pytest fixture generating Java text:
Sample.work() has one if (ready) block containing 80 separate log(i); statements each on its own
line (i = 0..79). Include UTF-8 and comments. Use target_min=20,target_max=80,hard_max=180.
Call JavaChunker.parse directly. Assert several method parts, preserved natural key, parent,
contiguous part numbers, signature per part, unique IDs, token_count(c.embed_text) <= 180 using
kb.tokens.token_count, and that each statement occurs once in order with the correct inclusive
source line in that part. Check a blank line above the class shifts citations but preserves hashes
and IDs. One nested indivisible giant literal still raises OversizeUnitError. No production code.
'@
    }
    'java-spans' = @{
        Output = 'src/kb/parse/java_spans.py'
        Inputs = @('src/kb/parse/structural.py', 'src/kb/parse/structural_pack.py')
        Prompt = @'
Write split_body(block, data: bytes, fits, merge_fits) -> list[tuple[int, int]] for a tree-sitter
Java method body node. Return absolute, ordered, contiguous, nonempty source byte ranges covering
the interior of the braces exactly once. fits and merge_fits take bytes and already count repeated
signature and context. Adapt SyntaxSpan and partition_syntax. Split only between statements in a
block. For oversized if/else and loop statements with braced bodies, descend to nested statements
and retain every surrounding control header, brace and comment once, attaching gaps to adjacent
statements. Keep expressions, strings, comments and unsupported constructs indivisible. Never
recursively split arbitrary token children. Bound nesting. Preserve the existing OversizeUnitError
for indivisible overflow. No code execution or logging. The caller imports this helper lazily to
avoid the structural.py -> java.py import cycle.
'@
    }
    'java-wire' = @{
        Output = 'java-wiring.patch'
        Inputs = @('src/kb/parse/java.py')
        Prompt = @'
Write a minimal unified diff proposal for src/kb/parse/java.py only. Leave current output intact
for all already-supported methods. If partition() cannot fit a method body child, fall back to
a lazy import of kb.parse.java_spans.split_body(block, data, fits, merge_fits) returning absolute
contiguous byte ranges for the body interior excluding its outer braces. Callbacks take bytes and
must count the complete header, prefix, decoded payload and suffix at hard_max and target_max.
Use the existing emit() with the original key, parent, deterministic part numbers and 1-based
inclusive lines derived from actual byte spans. Preserve payload including comments and Unicode.
Let indivisible overflow propagate. Do not change class splitting or catch unrelated failures.
Bump JavaChunker.version by one. No changes to fixtures, budgets, goldens or other files.
'@
    }
    'holdout-tests' = @{
        Output = 'tests/unit/test_holdout.py'
        Inputs = @('tests/unit/test_eval_metrics.py')
        Prompt = @'
Write pytest cases for a pure kb.evaluation.holdout.validate_split(development, heldout, lock)
function returning None or raising ValueError. Inputs are lists of dicts and a {repo: commit}
mapping. Valid rows contain nonblank strings id/type/question/repo, repo in lock, and a nonempty
list of exact nonblank string targets in expect_any. Use synthetic cases only. Check duplicates
of ID or question within and across splits after NFKC, casefold and whitespace collapse. Reject
malformed lists and rows, missing keys, blank or non-string fields, nonmatching repos, string
targets masquerading as lists and empty targets. Different questions may use the same target.
Check failure messages do not echo question text or labels. Require no database or model.
'@
    }
    'holdout-check' = @{
        Output = 'src/kb/evaluation/holdout.py'
        Inputs = @('src/kb/evaluation/metrics.py')
        Prompt = @'
Write a pure validate_split(development, heldout, lock) -> None and a small __main__ entry point
for python -m kb.evaluation.holdout from the project root. Read eval/golden.yaml, eval/heldout.yaml
and eval/corpus-lock.yaml with yaml.safe_load only in the entry point. Validate two nonempty lists
of dicts and a nonempty {repo: commit} mapping. Require nonblank strings id/type/question/repo,
repo in lock and a nonempty list of nonblank exact string keys in expect_any. Reject duplicate
IDs or question texts anywhere after NFKC, casefold and whitespace collapse. Different questions
can share a target. Use fixed ValueError messages, no source, labels, question text or parser
details. CLI prints only split counts on success, exits nonzero with sanitized error on failure.
Do not edit the evaluation runner, score results, enforce a benchmark size or access services.
'@
    }
    'fusion-tests' = @{
        Output = 'tests/integration/test_fusion_parts.py'
        Inputs = @('tests/integration/test_hybrid.py')
        Prompt = @'
Write one new pytest integration module using the search_db fixture and QueryVector imported
from test_hybrid, with pytest.mark.integration. Create two current public parts for the same
repo/path/nkey with distinct chunk IDs, part numbers, content, lines and matching embeddings.
Control the ranks: part 1 wins vector search, part 2 alone matches a distinctive lexical term.
Use source_types=['api'], keyword_gate='always', a unique plain query and k large enough for both.
Call real search_code and check each list separately, then hybrid. The combined result must have
one hit for that operation scoring 2/(cfg.search.rrf_k+1) with pytest.approx, citing the exact
part supplying the displayed content. At equal ranks choose the vector part. Confirm an unrelated
ACL group sees no hits. Do not mock SQL, use a real model or change existing tests.
'@
    }
    'fusion-sql' = @{
        Output = 'fusion.patch'
        Inputs = @('src/kb/retrieve/hybrid.py')
        Prompt = @'
Propose a minimal unified diff only for src/kb/retrieve/hybrid.py. Within each channel its
best part already wins per (repo,path,nkey). Keep those ranks, but combine v and k contributions
by that artifact tuple instead of source_id so different winning sibling parts reinforce once
per channel. Use the resolved source's tuple, including for summary matches. Select one source_id
deterministically per tuple by best individual rank, then vector on ties, then source_id. Content,
lines, commit, parent summary and chunk_id must all refer to that same winner. Preserve the
parameterized SQL, reciprocal rank formula, ACL reader, current filters, vendor pin, keyword-only
mode, symbol gate, source type filter, final limit and return column order. No ranking weights,
schema or default changes. Keep query input bound as data.
'@
    }
    'weight-tests' = @{
        Output = 'tests/integration/test_keyword_weight.py'
        Inputs = @('tests/integration/test_fusion_parts.py')
        Prompt = @'
Write one new pytest module that fails until a keyword_weight setting exists. Start exactly with:
"""Keyword channel weight in hybrid fusion (local worker, reviewed)."""

import psycopg
import pytest
import test_evaluation
import test_fusion_parts
from pydantic import ValidationError

from kb.config import Search
from kb.evaluation.run import BASE_VARIANTS, VARIANTS, run_evaluation
from kb.retrieve.hybrid import search_code

pytestmark = pytest.mark.integration

search_db = test_fusion_parts.search_db
fusion_db = test_fusion_parts.fusion_db
evaluation_fixture = test_evaluation.evaluation_fixture


def hits(cfg, mode, groups=("public",)):
    return search_code(cfg, test_fusion_parts.QUERY, mode=mode,
        embedder=test_fusion_parts.AxisVector(), k=10, source_types=["api"], groups=list(groups))


def add_keyword_only(cfg):
    with psycopg.connect(cfg.db_url) as conn:
        conn.execute(
            """INSERT INTO kb_chunk
            (chunk_id,nkey,source_type,artifact_kind,layer,repo,path,commit_sha,symbol,part,
             start_line,end_line,acl_groups,content,embed_text,lexical_text,content_hash,
             chunker_version,is_current)
            VALUES ('kw1','api:GET /keyword','api','operation',1,'fixture','kw.yaml','abc',
                    'GET /keyword',1,1,5,ARRAY['public'],%s,%s,%s,decode('0c','hex'),1,true)""",
            ("zebrafish quota zebrafish quota",) * 3,
        )

Then write these tests, each a plain def (no async), using real search_code and no mocks:
1 test_weight_scales_only_the_keyword_channel(fusion_db): set cfg.search.keyword_weight = 0.5.
  hits(cfg,"hybrid") has exactly one hit with nkey "api:GET /fusion"; its chunk_id is "fu1" and
  score == pytest.approx(1.5 / (cfg.search.rrf_k + 1)).
2 test_keyword_only_hit_is_scaled(fusion_db): call add_keyword_only, set the weight to 0.5. Take
  kw1's score from hits(cfg,"keyword") and kw1's score from hits(cfg,"hybrid"). Assert hybrid ==
  pytest.approx(0.5 * keyword) and that kw1 comes after the "api:GET /fusion" hit in hybrid order.
3 test_keyword_mode_ignores_the_weight(fusion_db): weight 0.5; hits(cfg,"keyword") chunk ids are
  ["fu2"] and its score == pytest.approx(1 / (cfg.search.rrf_k + 1)).
4 test_default_weight_keeps_equal_channels(fusion_db): Search().keyword_weight == 1.0 and the
  hybrid "api:GET /fusion" score == pytest.approx(2 / (cfg.search.rrf_k + 1)).
5 test_weighted_search_still_filters_groups(fusion_db): weight 0.5; hits(cfg,"hybrid",("nobody",))
  == [].
6 test_weight_must_be_in_range: parametrize bad in [0, -0.5, 1.5]; pytest.raises(ValidationError)
  for Search(keyword_weight=bad). Separately Search(keyword_weight=0.5).keyword_weight == 0.5.
7 test_weighted_variant_is_opt_in(evaluation_fixture): cfg, golden, _ = evaluation_fixture.
  Assert "ast-hybrid-weighted" in VARIANTS and not in BASE_VARIANTS. Run
  run_evaluation(cfg, variant="ast-hybrid-weighted", golden=golden, groups=["public"]). Read
  config from kb_eval_run (SELECT variant,config) with psycopg on cfg.db_url; assert
  config["search"]["keyword_weight"] == 0.5 and config["search"]["keyword_gate"] == "always".
  Assert cfg.search.keyword_weight == 1.0 afterwards (input not mutated).
8 test_other_variants_pin_equal_weight(evaluation_fixture): set cfg.search.keyword_weight = 0.5,
  run variant "ast-hybrid", and assert the stored config["search"]["keyword_weight"] == 1.0.
'@
    }
    'weight-sql' = @{
        Output = 'weight.patch'
        Inputs = @('src/kb/retrieve/hybrid.py')
        Prompt = @'
Propose one minimal unified diff touching only src/kb/config.py and src/kb/retrieve/hybrid.py.
config.py today contains exactly this class (Field is already imported):
class Search(SettingsModel):
    include_summaries: bool = False
    keyword_gate: Literal["always", "exact_symbol"] = "exact_symbol"
    k_vector: int = Field(default=50, gt=0)
    k_keyword: int = Field(default=50, gt=0)
    rrf_k: int = Field(default=60, gt=0)
    final_k: int = Field(default=12, gt=0)
    graph_hops: int = Field(default=2, ge=0)
Add the line keyword_weight: float = Field(default=1.0, gt=0, le=1) directly after rrf_k.
In hybrid.py, inside the fused CTE only, change sum(1.0/(%(rrf)s+r)) so rows with channel 1
(keyword) contribute %(kw)s/(%(rrf)s+r) and rows with channel 0 (vector) keep 1.0/(%(rrf)s+r).
Add "kw": config.search.keyword_weight if mode == "hybrid" else 1.0 to the parameter dict next to
"rrf". Keep the weight a bound parameter, never formatted into SQL. Change nothing else: ranks,
array_agg winner order, GROUP BY, filters, ACL reader, vendor pin, gates, limits, return columns.
'@
    }
    'weight-variant' = @{
        Output = 'variant.patch'
        Inputs = @('src/kb/evaluation/run.py')
        StartAt = '        for name in variants:'
        Prompt = @'
Propose one minimal unified diff touching only src/kb/evaluation/run.py. It now begins with:
BASE_VARIANTS = ("baseline-fixed", "ast-vector", "ast-hybrid", "ast-hybrid-symbols")
VARIANTS = BASE_VARIANTS + ("ast-hybrid-summary", "ast-hybrid-rerank")
Append "ast-hybrid-weighted" to VARIANTS only, never BASE_VARIANTS. Below VARIANTS add
# Predeclared in docs/parser-improvement-plan.md section 5; not tuned on evaluation results.
WEIGHTED_KEYWORD = 0.5
In the loop shown below, the ast-hybrid-weighted variant sets keyword_gate = "always" and
keyword_weight = WEIGHTED_KEYWORD on variant_config.search. Every other variant sets
variant_config.search.keyword_weight = 1.0. It must otherwise behave like ast-hybrid: hybrid mode,
no summaries, no reranker. Do not change metadata, scoring, locks, persistence or other variants.
'@
    }
}
