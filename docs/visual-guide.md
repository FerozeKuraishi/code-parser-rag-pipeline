# A visual guide to code context

[← Repository overview](../README.md) · [Architecture wiki](architecture-wiki.md) · [Usage and operations](usage.md)

The diagrams below explain the published implementation. They separate indexing, retrieval, graph relationships, and human review so each step's role is clear.

## 1. Build the evidence base

![From Git snapshot through scanning, parsing, context headers, local embeddings, and atomic publication, then retrieval of authorized evidence for an agent.](assets/context-pipeline.svg)

Parsing extracts source units and relationships without an LLM. Headers add identity to each unit. Local Ollama creates embeddings; Postgres stores the source, vectors, searchable text, and links. Optional summaries are separate inferred items and remain disabled by default.

## 2. Give each unit its context

![An illustrative Java chunk separates a deterministic identity header, method source, and commit, line, hash, and access metadata.](assets/context-anatomy.svg)

The example is illustrative, not a claim about an indexed repository. Commit IDs and line numbers stay out of the embedding header and content hash: inserting lines above an unchanged method should update its citation without requiring a new vector. Language-aware normalization preserves meaningful source changes, including string literals.

## 3. Retrieve evidence for a question

```mermaid
sequenceDiagram
    autonumber
    participant Agent as AI agent
    participant MCP as KB MCP tools
    participant Model as Local Ollama
    participant DB as PostgreSQL / pgvector
    Agent->>MCP: search_code(question)
    MCP->>Model: Embed the question
    Model-->>MCP: Query vector
    MCP->>DB: Search as reader with caller groups
    Note over MCP,DB: Vector candidates + configured keyword fusion<br/>Row-level security filters returned chunks
    DB-->>MCP: Ranked source units and provenance
    MCP-->>Agent: Source, label, score and citation
    opt Agent needs surrounding context
        Agent->>MCP: get_symbol / find_dependents / get_api_contract
        MCP->>DB: Look up authorized units or walk relationships
        DB-->>MCP: Source details or dependency citations
        MCP-->>Agent: Additional evidence
    end
    Note over Agent: Uses returned evidence to compose an answer
```

The MCP search tool uses hybrid mode with the configured keyword gate. CLI search defaults to vector mode; keyword-only CLI searches require no embedding call. Expanding symbols or following graph relationships is an explicit tool action, not an automatic part of every search.

## 4. Follow dependencies across languages

```mermaid
flowchart LR
    UI["Angular service"] -->|calls_api| Route["Client API route"]
    Route ---|route_alias| API["OpenAPI operation"]
    Ctrl["Java controller"] -->|exposes| API
    Ctrl -->|calls| Service["Java service"]
    Service -->|calls| Repo["Repository"]
    Repo -->|uses_type| Entity["Entity"]
    Entity -->|reads| Table[("Database table")]
    style UI fill:#102b35,color:#e6fffa,stroke:#2dd4bf
    style Table fill:#102b35,color:#e6fffa,stroke:#2dd4bf
```

This is a representative relationship shape, not an exhaustive call graph. Arrow labels describe stored relationships. `kb impact` follows dependent relationships from the starting artifact; those traversal directions can differ from the arrows above. It can pass through invisible graph nodes, but returns only authorized chunks. Static analysis cannot establish every dynamic call or computed URL.

## 5. Turn evidence into reviewed business context

```mermaid
flowchart TD
    Scope["Domain scope + source entry points"] --> Group["Group connected functionality"]
    Group --> Draft["Local model drafts cited rules"]
    Draft --> Check{"Citations resolve to current source?"}
    Check -->|No| Questions["Open questions"]
    Check -->|Yes| Branch["Draft files on a review branch"]
    Branch --> Human["Human review and merge to main"]
    Human --> Sync["Sync ingests reviewed context: layer 4"]
    Sync --> Change{"Cited source changes?"}
    Change -->|Yes| Stale["Mark the context item stale"]
    Stale --> Update["Reviewer updates rule and citations"]
    Update --> Human
    style Human fill:#102b35,color:#e6fffa,stroke:#2dd4bf
    style Stale fill:#fff4dc,color:#694600,stroke:#d9a441
```

Citation resolution checks whether references exist; it does not establish that a generated rule is correct. Layer 1 source and reviewed layer 4 items provide the generation evidence. Layer 2 summaries are optional retrieval aids. Layer 3 denotes unreviewed drafts; merging is the explicit review step used before layer 4 ingestion.

## 6. Update only what changed

```mermaid
flowchart LR
    Commit["New repository commit"] --> Scan["Scan the pinned snapshot"]
    Scan --> Parse["Parse changed files and affected dependencies"]
    Parse --> Hash{"Chunk hash changed?"}
    Hash -->|No| Reuse["Reuse existing vector"]
    Hash -->|Yes| Embed["Create a new vector"]
    Reuse --> Publish["Publish one database transaction"]
    Embed --> Publish
    Publish --> State["Chunks + vectors + links<br/>Citation staleness + watermark"]
    style Reuse fill:#e2f7f2,color:#102b35,stroke:#3cbfaf
    style Publish fill:#102b35,color:#e6fffa,stroke:#2dd4bf
```

Deleted chunks and their vectors retire together. If a run fails before publication, the previous database generation remains available. A retry can reuse saved model outputs. Parser or source-policy changes can require a full reparse; a reparse does not automatically require re-embedding unchanged content.

For runnable commands, use the [operations guide](usage.md). For measured behavior and remaining acceptance work, use [build status](build-status.md).
