# Pipeline contracts

The [pipeline package](../../src/pathyderm/pipelines/) defines a streaming
interface for retrieval and answer pipelines. The registry loads the legacy
adapter, Naive RAG, and a smoke pipeline at import time. The main chat route
also supports several paths outside this registry.

## Request and events

A pipeline implements `Pipeline.run(request, config, context)` and returns an
async iterator of `PipelineEvent` values.

- `PipelineRequest` carries the question, history, and request overrides.
- `PipelineConfig` carries pipeline settings.
- `PipelineContext` carries trace information, runtime resources, and an
  optional cancellation token. Check `context.cancelled()` during long steps.
- A pipeline emits `Started` first and ends with either `Final` or `Error`.
  Use the [error codes](../../src/pathyderm/pipelines/errors.py) for typed
  errors. Pass events to the codec at the transport boundary.

[Event definitions and NDJSON fields](streaming-events.md)

## Registry and chat bridge

Register an implementation with `register_pipeline(mode, instance)`. Call
`resolve_mode(request, config)` to obtain a concrete mode before calling
`get_pipeline(mode)`. A recognized mode still requires a registered
implementation.

The standard RAG response path uses the
[chat bridge](../../src/pathyderm/api/features/chats/legacy_bridge.py).
It builds the runtime resources for the legacy adapter, invokes that adapter,
and encodes typed events into the chat API's NDJSON format. It filters
`Started` and `Final`, which are internal lifecycle events for this path.

## Testing and buffered results

`collect_pipeline_result(pipeline, request, config, context)` buffers the
stream into a `PipelineResult`. Use it to assert completion, the final answer
and citations, or events such as citation validation. API handlers that
stream responses can iterate over events directly.

[Naive RAG implementation](../../src/pathyderm/pipelines/naive_rag.py) ·
[Pipeline tests](../../tests/unit/pipelines/)
