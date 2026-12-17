# Recall codebase compatibility audit

Local, read-only audits on November 13 and 14, 2026. This records metadata and aggregate measurements, not private source bodies.

The November 14 implementation resolves the missing Python, Kotlin and JavaScript dispatch and the two oversized HTML failures. The original audit below is retained as the before measurement; the extension results follow it.

## Repositories examined

| Project | Local checkout | Committed revision | Tracked files |
| --- | --- | --- | ---: |
| Recall Podcast Library | `E:\Podcasts\app` | `02cb2794bc90dc01df725a84b01d14324281ab7d` | 128 |
| Recall Pods Android | `E:\recall-mobile` | `237e881005ce11f3a71cda7ae6800047b10cae73` | 29 |

Both repositories are private and both working trees were clean before and after the audit. Recall's `AGENTS.md` and constitution require local AI processing and prohibit unrequested changes to its source, podcast data and services. This audit used local Git snapshots, the existing secret scanner, the installed parser registry, and Python's standard-library AST parser. It did not execute or import Recall implementation modules, query its podcast database, call a remote AI service with source, create a new service, or change either checkout.

Temporary source snapshots were scanned locally and removed when the audit finished. No embeddings were generated and neither repository was registered in the shared public code index. Both scans reported zero findings, redactions and dropped files.

## Main Recall server inventory

The committed server project has 42 Python files: **20 production modules and 22 test files**. A separate local AST inventory, independent of the pipeline's chunker registry, successfully parsed all 42.

| AST metadata | Production | Tests | Total |
| --- | ---: | ---: | ---: |
| Python files | 20 | 22 | 42 |
| Function and method definitions | 171 | 244 | 415 |
| Class definitions | 5 | 11 | 16 |

The inventory also found 12 route decorators, 38 imports between production root modules, and 16 CREATE TABLE occurrences in string literals across source and tests. These occurrences are not a count of unique database tables. Python emitted invalid-escape syntax warnings for existing literals, but no AST parse failed. No Recall code was changed to suppress those warnings.

Other committed file types include 28 YAML files, 17 Markdown files, 14 JSON files, nine HTML templates, four JavaScript files and one CSS file. The app's documented architecture uses ingestion, transcription, summarization, library and curation contexts. Its own podcast/transcript index uses SQLite, FTS5 and sqlite-vec, separate from this project's Postgres code index.

The following edges were confirmed from locally parsed import statements. They show module dependencies, not runtime execution order or a complete call graph.

```mermaid
flowchart LR
    WEB[web_app.py] --> CUR[curation.py]
    WEB --> SEARCH[search.py]
    WEB --> RESCAN[rescan.py]
    CUR --> DB[db.py]
    CUR --> LOCAL[local_ollama.py]
    RESCAN --> INGEST[ingest.py]
    RESCAN --> TRANSCRIBE[transcribe.py]
    RESCAN --> EMBED[embed.py]
```

## Baseline pipeline coverage on November 13

At the November 13 baseline the registry did not support `.py`, `.kt`, `.kts` or `.js`. Having a tree-sitter grammar installed does not establish that a language chunker, stable keys, citations, hashing and links have been implemented.

A subsequent probe of the running Docker image successfully loaded its existing Python, Kotlin and JavaScript grammars and parsed one small synthetic example in each without errors. No grammar download was needed. The precise missing components are pipeline registration and chunk/metadata/link adapters, rather than absent underlying grammars. This probe is not proof that all Recall syntax or Gradle DSL constructs are supported.

| Measurement | Recall server | Recall Android |
| --- | ---: | ---: |
| Decoded candidate documents in supported formats | 68 | 3 |
| Parser attempts | 54 | 3 |
| Files successfully emitting chunks | 52 | 3 |
| Files failing the parser budget | 2 | 0 |
| Unmatched candidate documents | 14 | 0 |
| Candidate chunks from successful files | 211 | 17 |
| Python implementation files chunked | 0 of 42 | Not applicable |
| Kotlin source files chunked | Not applicable | 0 of 18 |

The server's 211 candidate chunks consist of **128 Markdown sections, 76 configuration units and seven HTML templates**. Two other HTML templates raise `OversizeUnitError`. The existing pipeline's full ingestion would fail rather than publish those as an apparently complete generation. The audit deliberately continues after each file error to count coverage; it is not a successful full ingestion or a published index.

The Android checkout contains **18 Kotlin source files and three Gradle Kotlin scripts**. Its 17 candidate chunks are five Markdown sections and 12 properties configuration units. None comes from the Kotlin implementation. There was no Kotlin AST or link extraction in this audit, so no Kotlin function count or architecture-completeness claim is made.

## Original recommendation

The audit recommended a Python chunker first, with authored fixtures and observed failing tests before implementation. It required stable keys for modules, classes, functions and methods; original-source citations; deterministic, literal-sensitive hashing; explicit token bounds and structural splitting; and provable import/call links. Recall's schemas embedded in Python strings needed their own explicit treatment rather than assuming that the SQL file chunker sees them.

The two oversized HTML templates also require a structural splitting decision and regression fixtures. Kotlin/Gradle support is a separate later milestone. Until these are implemented and independently validated, reporting Recall as a fully parsed, searchable codebase would conceal the primary coverage gap.

Any future private-source benchmark must retain local inference and private access boundaries. This audit does not authorize publishing Recall source, podcast data, transcripts or implementation excerpts into this repository or changing Recall's own SQLite storage architecture.

## Baseline evidence

Ignored local report: `.build/validation/recall-compatibility.json`. The audit helper is `.build/recall-compatibility-audit.py`; it calls the pipeline components from WSL and prints only aggregate counts and selected module import metadata. Temporary private snapshots are not retained. No pipeline parser, corpus manifest, evaluation labels, runtime databases or source repositories changed during that initial audit.

## Implemented extension results on November 14

The shared recursive AST split/merge engine is now registered through Python, Kotlin and JavaScript adapters. HTML uses structural splitting with clean JavaScript/CSS injections for oversized embedded blocks. Static supported SQLite table strings in Python receive database declaration chunks and Python source citations. No dependencies or grammars were added to the lockfile.

| Measurement | Recall server | Recall Android |
| --- | ---: | ---: |
| Files emitting candidate chunks | 100 | 24 |
| Parser exceptions | 0 | 0 |
| Grammar recovery chunks | 0 | 0 |
| Candidate chunks | 790 | 341 |
| Code chunks | 573 | 324 |
| Embedded SQLite table chunks | 13 | 0 |
| Valid original citation ranges | 790 of 790 | 341 of 341 |
| Unique chunk IDs | 790 | 341 |
| Chunks carrying the private audit group | 790 | 341 |
| Maximum embedding text tokens | 1354 | 727 |

All 42 Python files, all four JavaScript files and all nine HTML templates were covered on the server; all 18 Kotlin source files and three Gradle Kotlin scripts were covered on Android. The hard budget is 1500 tokens including context. Seven candidate SQLite literals yielded 13 table statements; two virtual-table statements and one other CREATE statement remain explicitly unsupported. Dynamic SQL and unmapped escapes are not promoted to database declarations. Declaration keys are lexical, not proof of a live runtime database.

The server has 548 static call links, 75 imports, seven local SQLite references, 13 literal method/path route links and 515 containment links. Route-link counts can exceed decorator counts because one decorator can declare multiple HTTP methods. Android has 218 containment links. Kotlin/JavaScript resolved import, call and API graphs are future work. These raw counts do not establish semantic link precision or retrieval quality.

Validation now passes **451 tests**, including 78 real-database cases. Python, Kotlin and JavaScript each have a one-method edit case that creates one new embedding. Python also proves formatting reuse, group denial, citations and atomic retention after a planted model failure. Fixture and golden checks cover structural reassembly, literals, Python indentation, JavaScript automatic semicolon insertion, generated-file exclusion, recovery and sanitized errors. See `docs/build-status.md` for the commands and `.build/validation/recall-implemented-audit.json` for ignored aggregate evidence.

This remains a local read-only compatibility audit: no private source was embedded, published or registered, neither application was imported or executed, and no Recall services or podcast databases were modified. A meaningful Recall retrieval benchmark still needs a separate authorized private index and independently labeled questions. The shared public runtime contains only its existing public repositories.
