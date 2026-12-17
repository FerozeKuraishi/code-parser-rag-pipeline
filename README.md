<p align="center">
  <img src="docs/assets/readme-hero.svg" alt="Code Parser / RAG Pipeline — Code becomes context. A local knowledge base for code-aware agents." width="100%">
</p>

<h1 align="center">Code Parser · RAG Pipeline</h1>

<p align="center">
  Turn repositories into searchable code, connected dependencies, and evidence for AI agents.<br>
  Built with <strong>Python · PostgreSQL / pgvector · Ollama · MCP</strong>.
</p>

<p align="center">
  <a href="#quick-start">Quick start</a> ·
  <a href="#how-code-becomes-context">How it works</a> ·
  <a href="docs/architecture-wiki.md">Architecture wiki</a> ·
  <a href="docs/visual-guide.md">Visual guide</a> ·
  <a href="#connect-your-agent">Connect your agent</a> ·
  <a href="#measured-results">Measured results</a> ·
  <a href="docs/usage.md">Full guide</a>
</p>

---

## Ask questions that cross the codebase

| Your question | What the knowledge base brings back |
| :--- | :--- |
| **“Where is this field validated?”** | Relevant source units with their symbols, commits, and line citations. |
| **“What breaks if this table changes?”** | Dependency paths through entities, repositories, controllers, API contracts, and Angular clients. |
| **“Which vendor API version do we use?”** | The integration registry, pinned documentation, and adapter code. |
| **“What business rules does this domain implement?”** | Reviewed context with evidence, plus clearly labeled draft and stale items. |

The index, embeddings, and context generation run locally. Use a local Ollama agent or connect an MCP client of your choice. A connected agent receives the source returned by its tool calls.

## Built around the shape of code

| 🧩 Structure | 🔗 Relationships | 📍 Evidence |
| :--- | :--- | :--- |
| Methods, class outlines, operations, tables, and resources become meaningful units. Large units split at syntax boundaries. | Typed links connect code, APIs, events, configuration, and data across repositories. | Results carry source citations and evidence labels; access groups control which chunks a caller can read. |
| **🔄 Incremental updates** | **🏠 Local services** | **🧠 Agent tools** |
| Changed chunk hashes drive re-embedding. Unchanged chunks reuse vectors; publication and the sync watermark update atomically. | Ollama handles embeddings and generation. Postgres stores chunks, vectors, and links. Bootstrap downloads are separate from runtime. | Six read-only MCP tools expose code search, symbol lookup, impact analysis, contracts, vendor integrations, and business context. |

## How code becomes context

![Indexing builds an evidence base from scanned source, structural units, context headers and local embeddings. Question-time tools retrieve authorized source with citations for an AI agent.](docs/assets/context-pipeline.svg)

A chunk carries enough identity to make sense outside its original file. The parser creates its context header deterministically. Here is an illustrative Java chunk:

![An illustrative Java chunk with an identity header, method body, and separate citation, content hash and access metadata.](docs/assets/context-anatomy.svg)

Search combines semantic similarity with identifier-aware keyword retrieval when hybrid mode is selected. Symbol and graph tools add parent outlines and related units as needed. Each source result includes a citation in the form `repo@commit:path#Lstart-Lend`.

**Business context has a review lifecycle.** `kb context-pack --domain D` groups domain entry points, supplies code and reviewed evidence to the local generator, and writes proposed rules to a Git branch. Citation checks flag unresolved references; a person reviews the rule itself. Merged items are ingested as reviewed context, and changes to cited code can mark them stale.

| Layer | Meaning | How to use it |
| :--- | :--- | :--- |
| **1 · Extracted** | Parsed source and artifacts | Direct implementation evidence |
| **2 · Inferred** | Model-generated summaries | Retrieval aid; disabled by default |
| **3 · Draft** | Proposed business rules | Awaiting human review |
| **4 · Reviewed** | Context ingested after merge | Reviewed guidance, with citation-based staleness tracking |

**Follow the flow:** [question → evidence → answer](docs/visual-guide.md#3-retrieve-evidence-for-a-question) · [cross-language dependencies](docs/visual-guide.md#4-follow-dependencies-across-languages) · [draft → review → stale](docs/visual-guide.md#5-turn-evidence-into-reviewed-business-context) · [incremental sync](docs/visual-guide.md#6-update-only-what-changed)

## What it understands

| Area | Supported artifacts |
| :--- | :--- |
| **Application code** | Java / Spring Boot; Python (with conservative lexical links); Kotlin & Gradle Kotlin; TypeScript / Angular; JavaScript; large HTML templates |
| **Contracts and events** | OpenAPI operations; Avro and JSON Schema; topic mappings |
| **Data and infrastructure** | SQL DDL (PostgreSQL & Oracle); static Python SQLite `CREATE TABLE`; PL/SQL; Terraform; YAML and properties |
| **Documentation and context** | Markdown; vendor OpenAPI, Markdown and PDF tables; integration registries; reviewed business rules |

Parsers use conservative static analysis. Dynamic expressions and unresolved dependencies can leave gaps. See the [original design](spec/Local%20build%20spec%20code%20knowledge%20base%20for%20AI-DLC.md), [implementation record](docs/build-status.md), and [operational details](docs/usage.md).

## Quick start

The Docker Desktop route runs Python and Postgres in containers and uses Ollama on the host. Start with **Git, Docker Desktop, and Ollama installed and running**. The reference workstation has 32 GB RAM and a 16 GB GPU; the 14B generator is the largest model below.

**1. Clone and prepare the models** — these are bootstrap downloads.

```shell
git clone https://github.com/FerozeKuraishi/code-parser-rag-pipeline.git
cd code-parser-rag-pipeline
ollama pull qwen3-embedding:0.6b
ollama pull qwen2.5-coder:14b
```

**2. Start the stack and check it.**

```shell
docker compose --profile app up -d --build
docker compose --profile app run --rm kb doctor --json
```

**3. Register a public repository and index it.**

```shell
docker compose --profile app run --rm kb repo add https://github.com/spring-petclinic/spring-petclinic-rest.git --name petclinic-rest --branch master --groups public
docker compose --profile app run --rm kb ingest --repo petclinic-rest --json
```

The watcher also processes registered repositories. If ingestion reports `queued`, follow `docker compose logs -f kb-watch` until it completes.

**4. Ask a code question.**

```shell
docker compose --profile app run --rm kb search "Where is an owner telephone number validated?" --repo petclinic-rest --mode vector --k 5
```

Try `--mode hybrid` or `--mode keyword` to compare retrieval. To explore cross-language impact, add and ingest the Angular repository using the [full guide](docs/usage.md#multi-language-corpus-and-impact), then run:

```shell
docker compose --profile app run --rm kb impact "table:PUBLIC.OWNERS" --hops 6
```

See [Docker configuration](docs/usage.md#docker-desktop-deployment) for model endpoints and data volumes, or use the [WSL bootstrap](docs/usage.md#bootstrap).

## Connect your agent

`kb serve-mcp` exposes six read-only tools over stdio:

| Tool | Purpose |
| :--- | :--- |
| `search_code` | Retrieve relevant code with scores and citations |
| `get_symbol` | Read a full symbol, its parent outline, and available summary |
| `find_dependents` | Follow dependencies to understand impact |
| `get_api_contract` | Connect an operation to its controller and clients |
| `get_vendor_integration` | Read pinned vendor docs and adapter relationships |
| `get_business_context` | Retrieve reviewed context and labeled drafts or stale items |

Start the Docker stack, then use the checked-in [.mcp.json](.mcp.json) for Claude Code or [.vscode/mcp.json](.vscode/mcp.json) for VS Code. The [agent setup guide](docs/usage.md#mcp-server-for-vs-code-claude-code-and-claude-desktop) includes Claude Desktop and a fully local Ollama agent.

The server fixes caller groups through `KB_GROUPS` and queries as the database reader role. Tool arguments cannot widen a caller's access.

## Measured results

**Recorded development-set results, November 27, 2026 (runs 65–68).** Restored the frozen `petclinic-rest` corpus (`a4cb2c8`) via enforced commit pinning (`kb repo pin`). These are measurements on 30 development questions, not a live CI status or held-out benchmark. [Full evidence and run IDs →](docs/build-status.md#revision-r3-commit-pinning-retrievalgraphscan-hardening-and-cloud-ready-boundaries-november-27-2026)

| Retrieval variant | Recall@10 ↑ | MRR@10 ↑ |
| :--- | ---: | ---: |
| Fixed-character baseline | 0.9000 | 0.6212 |
| AST vector | **0.9667** | 0.8083 |
| AST unconditional hybrid | 0.9000 | 0.7108 |
| AST symbol-gated hybrid | **0.9667** | **0.8444** |

Recall@10 measures whether an expected answer appears in the first ten results. MRR@10 rewards placing the first expected answer nearer the top. Paired question-level diffs can be inspected offline with `kb eval-compare`. Full validation passed **589 tests** (506 unit, 83 real-Postgres integration).

> [!IMPORTANT]
> **The strict hybrid recall-improvement gate remains open.** CLI search defaults to vector mode. The MCP search tool uses hybrid mode with the configured keyword gate. Optional summaries and reranking remain disabled after evaluation; context-pack drafts still require human review. Evaluation also requires the indexed corpus to match its lock.

## Explore the project

| Start here | What you will find |
| :--- | :--- |
| [Architecture wiki](docs/architecture-wiki.md) | High-level system context, local vs. AWS cloud topologies, and deep-dive subsystem, schema, RRF, and state-machine diagrams |
| [Usage and operations](docs/usage.md) | Full setup, WSL networking, indexing, sync, evaluation, Docker, and agent commands |
| [Visual guide](docs/visual-guide.md) | Context anatomy, retrieval sequence, dependency paths, review lifecycle, and incremental sync |
| [Runbook](docs/runbook.md) | Resume the existing workstation setup and diagnose services |
| [Build status](docs/build-status.md) | Milestone evidence, measurements, decisions, and open acceptance work |
| [Reconstruction guide](docs/workplace-rebuild-guide.md) | Recreate the system independently in another environment |
| [Design specification](spec/Local%20build%20spec%20code%20knowledge%20base%20for%20AI-DLC.md) | Architecture, contracts, and milestone acceptance criteria |
| [Lessons learned](docs/learnings.md) | Parser, retrieval, model, and implementation findings |
| [Configuration](config/kb.yaml) | Model choices, chunk budgets, retrieval settings, sync, and access groups |

**Development:** the project uses bounded local Ollama workers for proposals, followed by orchestrator review and independent validation. See [the workflow](AGENTS.md) and [test instructions](docs/usage.md#integration-tests). Use public repositories for the local corpus; Bedrock is disabled by default.

---

<p align="center"><strong>Understand the code. Follow the connections. Keep the evidence.</strong></p>
