# Pathyderm — Architecture

## Overview

Pathyderm is a path-based GraphRAG system for explainable multi-hop retrieval. The codebase follows a **flat package layout** with explicit boundaries between concerns. There is no `core/` umbrella — every capability lives at the top level.

## Package layout

```
src/pathyderm/
├── pipelines/      # PathRAG implementation and typed pipeline registry
├── ingestion/      # Document chunking, parsing, fact-triple extraction
├── retrieval/      # Vector + graph + lexical search, rerank, fusion, scoring
├── generation/     # Answer synthesis, citation injection/validation, post-processing
├── agents/         # Iterative agent runtime (runner, dispatcher, tools, sandbox)
├── streaming/      # Streaming layer (NDJSON, SSE codecs, event bus)
├── kg/             # Knowledge graph: merger, entity resolution, storage
│   ├── postgres/   #   Production storage (PostgreSQL + pgvector)
│   └── demo/       #   Demo storage (NetworkX, JSON, NanoVectorDB)
├── llm/            # LLM dispatcher, audit, registry, pricing, providers
│   └── providers/  #   Dispatcher-pattern provider clients
├── db/             # SQLAlchemy ORM + sessions (Alembic-managed schema)
├── observability/  # Trace ID propagation (ContextVar) + OpenTelemetry
├── lib/            # Foundation: base classes, prompts, utilities, paths
├── schemas/        # Pydantic contracts crossing module boundaries
├── api/            # FastAPI routes, middleware, services
├── integrations/   # External system adapters
├── config/         # pydantic-settings configuration
├── cli/            # Typer CLI entry points
├── skills/         # Agent skills (auditoria-financeira, revisao-contratual, etc.)
└── ui/             # React frontend
```

## Architectural principles

1. **No `core/` umbrella.** Capabilities are top-level packages. `core/` was a kitchen-sink that hid coupling — now every dependency edge is explicit.
2. **One LLM dispatcher.** All new LLM calls go through `pathyderm.llm.dispatcher.dispatch()`. Direct provider functions are kept for low-level integrations but should not be added to.
3. **Schema is Alembic.** Models live in `src/pathyderm/db/models/`. Schema changes are versioned in `db/alembic/versions/`.
4. **Pydantic only for boundaries.** `schemas/` holds contracts crossing module boundaries (chunk, citation, retrieval, generation, llm). Internal types stay in their module.
5. **Knowledge graph storage is pluggable.** Production: `kg.postgres`. Development/demo: `kg.demo` (NetworkX + JSON + NanoVectorDB). Both implement the same `Base*Storage` ABCs from `lib.base`.
6. **No fallback in providers.** Provider files in `llm/` raise on failure. Fallback is a policy, not a hidden behavior — implement above the dispatcher with explicit retry logic and `parent_trace_id` chaining.
7. **Streaming is typed.** `streaming/events.py` defines pipeline events as frozen dataclasses; `streaming/codecs.py` serializes them per wire format (NDJSON for the current frontend).

## Request flow

### Ingestion

1. The [documents API](../src/pathyderm/api/features/documents/routes.py)
   accepts uploads and records their processing state.
2. [Ingestion](../src/pathyderm/ingestion/pipeline.py) chunks the parsed text
   and records source metadata. Enabled storage paths index embeddings and
   extract entities and relationships. Fact-triple extraction is opt-in.
3. [PostgreSQL storage](../src/pathyderm/kg/postgres/) stores the graph and
   vector indexes.

### Query and agent execution

1. [Chat routes](../src/pathyderm/api/features/chats/routes.py) resolve the
   thread, document scope, and query settings.
2. [Retrieval](../src/pathyderm/retrieval/context_builder.py) assembles
   candidate evidence using the sources enabled for the query.
3. [The streaming query handler](../src/pathyderm/streaming/stream.py) or
   [the agent runtime](../src/pathyderm/agents/agent_engine.py) uses that
   evidence to answer. The agent can call search and document tools before
   submitting an answer.
4. [Citation processing](../src/pathyderm/generation/citations/) associates
   evidence with source excerpts. The chat endpoint sends NDJSON to the UI.

## Data model boundaries

| Concept | Schema (Pydantic) | DB (SQLAlchemy) |
|---------|-------------------|-----------------|
| Document | `schemas.chunk.RawChunk`, `IndexedChunk` | `db.orm.Document`, `chunk_embeddings` (pgvector) |
| Citation | `schemas.citation.Citation`, `SourceSpan` | inline in chat messages |
| LLM call | `schemas.llm.LLMRequest`, `LLMResponse`, `LLMAuditEvent` | `db.models.LLMAuditEventModel` |
| Retrieval | `schemas.retrieval.RetrievalResult` | not persisted (ephemeral) |
| Answer | `schemas.generation.GeneratedAnswer` | `db.orm.Chat`, `db.orm.AgentTrace` |

## Observability

- **Trace ID** propagated via `ContextVar` (`pathyderm.observability.current_trace_id`). Every LLM call gets the trace ID and persists it in `LLMAuditEvent`. UI can group calls per request.
- **OpenTelemetry** spans for tool calls, LLM requests, and sessions (`pathyderm.observability.otel`). Activated by `PATHRAG_ENABLE_TELEMETRY=1`.
- **No prompts in audit by default** — only prompt hashes. See the [audit configuration](configuration.md#audit).

## Decisions

- The PathRAG implementation lives in `pipelines/pathrag.py`. The registry includes the legacy adapter, Naive RAG, and a smoke pipeline.
- **No `legacy/` subpackages.** Legacy code is migrated or deleted, never preserved with a label.
- **`lib/` instead of `common/` or `utils/`.** "Common" is meaningless ("common to what?"); "utils" is a magnet for kitchen-sink growth. `lib/` signals "library of typed primitives" — `base.py` for ABCs, `prompts.py` for prompt registry, `utils.py` for the truly shared helpers.

### Recorded decisions (2026 refactor)

- **Name**: the project and Python package moved from PathRAG to Pathyderm;
  PathRAG now refers only to the path-based retrieval technique.
- **Schema management**: Alembic replaced schema initialization scripts and
  scattered SQL. The initial schema is the `pathyderm_initial` revision; a
  single SQLAlchemy base and session layer serve the app and migrations.
  See [Operations](operations.md#migrations).
- **LLM dispatch and audit**: new LLM calls go through the dispatcher so
  request and response share a trace. Provider fallback is explicit at the
  caller. Audit defaults to prompt hashes and metadata, not raw prompts.
- **Package boundaries**: cross-module contracts live in `schemas/`; local
  types stay near their code. The agent runtime (`agents/`) and answer
  generation (`generation/`) are separate packages.
- **Release tooling**: CI tests Python 3.12; the React UI uses npm with the
  checked-in `package-lock.json`.

## What lives where (cheat sheet)

| Need | Look in |
|------|---------|
| Add a new LLM provider | `llm/providers/<name>_client.py` + register in `llm/registry.py` |
| Add a new retrieval source | `retrieval/<source>_search.py` + wire into `retrieval/context_builder.py` |
| Add a new agent tool | `agents/tools/<category>_tools.py` + register via `@register_tool` |
| Add a new pipeline | `pipelines/<name>.py` + register in `pipelines/registry.py` |
| Add a new SQLAlchemy table | `src/pathyderm/db/models/` and `make db-revision msg="describe the change"` |
| Add a new Pydantic contract | `schemas/<domain>.py` (only for cross-module boundaries) |
| Add a CLI command | `cli/main.py` (Typer command) |
| Add a FastAPI endpoint | `api/features/<feature>/routes.py` |
| Add an entity extractor variant | `ingestion/extraction.py` or new `ingestion/<extractor>.py` |
| Persist a knowledge-graph node | through `kg.postgres.graph.PostgresGraphStorage` (or `kg.demo.NetworkXStorage` in dev) |


## Pipeline stages

1. **Ingestion** (`ingestion/`) — documents are parsed (PDF, DOCX, HTML, ...),
   split into chunks with page and line metadata. Entity and relation extraction
   builds graph data when enabled.
2. **Knowledge graph** (`kg/`) — entities are resolved (deduplicated) and
   stored with their relationships; chunks are embedded into pgvector.
3. **Path retrieval** (`retrieval/`) — the question's entities are linked to
   graph nodes; relational paths between them are enumerated, scored, and
   pruned. Vector and lexical search can contribute candidates to the evidence set.
4. **Generation** (`generation/`) — the LLM synthesizes an answer from the
   retrieved evidence. Citations in streamed answers can link to the original
   source excerpts.

[Data flow](architecture/data-flow.md) · [Database schema](architecture/database-schema.md) · [Pipeline contracts](architecture/pipelines-layer.md) · [Streaming events](architecture/streaming-events.md) · [Operations](operations.md)
