"""GeneratedAnswer — final output of the generation pipeline."""

from __future__ import annotations

from dataclasses import dataclass, field

from pathyderm.schemas.citation import Citation


@dataclass(frozen=True)
class GeneratedAnswer:
    """Final answer delivered to the user.

    Attributes:
        text: text of the answer (with placeholders [E0]/[E1] already validated).
        quotes: list of solved citations (chunk + span).
        confidence: aggregated generator confidence (0..1).
        abstained: True if the model abstains ("information does not appear").
        trace_id: rastreabilidade.
        methadata: telemetry (used models, total tokens, etc.)
    """

    text: str
    citations: list[Citation]
    confidence: float = 1.0
    abstained: bool = False
    trace_id: str | None = None
    metadata: dict[str, str] = field(default_factory=dict)
