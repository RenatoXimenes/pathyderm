"""
SourceRegistry: Typed Evidence Pack for PathRAG Citation Pipeline.

Architecture inspired by:
- Dify: RetrievalSourceMetadata (Pydantic-typed, position-ordered)
- RAGFlow: Integer-only citation IDs (zero LLM ambiguity)
- PathRAG internal docs: estrategia-citacao-deterministica.md

This module provides:
1. SourceRecord — Pydantic model representing a single retrieved source
2. SourceRegistry — Append-only registry with auto-incrementing evidence_ids

Design principles:
- evidence_id is the ONLY canonical key for a citation in a session
- document_id is the real UUID from rag_documents (never exposed to LLM)
- The LLM sees only [E0], [E1], [E2] — the backend resolves to real IDs
- Dedup by document_id prevents the same source from getting multiple evidence_ids
"""

import logging
import re
from typing import Any

from pydantic import BaseModel, Field

from .citation_logging import log_citation_event
from .sources import _safe_citation_id

logger = logging.getLogger("PathRAG_Agent")


class SourceRecord(BaseModel):
    """Canonical representation of a retrieved source (Dify pattern).

    Every tool that retrieves documents must produce SourceRecords.
    The evidence_id is assigned automatically by SourceRegistry.add().
    """

    evidence_id: int = Field(description="Auto-incremented session-unique ID: 0, 1, 2...")
    document_id: str = Field(description="Real ID from rag_documents (e.g. '2422')")
    full_doc_id: str = Field(
        default="",
        description="Prefixed form (e.g. 'doc-2422')",
    )
    chunk_id: str = Field(
        default="",
        description="Chunk identifier (e.g. 'doc-2422::p3::c6')",
    )
    filename: str = Field(
        default="",
        description="Source filename for display",
    )
    content_preview: str = Field(
        default="",
        description="First 500 chars of content for similarity matching",
    )
    score: float = Field(
        default=0.0,
        description="Retrieval score (0.0-1.0)",
    )
    retriever: str = Field(
        default="",
        description="Tool that produced this source (e.g. 'pathrag_search')",
    )
    page: Any = Field(
        default=None,
        description="Page number if available",
    )
    start_line: int | None = Field(
        default=None,
        description="Start line in source document",
    )
    end_line: int | None = Field(
        default=None,
        description="End line in source document",
    )
    parent_doc_id: str | None = Field(
        default=None,
        description="Parent document ID for chunks",
    )


class SourceRegistry:
    """Append-only registry of retrieved sources with auto-increment.

    Inspired by RAGFlow's integer-only citation scheme and Dify's
    typed RetrievalSourceMetadata pattern.

    Key invariants:
    - evidence_id is monotonically increasing (0, 1, 2...)
    - Same document_id always maps to the same evidence_id (dedup)
    - Registry is append-only — sources are never removed within a session
    - All aliases (full_doc_id, chunk_id, etc.) resolve to the same record
    """

    def __init__(self):
        self._records: list[SourceRecord] = []
        self._next_id: int = 0
        # Primary dedup index: document_id → evidence_id
        self._doc_id_index: dict[str, int] = {}
        # Full index: document_id → all evidence_ids for that document
        self._doc_records_index: dict[str, list[int]] = {}
        # Secondary alias index: any known alias → evidence_id
        self._alias_index: dict[str, int] = {}

    def add(
        self,
        document_id: str,
        full_doc_id: str = "",
        chunk_id: str = "",
        filename: str = "",
        content_preview: str = "",
        score: float = 0.0,
        retriever: str = "",
        page: Any = None,
        start_line: int | None = None,
        end_line: int | None = None,
        parent_doc_id: str | None = None,
    ) -> SourceRecord:
        """Register a source and return the SourceRecord with assigned evidence_id.

        Dedup: if the same document_id was already registered, returns the
        existing record without creating a duplicate. This is critical to
        prevent the same source from appearing as both [E0] and [E3].
        """
        doc_id_clean = str(document_id).strip()
        if not doc_id_clean:
            raise ValueError("document_id cannot be empty")

        def _coerce_page(value: Any) -> Any:
            if isinstance(value, list):
                value = value[0] if value else None
            if value is not None:
                try:
                    value = int(value)
                except (ValueError, TypeError):
                    value = None
            return value

        def _span_len(start: int | None, end: int | None) -> int | None:
            if start is None:
                return None
            if end is None:
                return 1
            return max(1, end - start + 1)

        page = _coerce_page(page)

        def _same_page(a: Any, b: Any) -> bool:
            return a is not None and b is not None and a == b

        def _ranges_overlap_local(
            start_a: int | None,
            end_a: int | None,
            start_b: int | None,
            end_b: int | None,
        ) -> bool:
            if start_a is None or start_b is None:
                return False
            end_a = end_a or start_a
            end_b = end_b or start_b
            return max(start_a, start_b) <= min(end_a, end_b)

        def _is_same_evidence(existing: SourceRecord) -> bool:
            if chunk_id and existing.chunk_id and chunk_id == existing.chunk_id:
                return True
            if (
                full_doc_id
                and existing.full_doc_id
                and full_doc_id == existing.full_doc_id
                and (
                    not chunk_id
                    and not existing.chunk_id
                    and page is None
                    and existing.page is None
                )
            ):
                return True
            if (
                full_doc_id
                and existing.full_doc_id
                and full_doc_id == existing.full_doc_id
                and existing.page is None
                and existing.start_line is None
            ):
                return True
            if _same_page(existing.page, page) and _ranges_overlap_local(
                existing.start_line,
                existing.end_line,
                start_line,
                end_line,
            ):
                return True
            return bool(
                existing.page is None
                and page is None
                and existing.start_line is None
                and start_line is None
            )

        # Dedup against a compatible record for the same document_id.
        candidate_eids = self._doc_records_index.get(doc_id_clean, [])
        existing = None
        if candidate_eids:
            for eid in candidate_eids:
                record = self._records[eid]
                if _is_same_evidence(record):
                    existing = record
                    break

        if existing is not None:
            before_state = {
                "evidence_id": existing.evidence_id,
                "document_id": existing.document_id,
                "chunk_id": existing.chunk_id,
                "filename": existing.filename,
                "page": existing.page,
                "start_line": existing.start_line,
                "end_line": existing.end_line,
                "score": existing.score,
                "retriever": existing.retriever,
            }
            # Update score if newer is higher (preserve best retrieval signal)
            if score > existing.score:
                existing.score = score

            # Precision upgrade: if the new registration brings page/line metadata
            # that is missing or narrower than the current record, keep the more
            # precise version for downstream clipping and highlighting.
            if not existing.filename and filename:
                existing.filename = filename
            if not existing.full_doc_id and full_doc_id:
                existing.full_doc_id = full_doc_id
            if not existing.parent_doc_id and parent_doc_id:
                existing.parent_doc_id = parent_doc_id
            if not existing.content_preview and content_preview:
                existing.content_preview = content_preview[:500]
            if existing.page is None and page is not None:
                existing.page = page

            # Never mix chunk metadata from one page/span with lines from another.
            # This was producing impossible pairs like chunk p8 with pag:1 ln:1-10.
            if (
                not existing.chunk_id
                and chunk_id
                and (
                    existing.start_line is None
                    or existing.page is None
                    or page is None
                    or _same_page(existing.page, page)
                )
            ):
                existing.chunk_id = chunk_id

            existing_span = _span_len(existing.start_line, existing.end_line)
            incoming_span = _span_len(start_line, end_line)
            should_upgrade_lines = False
            if (existing.start_line is None and start_line is not None) or (
                start_line is not None
                and incoming_span is not None
                and existing_span is not None
                and (existing.page is None or page is None or _same_page(existing.page, page))
                and incoming_span < existing_span
            ):
                should_upgrade_lines = True

            if should_upgrade_lines:
                existing.start_line = start_line
                existing.end_line = end_line
                if page is not None:
                    existing.page = page
                if chunk_id:
                    existing.chunk_id = chunk_id

            # Dedup updates can add a chunk/full-doc alias after the original
            # record was indexed. Keep lookup aliases in sync, including the
            # UI-safe form used in final citation tags.
            updated_aliases = {
                doc_id_clean,
                existing.document_id,
                existing.full_doc_id,
                existing.chunk_id,
                str(existing.parent_doc_id) if existing.parent_doc_id else "",
                full_doc_id,
                chunk_id,
                str(parent_doc_id) if parent_doc_id else "",
            }
            updated_aliases.update(
                _safe_citation_id(alias) for alias in list(updated_aliases) if alias
            )
            for alias in updated_aliases:
                alias = str(alias or "").strip()
                if alias and alias not in self._alias_index:
                    self._alias_index[alias] = existing.evidence_id

            log_citation_event(
                "source_registry_dedup_hit",
                document_id=doc_id_clean,
                incoming={
                    "full_doc_id": full_doc_id,
                    "chunk_id": chunk_id,
                    "filename": filename,
                    "page": page,
                    "start_line": start_line,
                    "end_line": end_line,
                    "score": score,
                    "retriever": retriever,
                },
                before=before_state,
                after={
                    "evidence_id": existing.evidence_id,
                    "document_id": existing.document_id,
                    "chunk_id": existing.chunk_id,
                    "filename": existing.filename,
                    "page": existing.page,
                    "start_line": existing.start_line,
                    "end_line": existing.end_line,
                    "score": existing.score,
                    "retriever": existing.retriever,
                },
                line_upgrade_applied=should_upgrade_lines,
            )

            return existing

        record = SourceRecord(
            evidence_id=self._next_id,
            document_id=doc_id_clean,
            full_doc_id=full_doc_id,
            chunk_id=chunk_id,
            filename=filename,
            content_preview=content_preview[:500] if content_preview else "",
            score=score,
            retriever=retriever,
            page=page,
            start_line=start_line,
            end_line=end_line,
            parent_doc_id=parent_doc_id,
        )

        # Score inheritance: if a new chunk arrives with score=0 but the same
        # document already has chunks with score > 0, inherit the best sibling
        # score. This prevents important chunks from sinking to the bottom of
        # the evidence table where SLMs never read them.
        if record.score == 0.0 and doc_id_clean in self._doc_records_index:
            sibling_eids = self._doc_records_index[doc_id_clean]
            best_sibling_score = max(
                (self._records[eid].score for eid in sibling_eids),
                default=0.0,
            )
            if best_sibling_score > 0:
                record.score = best_sibling_score

        self._records.append(record)
        self._doc_records_index.setdefault(doc_id_clean, []).append(self._next_id)
        self._doc_id_index.setdefault(doc_id_clean, self._next_id)

        # Build alias index for bidirectional resolution
        aliases = {
            doc_id_clean,
            full_doc_id,
            chunk_id,
            str(parent_doc_id) if parent_doc_id else "",
        }
        aliases.update(_safe_citation_id(a) for a in list(aliases) if a)
        # Also index the numeric-only form (e.g. "2422" from "doc-2422")
        numeric_form = re.sub(r"^(?:doc|chunk)-", "", doc_id_clean)
        if numeric_form != doc_id_clean:
            aliases.add(numeric_form)

        for alias in aliases:
            alias = alias.strip()
            if alias and alias not in self._alias_index:
                self._alias_index[alias] = self._next_id

        log_citation_event(
            "source_registry_add",
            evidence_id=record.evidence_id,
            document_id=record.document_id,
            full_doc_id=record.full_doc_id,
            chunk_id=record.chunk_id,
            filename=record.filename,
            page=record.page,
            start_line=record.start_line,
            end_line=record.end_line,
            retriever=record.retriever,
            score=record.score,
            parent_doc_id=record.parent_doc_id,
            aliases=sorted(a for a in aliases if a),
        )

        self._next_id += 1
        return record

    def get(self, evidence_id: int) -> SourceRecord | None:
        """Retrieve a SourceRecord by its evidence_id."""
        if 0 <= evidence_id < len(self._records):
            return self._records[evidence_id]
        return None

    def get_by_doc_id(self, doc_id: str) -> SourceRecord | None:
        """Retrieve a SourceRecord by document_id or any known alias."""
        doc_id_clean = str(doc_id).strip()
        eid = self._alias_index.get(doc_id_clean)
        if eid is not None:
            return self._records[eid]
        # Fallback: try numeric extraction
        numeric = re.sub(r"^(?:doc|chunk)-", "", doc_id_clean)
        eid = self._alias_index.get(numeric)
        if eid is not None:
            return self._records[eid]
        return None

    def resolve(self, evidence_id: int) -> str | None:
        """Resolve evidence_id → document_id for deterministic binding.

        This is the core function used by submit_answer to convert
        [E0] → [id_doc:2422] before passing to CiteFix.
        """
        record = self.get(evidence_id)
        return record.document_id if record else None

    def get_valid_ids(self) -> list[str]:
        """Return list of document_ids (compatible with valid_document_ids).

        Provides backward compatibility with the existing scratchpad-based
        system during the migration period.
        """
        ids = []
        for r in self._records:
            ids.append(r.document_id)
            safe_document_id = _safe_citation_id(r.document_id)
            if safe_document_id and safe_document_id != r.document_id:
                ids.append(safe_document_id)
            # Also add prefixed form for bidirectional matching
            if r.full_doc_id and r.full_doc_id != r.document_id:
                ids.append(r.full_doc_id)
                safe_full_doc_id = _safe_citation_id(r.full_doc_id)
                if safe_full_doc_id and safe_full_doc_id != r.full_doc_id:
                    ids.append(safe_full_doc_id)
            if r.chunk_id and r.chunk_id != r.document_id:
                ids.append(r.chunk_id)
                safe_chunk_id = _safe_citation_id(r.chunk_id)
                if safe_chunk_id and safe_chunk_id != r.chunk_id:
                    ids.append(safe_chunk_id)
            # Add numeric form
            numeric = re.sub(r"^(?:doc|chunk)-", "", r.document_id)
            if numeric != r.document_id and numeric not in ids:
                ids.append(numeric)
        return ids

    def to_evidence_table(self, max_entries: int | None = None) -> str:
        """Generate evidence table for LLM prompt injection.

        Returns a formatted string listing all available sources with
        their evidence_ids, so the LLM knows what [E0], [E1] etc refer to.

        Content Dedup: entries sharing near-identical content_preview
        are collapsed to prevent the model from anchoring on repeated
        institutional headers (latent anti-anchoring).

        Args:
            max_entries: If set, cap the table to this many entries (highest scored first)
                        to prevent evidence explosion that confuses the LLM.
        """
        if not self._records:
            return ""

        records = self._records
        if max_entries and len(records) > max_entries:
            # Show top-scored entries to keep the LLM focused
            records = sorted(records, key=lambda r: r.score, reverse=True)[:max_entries]

        # Content dedup: group entries by the first 60 chars of content_preview
        # to detect repeated institutional headers across different documents.
        _preview_groups: dict[str, list] = {}
        for r in records:
            _key = (r.content_preview or "")[:60].strip()
            if _key:
                _preview_groups.setdefault(_key, []).append(r)

        # Build a set of evidence_ids to suppress (show only first per group)
        _suppressed: set[int] = set()
        for _key, _group in _preview_groups.items():
            if len(_group) >= 3:  # Only collapse when 3+ sources share content
                # Keep the highest-scored one, suppress the rest
                _group_sorted = sorted(_group, key=lambda r: r.score, reverse=True)
                for _r in _group_sorted[1:]:
                    _suppressed.add(_r.evidence_id)

        lines = ["--- [SOURCES AVAILABLE FOR CITATION] ---"]
        _collapsed_count = 0
        for r in records:
            if r.evidence_id in _suppressed:
                _collapsed_count += 1
                continue
            page_info = f", page:{r.page}" if r.page else ""
            preview = f" | «{r.content_preview[:80]}...»" if r.content_preview else ""
            # Check if this record represents a collapsed group
            _key = (r.content_preview or "")[:60].strip()
            _group = _preview_groups.get(_key, [])
            _group_note = f" (+{len(_group) - 1} similar sources)" if len(_group) >= 3 else ""
            lines.append(
                f"[E{r.evidence_id}] file={r.filename or 'N/A'}"
                f", doc_id={r.document_id}{page_info}{preview}{_group_note}"
            )
        if _collapsed_count:
            lines.append(
                f"[{_collapsed_count} sources with duplicate content were collapsed for clarity]"
            )
        if max_entries and len(self._records) > max_entries:
            lines.append(f"[... +{len(self._records) - max_entries} additional sources available]")
        lines.append("Use [E0], [E1] etc. in your citations.")
        lines.append("---")
        return "\n".join(lines)

    def dump(self) -> list[dict]:
        """Serialize for persistence in Chat.context."""
        return [r.model_dump() for r in self._records]

    @classmethod
    def from_dump(cls, data: list[dict]) -> "SourceRegistry":
        """Deserialize from Chat.context data."""
        registry = cls()
        for item in data:
            registry.add(
                document_id=item["document_id"],
                full_doc_id=item.get("full_doc_id", ""),
                chunk_id=item.get("chunk_id", ""),
                filename=item.get("filename", ""),
                content_preview=item.get("content_preview", ""),
                score=item.get("score", 0.0),
                retriever=item.get("retriever", ""),
                page=item.get("page"),
                start_line=item.get("start_line"),
                end_line=item.get("end_line"),
                parent_doc_id=item.get("parent_doc_id"),
            )
        return registry

    def __len__(self) -> int:
        return len(self._records)

    def __bool__(self) -> bool:
        return len(self._records) > 0

    def __iter__(self):
        return iter(self._records)

    def __repr__(self) -> str:
        return f"SourceRegistry({len(self._records)} sources)"
