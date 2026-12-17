# Public codebase pipeline demonstration

Measured November 13, 2026 using the running Docker application and local Ollama models.

## Input and scope

Repository: [spring-projects/spring-petclinic](https://github.com/spring-projects/spring-petclinic), registered as `spring-petclinic-demo`, branch `main`. The measured commit is [`500158f732419217507c7656904b8e6aa1bcc0d6`](https://github.com/spring-projects/spring-petclinic/tree/500158f732419217507c7656904b8e6aa1bcc0d6). `LICENSE.txt` at that commit was inspected and identifies Apache-2.0.

This is a newly registered public Spring MVC application, separate from the older `petclinic-rest` and `petclinic-angular` corpora. The pipeline cloned, scanned, parsed, embedded, loaded and queried the public source. It did not compile the application or execute any of its Java, SQL, Kubernetes, or build scripts. No employer source was used.

An initial clone attempt was interrupted by a Docker engine/app restart. Registration succeeded on retry after the services were healthy. The ingestion times below exclude clone time and queue waiting.

## Where the running components are

| Component | Actual location |
| --- | --- |
| Pipeline app and watcher | Docker container `kb-local-kb-watch-1`, image `kb-local-app:0.1.0` |
| Executed Python package | `/opt/venv/lib/python3.12/site-packages/kb/` inside that container |
| Runtime configuration | `/app/config/kb.yaml` inside the app container |
| Source project on Windows | `E:\Code Parser-RAG Pipeline`; also mounted read-only at `/sources/kb-local` |
| Clones, scanned snapshots, vector cache and staged chunks | `/data`, persisted in Docker volume `kb-local_kb-data` |
| PostgreSQL | Docker container `kb-local-postgres-1`, PostgreSQL 17.10 |
| pgvector | PostgreSQL extension `vector`, version 0.8.2, in the application database `kb_app` |
| Search vectors | `kb_app.public.kb_embedding.embedding`, `halfvec(1024)` |
| Vector index | Model-specific cosine HNSW index, `m=16`, `ef_construction=64`, for `qwen3-embedding:0.6b` |
| Persistent database files | Volume `kb-local_kb-postgres`, mounted at `/var/lib/postgresql/data` |
| Database connectivity | App connects to `postgres:5432` inside Compose; Windows binds `127.0.0.1:5432` |
| Embedding model | Windows Ollama, reached by the app at `host.docker.internal:11434` |

The source bind mount does not hot-reload the installed Python package. Rebuild the image after implementation changes. The optional WSL execution path has a separate `kb` database in the same Postgres container; this demonstration used Docker and `kb_app` throughout, with no WSL network bridge in its timing.

## Ingestion and integrity metrics

| Metric | Observed result |
| --- | ---: |
| Tracked source files | 132 |
| Supported files dispatched to a parser | 94 |
| Files producing one or more chunks | 84 |
| Parser exceptions | 0 |
| Matched files emitting no chunks | 10 |
| Secret findings, redactions and dropped files | 0 each |
| Published chunks | 831 |
| Distinct natural keys across source paths | 358 |
| Current embeddings | 831 |
| Embedding dimensions | 1,024 |
| Missing current embeddings | 0 |
| Embedding content-hash mismatches | 0 |
| Original-source citation ranges checked | 831 |
| Invalid citation ranges | 0 |
| Estimated embedding-text tokens per chunk | min 42; median 55; p95 252; max 904 |
| Hard maximum token budget | 1,500 |
| Stored vector-value bytes | 1,705,212, about 1.63 MiB; excludes indexes and other table data |

All 831 items are extracted layer 1 chunks. Summaries and reranking remain disabled. Token counts are `cl100k_base` estimates, not the embedding model's exact tokenizer counts.

The 10 matched files with no chunks are five Java `package-info.java` files, four SQL data/user scripts outside the DDL unit scope, and an empty English messages file. The snapshot loader decoded 96 candidate documents, including its generated `scan.json`; the generated manifest and an arbitrary devcontainer JSON file were unmatched. Zero parser exceptions do not establish complete semantic coverage of every tracked file or construct.

| Chunk kind | Count |
| --- | ---: |
| Configuration key prefixes | 536 |
| Java methods | 195 |
| Java class outlines | 50 |
| SQL tables | 21 |
| Markdown sections | 17 |
| HTML templates | 12 |

Configuration chunks include multilingual translation resources. Source-type counts are code 257, config 536, database 21 and documentation 17. HTML templates are included in the code source type. The 21 table chunks span multiple database dialect source files, so they do not mean 21 distinct logical tables.

## Real execution and reuse

The watcher claimed the initial job before the interactive CLI could claim it. The CLI returned queued job 44; its 1.129-second submission time is not an ingestion duration. Actual worker timestamps and result records show:

| Run | Job | Elapsed | Files parsed | New embeddings | Reused embeddings |
| --- | ---: | ---: | ---: | ---: | ---: |
| Initial full publication through watcher sync | 43 | 34.761 s | 94 | 831 | 0 |
| Full ingestion again | 44 | 3.303 s | 94 | 0 | 831 |
| Unchanged incremental sync | 45 | 1.499 s | 0 | 0 | 831 |

The first two durations are database-recorded worker execution times. The final duration is end-to-end wall time for `docker exec ... kb sync`, including CLI startup and Git fetch. Each job succeeded on its first attempt. A separate read-only parser audit took 0.4355 seconds; it is not an isolated stage timer from the original ingestion and excludes scanning, inference and publication.

## Extracted dependency map

The new repository contributed **612 edges** over **268 endpoint keys**. Of those endpoint keys, 251 have indexed source chunks in this repository. The remaining 17 are API route references inferred from controller mappings; this application has no corresponding indexed OpenAPI operation documents. Endpoint resolvability is not a measurement of link precision.

| Relationship | Edges |
| --- | ---: |
| uses_type | 228 |
| contains | 195 |
| calls | 148 |
| exposes | 17 |
| references | 10 |
| implements | 8 |
| reads | 6 |

The following is a subset of the actual stored links, with class names shortened for display. These are static source relationships, not a runtime request trace.

```mermaid
flowchart LR
    OC[OwnerController] -->|uses_type| OR[OwnerRepository]
    OC -->|contains| PAGE[addPaginationModel]
    PAGE -->|uses_type| OWNER[Owner]
    OWNER -->|reads| OWNERS[(PUBLIC.OWNERS)]
    PC[PetController] -->|contains| FIND[findPet]
    FIND -->|uses_type| PET[Pet]
    PET -->|reads| PETS[(PUBLIC.PETS)]
    VC[VetController] -->|contains| VPAGE[addPaginationModel]
    VPAGE -->|uses_type| VET[Vet]
    VET -->|reads| VETS[(PUBLIC.VETS)]
```

The production impact retriever, starting at `java:org.springframework.samples.petclinic.owner.OwnerRepository`, returned **61 cited artifacts at up to four hops in 21.64 ms**. All 61 belong to this new repository. They include `OwnerController`, `PetController`, constructors, form-handling methods and tests that depend on the repository. The result stayed below its 500-result bound.

## Retriever behavior and measured smoke results

The retriever is implemented and running. Vector search embeds the question with local Qwen and searches current authorized vectors in Postgres. Keyword search uses full-text terms, identifier splitting, exact symbols and approximate symbols. Hybrid combines candidates through RRF; the current setting activates lexical fusion only when an exact visible symbol is found. Reader-role row security applies to every mode. Every hit carries a pinned commit and original source location.

The existing Python and MCP search APIs accept `source_types=["code"]`. This filter was used explicitly for three of the variants below; the pipeline defaults were not changed. The CLI search currently exposes mode, repository, result count and groups, but no source-type flag.

Five questions were authored from the inspected source: pet validation, owner-prefix pagination, veterinarian page size, visit-description constraints and an exact owner-repository symbol. Each search requested five results after warming the model. These are a small functional demonstration, not a held-out quality benchmark or statistical latency study.

| Mode | Relevant target in top 5 | MRR at 5 | Median query time | Maximum query time |
| --- | ---: | ---: | ---: | ---: |
| Vector across all source types | 4/5 | 0.5667 | 36.70 ms | 114.62 ms |
| Vector with code filter | 5/5 | 0.7500 | 33.99 ms | 34.95 ms |
| Symbol-gated hybrid with code filter | 5/5 | 0.7500 | 42.81 ms | 71.33 ms |
| Keyword with code filter | 3/5 | 0.4400 | 17.28 ms | 22.51 ms |

The visit-description question requires the class outline containing `@NotBlank` and `@Size(max=255)`. Getters, setters and tests do not receive credit for that annotation question. Independent review found an initially too-broad class-prefix matcher; scoring was corrected against the saved ranked hits without rerunning or selecting new searches. The unfiltered vector list misses this exact class target; code-filtered vector and hybrid return it at rank 4. The existing 30-question M2 gate remains a separate failing comparison, unchanged by this demonstration.

For the pet-validation question, unfiltered vector search places two translation resources before the method. With the code filter, the target is first: [PetValidator.validate at lines 38 through 59](https://github.com/spring-projects/spring-petclinic/blob/500158f732419217507c7656904b8e6aa1bcc0d6/src/main/java/org/springframework/samples/petclinic/owner/PetValidator.java#L38-L59). Owner-prefix lookup finds [OwnerRepository.findByLastNameStartingWith](https://github.com/spring-projects/spring-petclinic/blob/500158f732419217507c7656904b8e6aa1bcc0d6/src/main/java/org/springframework/samples/petclinic/owner/OwnerRepository.java#L45) first. Repository-scoped searches using the unrelated group `no-access-demo` returned **zero hits in vector, hybrid and keyword modes**.

## Reproduce with the running containers

Run these in PowerShell from the project directory. The demo repository is already registered; adding it again with the same settings is idempotent. The branch may advance after this recorded run, so compare the returned commit to the recorded SHA before comparing exact counts.

```powershell
docker compose ps
docker exec kb-local-kb-watch-1 kb repo add https://github.com/spring-projects/spring-petclinic.git --name spring-petclinic-demo --branch main --groups public
docker exec kb-local-kb-watch-1 kb ingest --repo spring-petclinic-demo --json
docker exec kb-local-kb-watch-1 kb sync --repo spring-petclinic-demo --json
docker exec kb-local-kb-watch-1 kb search "Where are pet names limited to 30 characters and birth dates required?" --repo spring-petclinic-demo --mode vector --k 5 --json
docker exec kb-local-kb-watch-1 kb search "OwnerRepository.findById" --repo spring-petclinic-demo --mode hybrid --k 5 --json
docker exec kb-local-kb-watch-1 kb impact "java:org.springframework.samples.petclinic.owner.OwnerRepository" --hops 4 --json
docker exec kb-local-postgres-1 psql -U kb -d kb_app -c "SELECT extname,extversion FROM pg_extension WHERE extname IN ('vector','pg_trgm');"
```

Commands can return queued work when the watcher owns the repository. Check the corresponding `kb_job` status and worker result rather than treating submission as completed ingestion.

Generated measurements are retained under ignored `.build/validation/public-demo-metrics.json`, `public-demo-ingest.json` and `public-demo-sync.json`. The read-only measurement helper is `.build/public-demo-metrics.py`; it calls the installed `kb` package and discards source bodies from its output. No pipeline behavior or frozen evaluation labels changed. This report is the durable record; clones, source snapshots and benchmark outputs remain ignored.
