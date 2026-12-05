"""
PipelineResult — buffered collection of a pipeline execution.

`Pipeline.run()` is streaming-first (`AsyncIterator[PipelineEvent]`), but
in tests / scripts / non-streaming clients it is useful to have the full result
aggregate. `collect_pipeline()` in `protocol.py` does the collection and returns this
class.

DO NOT use in production request handler — loses streaming, holds everything in
memory, delay the response until the pipeline is finished.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any

from pathyderm.streaming.events import (
    CitationFix,
    CitationValidated,
    Error,
    Final,
    PipelineEvent,
    Started,
    TokenDelta,
)


@dataclass(frozen=True)
class PipelineResult:
    """Aggregated result of a complete pipeline execution.

    Built by `collect_pipeline()`. Immutable — makes it easy to use in tests
    without worrying about side-effects.

    Attributes:
        events: chronological list of ALL events issued.
        answer: text of the answer. When pipeline streamed via TokenDelta,
            is the concatenation of the tokens; when it issued non-empty Final.answer,
            Use that value.
        quotes: list of citations of the Final event (if any).
        usage: usage dict from the Final event (tokens, cost), if any.
        error: present if the last event was Error; otherwise None.
        completed: True if finished with Final, False if Error/cancelled.
        pipeline_name: name of the pipeline that ran (Started).
        trace_id: Propagated trace ID.
        token_count: number of TokenDelta events issued.
        metadata: combined dict of Started/Final metadata.
    """

    events: list[PipelineEvent]
    answer: str
    citations: list[dict[str, Any]] = field(default_factory=list)
    usage: dict[str, Any] | None = None
    error: Error | None = None
    completed: bool = False
    pipeline_name: str = ""
    trace_id: str = ""
    token_count: int = 0
    metadata: dict[str, Any] = field(default_factory=dict)

    @classmethod
    def from_events(cls, events: list[PipelineEvent]) -> PipelineResult:
        """Builds PipelineResult from a list of events.

        Most used in tests:
            result = PipelineResult.from_events(
                await collect_pipeline_events(p, req, cfg, ctx)
            )
            assert result.answer == "..."
        """
        answer = ""
        citations: list[dict[str, Any]] = []
        usage: dict[str, Any] | None = None
        error_event: Error | None = None
        completed = False
        pipeline_name = ""
        trace_id = ""
        token_count = 0
        metadata: dict[str, Any] = {}

        token_buffer: list[str] = []

        for ev in events:
            if isinstance(ev, Started):
                pipeline_name = ev.pipeline_name
                trace_id = ev.trace_id
                if ev.metadata:
                    metadata.update(ev.metadata)
            elif isinstance(ev, TokenDelta):
                if not ev.reasoning:
                    token_buffer.append(ev.content)
                    token_count += 1
            elif isinstance(ev, Final):
                completed = True
                # Final.answer can be empty (legacy adapter type)
                if ev.answer:
                    answer = ev.answer
                citations = list(ev.citations)
                usage = ev.usage
                if ev.metadata:
                    metadata.update(ev.metadata)
            elif isinstance(ev, Error):
                error_event = ev
                completed = False

        # Fallback: If Final.answer came empty, use token buffer
        if not answer and token_buffer:
            answer = "".join(token_buffer)

        return cls(
            events=list(events),
            answer=answer,
            citations=citations,
            usage=usage,
            error=error_event,
            completed=completed,
            pipeline_name=pipeline_name,
            trace_id=trace_id,
            token_count=token_count,
            metadata=metadata,
        )

    def events_of_type(self, event_type: type) -> list[PipelineEvent]:
        """Filter events by class. Ex: result.events_of_type(Thinking)."""
        return [ev for ev in self.events if isinstance(ev, event_type)]

    def has_citation_fix(self) -> bool:
        """True if any CitationFix was issued (legal citefix_pipeline)."""
        return any(isinstance(ev, CitationFix) for ev in self.events)

    def citation_validation_summary(self) -> CitationValidated | None:
        """Returns the last CitationValidated event (most recent)."""
        for ev in reversed(self.events):
            if isinstance(ev, CitationValidated):
                return ev
        return None
