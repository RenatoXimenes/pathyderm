"""Citation — reference to a piece of evidence used in the answer.

`SourceSpan` is the exact stretch (offsets) within a chunk. `Citation` is the
semantic reference (e.g. `[E0]`, `[E1]`) used in the text of the generated response.
"""

from __future__ import annotations

from dataclasses import dataclass, field


@dataclass(frozen=True)
class SourceSpan:
    """Excerpt inside a chunk."""

    chunk_id: str
    document_id: str
    start: int  # initial offset in chunk text
    end: int  # offset final (exclusivo)
    text: str  # copy of the snippet (cache to UI)
    page_number: int | None = None


@dataclass(frozen=True)
class Citation:
    """Quote within the text of a generated answer.

    Convention: label is `[E0]`, `[E1]`, etc. (evidence pack index).
    """

    label: str  # "[E0]", "[E1]"
    source_span: SourceSpan
    confidence: float = 1.0  # 0.1 (validator may mark weak)
    metadata: dict[str, str] = field(default_factory=dict)
