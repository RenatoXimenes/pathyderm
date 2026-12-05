"""
[Slice 30] Semantic Rebind Citations — Extracted from citation_validator.py (Strangler Fig)

Largest validator function (337 lines) with two correction layers:

    1. REBIND DE DOCUMENTO:
       Whether the current quote has weak lexical support and another retrievated source
       It's clearly better for the same line, exchange the quote
       only fire when score_dif > 0.12 OR cue_score clearly higher OR
       entity_score dominante.

       ENTITY VETO: whether the current source contains structured entities
       (emails, dates, monetary values) that match the value of the clay,
       DO NOT rebind — entity match is the strongest evidence.

    2. LINE REANCHOR:
       After rebind (or without it), search for the best `[ln:N]` window inside
       from the source chosen and re-links the tag with more precise lines.

       LLM LINE TRUST GUARD: if LLM has already placed a `|ln:N` with minimal score
       Relevant (>=0.03), does not move to a distant line (>3 lines)
       — preserves LLM semantic decision that token overlap does not capture.
       BYPASS: ratio > 5x allows for even distant movement.

       GHOST MEMORY FALLBACK: If the current line does not match anything and the new
       Neither does it, strips `|ln:X-Y` to fall gracefully into doc-level
       (avoids visual pollution in the UI with ghost highlights).

       FAT HIGH FALLBACK: if current_end - current_start >= 20 lines
       (LLM quotes whole Chunk by laziness) and can not to narrow, strip.
"""

from .citation_logging import log_citation_event, summarize_source_item
from .matching import (
    IDDOC_CITATION_REGEX,
    IDDOC_FULL_TAG_REGEX,
    _claim_match_score,
    _extract_claim_parts,
    _extract_line_range_from_tag,
    _extract_numbered_lines,
    _ranges_overlap,
    _semantic_tokenize,
)
from .matching import (
    _find_best_line_span_for_claim as _find_best_line_span_for_claim_raw,
)
from .sources import (
    _build_citation_tag_from_source,
    _build_citation_tag_from_source_with_lines,
    _build_source_lookup,
    _extract_doc_id_from_tag,
    _get_source_text,
)


def _semantic_rebind_citations(text: str, sources: list[dict]) -> tuple[str, list[dict]]:
    """Rebind obviously wrong citations to a better available source.

    This stays intentionally conservative: it only swaps citations when the
    currently cited source has very weak lexical support and another retrieved
    source is clearly better for the same line/block.
    """
    if not text or not sources:
        return text, []

    source_lookup = _build_source_lookup(sources)
    scored_sources = []
    seen_objects = set()
    for src in sources:
        obj_id = id(src)
        if obj_id in seen_objects:
            continue
        seen_objects.add(obj_id)
        source_text = _get_source_text(src)
        if _semantic_tokenize(source_text):
            scored_sources.append((src, source_text))

    if not scored_sources:
        return text, []

    corrections = []
    output_lines = []
    for raw_line in text.splitlines():
        if not IDDOC_CITATION_REGEX.search(raw_line):
            output_lines.append(raw_line)
            continue

        label, value, line_without_tags = _extract_claim_parts(raw_line)
        line_tokens = _semantic_tokenize(line_without_tags)
        if len(line_tokens) < 2:
            output_lines.append(raw_line)
            continue

        updated_line = raw_line
        line_corrections = []
        for full_tag in list(IDDOC_FULL_TAG_REGEX.finditer(raw_line)):
            tag = full_tag.group(0)
            doc_id = _extract_doc_id_from_tag(tag)
            if not doc_id:
                continue

            current_srcs = source_lookup.get(doc_id)
            current_score = 0.0
            current_components = {}
            current_src = None
            if current_srcs:
                for src in current_srcs:
                    score, comps = _claim_match_score(
                        label, value, line_without_tags, _get_source_text(src)
                    )
                    if current_src is None or score > current_score:
                        current_score = score
                        current_components = comps
                        current_src = src

            best_source = current_src
            best_score = current_score
            best_components = current_components
            for src, src_text in scored_sources:
                score, components = _claim_match_score(label, value, line_without_tags, src_text)
                if score > best_score:
                    best_source = src
                    best_score = score
                    best_components = components

            chosen_source = current_src
            chosen_tag = tag
            chosen_id = doc_id

            best_id = _extract_doc_id_from_tag(
                _build_citation_tag_from_source(best_source or {}) or ""
            )
            # ENTITY VETO: If the current source contains exact structured
            # entities (emails, CNPJs, dates, monetary values) matching the
            # claim value, do NOT rebind — entity match is the strongest
            # evidence that the citation is correct. This prevents false
            # positive rebinds where a cue keyword (e.g. "contato") matches
            # an unrelated context (e.g. "contato técnico/clínico").
            current_has_entity_anchor = current_components.get("entity_score", 0.0) >= 0.5
            chunk_id_changed = (
                best_source.get("chunk_id") != current_src.get("chunk_id")
                if "chunk_id" in best_source and "chunk_id" in current_src
                else best_source != current_src
            )

            should_rebind = (
                best_source is not None
                and best_id is not None
                # Allow rebinds to different documents OR different chunks within the same document
                and (best_id != doc_id or chunk_id_changed)
                and not current_has_entity_anchor
                and (
                    (best_score >= 0.22 and best_score - current_score >= 0.12)
                    or (
                        best_components.get("cue_score", 0.0) >= 0.34
                        and current_components.get("cue_score", 0.0) < 0.12
                        and best_score >= 0.14
                    )
                    or (
                        best_components.get("entity_score", 0.0)
                        >= current_components.get("entity_score", 0.0) + 0.5
                        and best_score >= 0.15
                    )
                )
            )

            if current_has_entity_anchor and not should_rebind and best_id != doc_id:
                log_citation_event(
                    "semantic_rebind_entity_veto",
                    line_preview=raw_line,
                    cited_ids=[doc_id],
                    vetoed_candidate_id=best_id,
                    current_entity_score=current_components.get("entity_score", 0.0),
                    candidate_cue_score=best_components.get("cue_score", 0.0),
                    candidate_total_score=round(best_score, 3),
                )

            if should_rebind:
                replacement_tag = _build_citation_tag_from_source(best_source)
                if replacement_tag:
                    updated_line = updated_line.replace(tag, replacement_tag, 1)
                    chosen_source = best_source
                    chosen_tag = replacement_tag
                    chosen_id = best_id
                    line_corrections.append(
                        {
                            "status": "semantic_rebind",
                            "from": [doc_id],
                            "to": best_id,
                            "score_before": round(current_score, 3),
                            "score_after": round(best_score, 3),
                        }
                    )
                    log_citation_event(
                        "semantic_rebind_applied",
                        line_preview=raw_line,
                        cited_ids=[doc_id],
                        replacement_id=best_id,
                        score_before=round(current_score, 3),
                        score_after=round(best_score, 3),
                        score_components_before=current_components,
                        score_components_after=best_components,
                        replacement_source=summarize_source_item(best_source),
                    )

            if chosen_source is not None:
                best_start, best_end, best_line_score = _find_best_line_span_for_claim_raw(
                    label, value, line_without_tags, _get_source_text(chosen_source)
                )
                current_start, current_end = _extract_line_range_from_tag(chosen_tag)
                current_window_score = 0.0
                if current_start is not None and current_end is not None:
                    numbered = _extract_numbered_lines(_get_source_text(chosen_source))
                    window_text = " ".join(
                        txt for ln, txt in numbered if current_start <= ln <= current_end
                    )
                    if window_text:
                        current_window_score, _ = _claim_match_score(
                            label, value, line_without_tags, window_text
                        )

                # Use a higher threshold for page-only citations (no LLM line signal)
                # vs citations that already have a line number from the LLM.
                # Page-only citations have no LLM evidence to anchor, so we need
                # stronger lexical support before inventing a line number.
                reanchor_threshold = 0.18 if current_start is not None else 0.28

                src_start = chosen_source.get("start_line")
                if src_start is None:
                    meta = (
                        chosen_source.get("meta")
                        if isinstance(chosen_source.get("meta"), dict)
                        else {}
                    )
                    src_start = meta.get("start_line")
                src_end = chosen_source.get("end_line")
                if src_end is None:
                    meta = (
                        chosen_source.get("meta")
                        if isinstance(chosen_source.get("meta"), dict)
                        else {}
                    )
                    src_end = meta.get("end_line")
                is_full_chunk_range = (
                    current_start is not None
                    and current_end is not None
                    and src_start is not None
                    and src_end is not None
                    and current_start == src_start
                    and current_end == src_end
                )

                should_reanchor = (
                    best_start is not None
                    and best_line_score >= reanchor_threshold
                    and (
                        current_start is None
                        or is_full_chunk_range
                        or not _ranges_overlap(current_start, current_end, best_start, best_end)
                        or best_line_score > current_window_score + 0.05
                        or (
                            current_end is not None
                            and best_end is not None
                            and (current_end - current_start) >= (best_end - best_start) + 3
                            and best_line_score >= current_window_score - 0.05
                        )
                    )
                )

                # ── LLM Line Trust Guard ──
                # When the LLM explicitly chose a line (via |ln:N in the evidence
                # tag) that was accepted by _resolve_evidence_ids as within chunk
                # bounds, do NOT move the citation to a completely different line.
                # The LLM has semantic context (e.g., who attended an event, who
                # sent an email) that pure token overlap cannot capture.
                # Only allow refinement to immediately adjacent lines (±1).
                #
                # THRESHOLD: Only protect the line if it has at least minimal
                # relevance (score >= 0.03). If score ≈ 0, the LLM probably
                # guessed the line number randomly, and re-anchor should fix it.
                #
                # BYPASS: If the current range covers the entire source chunk
                # (i.e., it was machine-generated by _build_citation_tag_from_source
                # after a rebind, NOT explicitly chosen by the LLM), do NOT
                # protect it — always allow narrowing.

                if (
                    should_reanchor
                    and current_start is not None
                    and best_start is not None
                    and not is_full_chunk_range
                    and not _ranges_overlap(current_start, current_end, best_start, best_end)
                    and abs(current_start - best_start) > 3
                    and current_window_score >= 0.03
                    # Score-ratio bypass: if the proposed line is overwhelmingly
                    # better (>5x), the LLM clearly picked the wrong line.
                    # Allow the re-anchor regardless of distance.
                    and not (
                        best_line_score > 0.25
                        and (
                            current_window_score < 0.01
                            or best_line_score / max(current_window_score, 0.001) > 5
                        )
                    )
                ):
                    should_reanchor = False
                    log_citation_event(
                        "citation_line_reanchor_llm_guard",
                        line_preview=raw_line,
                        source_id=chosen_id,
                        current_line=current_start,
                        proposed_line=best_start,
                        distance=abs(current_start - best_start),
                        current_score=round(current_window_score, 3),
                        proposed_score=round(best_line_score, 3),
                        reason="LLM-chosen line preserved; re-anchor blocked for non-adjacent move",
                    )

                if should_reanchor:
                    reanchored_tag = _build_citation_tag_from_source_with_lines(
                        chosen_source, best_start, best_end
                    )
                    if reanchored_tag and reanchored_tag != chosen_tag:
                        updated_line = updated_line.replace(chosen_tag, reanchored_tag, 1)
                        line_corrections.append(
                            {
                                "status": "line_reanchor",
                                "source": chosen_id,
                                "from_line": current_start,
                                "from_end_line": current_end,
                                "to_line": best_start,
                                "to_end_line": best_end,
                                "score_before": round(current_window_score, 3),
                                "score_after": round(best_line_score, 3),
                            }
                        )
                        log_citation_event(
                            "citation_line_reanchor_applied",
                            line_preview=raw_line,
                            source_id=chosen_id,
                            old_tag=chosen_tag,
                            new_tag=reanchored_tag,
                            score_before=round(current_window_score, 3),
                            score_after=round(best_line_score, 3),
                            matched_source=summarize_source_item(chosen_source),
                        )
                else:
                    # GHOST MEMORY & FAT HIGHLIGHT FALLBACK
                    # If the LLM generated a line tag but the fact is entirely missing from the context (Ghost Memory),
                    # OR if the LLM lazily cited an enormous chunk (>20 lines) and we cannot narrow it down precisely,
                    # strip the `|ln:X-Y` to fail gracefully to document-level resolution, saving the UI from visual noise.
                    is_fat_highlight = (
                        current_start is not None
                        and current_end is not None
                        and (current_end - current_start) >= 20
                    )

                    if (
                        current_start is not None
                        and best_line_score < 0.18
                        and (current_window_score < 0.05 or is_fat_highlight)
                    ):
                        stripped_tag = _build_citation_tag_from_source(chosen_source)
                        if stripped_tag and stripped_tag != chosen_tag:
                            updated_line = updated_line.replace(chosen_tag, stripped_tag, 1)
                            line_corrections.append(
                                {
                                    "status": "ghost_memory_strip",
                                    "source": chosen_id,
                                    "old_tag": chosen_tag,
                                    "new_tag": stripped_tag,
                                    "score_before": round(current_window_score, 3),
                                    "score_after": 0.0,
                                }
                            )
                            log_citation_event(
                                "citation_ghost_memory_stripped",
                                line_preview=raw_line,
                                source_id=chosen_id,
                                old_tag=chosen_tag,
                                new_tag=stripped_tag,
                                reason="LLM generated vague/massive line bounds or ghost memory. Downgraded to document-level tag via native architect function to prevent UI pollution.",
                            )

        corrections.extend(line_corrections)
        output_lines.append(updated_line)

    return "\n".join(output_lines), corrections
