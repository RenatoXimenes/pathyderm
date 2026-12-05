# Streaming events

The [event definitions](../../src/pathyderm/streaming/events.py) use frozen
dataclasses. A typed pipeline starts with `Started`, emits progress or
content events, and ends with either `Final` or `Error`. The chat bridge
filters internal lifecycle events when preserving the existing chat wire
format.

| Event | Fields | NDJSON type |
|---|---|---|
| `Started` | `pipeline_name`, `trace_id`, `metadata` | `v2_started` (`pipeline` on the wire) |
| `Status` | `retrieval_info` | `meta` (`data` on the wire) |
| `Thinking` | `step` | `thinking` |
| `Retrieved` | `source_items` | `context` (`data` on the wire) |
| `Evidence` | `chunks`, `rerank_method` | `v2_evidence` |
| `TokenDelta` | `content`, `reasoning` | `token` or `reasoning` |
| `ToolCallStarted` | `tool_name`, `tool_call_id`, `arguments` | `v2_tool_call_started` |
| `ToolCallFinished` | `tool_name`, `tool_call_id`, `result`, `error` | `v2_tool_call_finished` |
| `CitationValidated` | `valid_count`, `invalid_count`, `issues` | `v2_citation_validated` |
| `CitationFix` | `fixed_text`, `diff`, `metadata` | `citation_fix` |
| `Final` | `answer`, `citations`, `usage`, `metadata` | `v2_final` |
| `Error` | `message`, `code`, `metadata` | `error` (the codec also includes `content`) |
| `RawEvent` | `payload` | Passed through as supplied |

Use `to_ndjson_line(event)` to encode one event per line.
`from_legacy_ndjson_line(line)` and `from_legacy_dict(payload)` decode events
from the existing wire format. The codec preserves unrecognized legacy
payloads as `RawEvent`.

A `CitationFix` carries replacement answer text after citation correction.
For buffered callers, `PipelineResult.from_events()` collects events and uses
the final answer or accumulated token deltas. Use the streaming iterator for
incremental rendering.

[Wire codecs](../../src/pathyderm/streaming/codecs.py) ·
[Result tests](../../tests/unit/pipelines/test_result.py)
