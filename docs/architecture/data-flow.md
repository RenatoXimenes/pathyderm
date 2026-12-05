# Data flow

## Ingestion

~~~mermaid
flowchart LR
    Upload["POST /documents/upload"] --> Parse[Parse and chunk]
    Parse --> Embed[Generate embeddings]
    Parse --> Extract[Extract entities and relationships when enabled]
    Embed --> DB[(PostgreSQL and pgvector)]
    Extract --> DB
~~~

The upload route creates a document record and schedules processing. Use
`GET /documents/{document_id}/status` to check the resulting state. The
[ingestion pipeline](../../src/pathyderm/ingestion/pipeline.py) manages vector
and graph updates. Fact-triple extraction is configurable per user or folder.

## Query

~~~mermaid
flowchart LR
    Chat["POST /chats/chat/{thread_uuid}"] --> Scope[Resolve scope and settings]
    Scope --> Retrieve[Retrieve and rank document evidence]
    DB[(PostgreSQL and pgvector)] --> Retrieve
    Retrieve --> Answer[Generate answer with citations]
    Answer --> Stream[Stream NDJSON]
~~~

The agent path can make several search and document tool calls before
submitting an answer. The API uses the same chat endpoint for the different
response paths. See [streaming events](streaming-events.md) for the event
contract and the [API overview](../api.md) for citation lookup routes.

## LLM audit

Calls made through the dispatcher record a role, provider and model, trace ID,
status, latency, and reported usage. Related calls can share a trace or record
a parent trace. The default audit settings record prompt hashes and metadata.
The audit UI reads the data from `/api/audit/llm-calls`.

[Audit settings](../configuration.md#audit) · [Database schema](database-schema.md)
