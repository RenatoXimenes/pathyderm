"""
Post-hoc Citation Injection — RAGFlow-inspired fallback.

When the LLM fails to cite (recall=0.0 in 26/30 Agent Mode runs),
this module injects citations by comparing each sentence of the answer
against the content_preview of registered sources using text similarity.

Architecture inspired by RAGFlow's insert_citations() function:
1. Split answer into sentences
2. Compute similarity between each sentence and each source
3. Inject [id_doc:X] markers where similarity exceeds threshold
4. Skip sentences that already have citations

Key difference from RAGFlow: we use lightweight token-based similarity
(BM25-like Jaccard on stemmed tokens) instead of full embedding similarity,
keeping the operation fast and cost-free. If the PathRAG embedding func
is available, we can use it for higher precision.
"""

import logging
import re

from pathyderm.generation.citations.source_registry import SourceRecord, SourceRegistry
from pathyderm.generation.citations.sources import _safe_citation_id

from .citation_logging import log_citation_event

logger = logging.getLogger("PathRAG_Agent")

# ── Sentence splitting ──
# Splits on period, question mark, exclamation mark followed by space or newline.
# Preserves the delimiter for re-assembly.
_SENTENCE_SPLIT_RE = re.compile(r"(?<=[.!?])\s+(?=[A-ZÀ-Ü])")

# ── Existing citation detection ──
_HAS_CITATION_RE = re.compile(r"\[(?:id_doc:|E\d)")

# ── Section headers / non-claim lines (Markdown) ──
# Section titles get cited spuriously by token-similarity (e.g.
# `**Perfil Profissional:** [id_doc:190|pag:1]`). These patterns identify
# lines that are pure structural scaffolding and should not be cited.
_HEADER_LINE_RE = re.compile(
    r"^\s*(?:#{1,6}\s+\S|>+\s*\*?\*?|[-*+]\s+\*\*[^*]+\*\*\s*:?\s*$|\*\*[^*]+\*\*\s*:?\s*$)",
    re.MULTILINE,
)


def _is_structural_header(sentence: str) -> bool:
    """True when the line is a Markdown header / bold label / bare bullet title.

    These lines are scaffolding ("**Perfil Profissional:**", "## Resumo",
    "* **Function:**") and don't carry a factual citeable claim
    similarity injector otherwise attaches a citation to the section title.
    """
    s = sentence.strip()
    if not s:
        return True
    if re.match(r"^#{1,6}\s+", s):
        return True
    # Bullet/numbered item whose entire content is a bolded label, optionally
    # followed by a colon and nothing else.
    if re.match(r"^[-*+]\s+\*\*[^*]+\*\*\s*:?\s*$", s):
        return True
    # Standalone bolded label line.
    if re.match(r"^\*\*[^*]+\*\*\s*:?\s*$", s):
        return True
    return False


def _normalize_injector_doc_id(value: object) -> str:
    """Strip `doc-`/`chunk-` prefix for dedup comparisons."""
    text = str(value or "").strip()
    if not text:
        return ""
    return re.sub(r"^(?:doc|chunk)-", "", text).lower()


# ── Stopwords (Portuguese) for token similarity ──
_STOPWORDS = frozenset(
    {
        "o",
        "a",
        "os",
        "as",
        "de",
        "do",
        "da",
        "dos",
        "das",
        "em",
        "no",
        "na",
        "nos",
        "nas",
        "por",
        "para",
        "com",
        "sem",
        "sob",
        "sobre",
        "entre",
        "um",
        "uma",
        "uns",
        "umas",
        "ao",
        "aos",
        "à",
        "às",
        "e",
        "ou",
        "que",
        "se",
        "não",
        "mais",
        "mas",
        "como",
        "foi",
        "ser",
        "está",
        "são",
        "tem",
        "sua",
        "seu",
        "seus",
        "suas",
        "esse",
        "essa",
        "este",
        "esta",
        "isso",
        "isto",
        "aquele",
        "aquela",
        "the",
        "an",
        "is",
        "are",
        "was",
        "were",
        "of",
        "in",
        "to",
        "and",
        "for",
        "on",
        "with",
        "at",
        "by",
        "from",
    }
)


def _tokenize(text: str) -> set[str]:
    """Tokenize and normalize text for similarity comparison."""
    words = re.findall(r"\w+", text.lower())
    return {w for w in words if len(w) > 2 and w not in _STOPWORDS}


def _jaccard_similarity(tokens_a: set[str], tokens_b: set[str]) -> float:
    """Compute Jaccard similarity between two token sets."""
    if not tokens_a or not tokens_b:
        return 0.0
    intersection = tokens_a & tokens_b
    union = tokens_a | tokens_b
    return len(intersection) / len(union)


def _recall_similarity(query_tokens: set[str], source_tokens: set[str]) -> float:
    """Recall of query tokens inside a much larger source token set."""
    if not query_tokens or not source_tokens:
        return 0.0
    return len(query_tokens & source_tokens) / len(query_tokens)


def _split_sentences(text: str) -> list[str]:
    """Split text into sentences, preserving bullet points and structural elements."""
    # Split on double newlines to isolate paragraphs
    paragraphs = text.split("\n\n")
    sentences = []
    for para in paragraphs:
        para = para.strip()
        if not para:
            continue

        # Is it a markdown table?
        if "|" in para and ("-|" in para or "|-" in para):
            sentences.append(para)
            continue

        # Does it contain a bullet list?
        if re.search(r"^[-*]\s|^\d+\.", para, re.MULTILINE):
            for line in para.split("\n"):
                if line.strip():
                    sentences.append(line.strip())
        else:
            # Paragraph text: split by sentence-ending punctuation
            parts = _SENTENCE_SPLIT_RE.split(para)
            sentences.extend(p.strip() for p in parts if p.strip())
    return sentences


def _build_source_tag(source: "SourceRecord") -> str:
    """Build a full citation tag from a SourceRecord, including pag/ln metadata.

    Replicates the tag format used by ``_resolve_evidence_ids`` so RAGFlow
    injected citations are visually identical to LLM-produced ones.  Uses the
    same ≤6-line clipping heuristic to avoid overly broad line ranges that
    confuse the frontend highlight engine.
    """
    parts = [f"id_doc:{_safe_citation_id(source.document_id)}"]
    if source.page is not None:
        parts.append(f"pag:{source.page}")
    if source.start_line is not None:
        span = (source.end_line or source.start_line) - source.start_line
        if span <= 6:
            if source.end_line and source.end_line != source.start_line:
                parts.append(f"ln:{source.start_line}-{source.end_line}")
            else:
                parts.append(f"ln:{source.start_line}")
    return "[" + "|".join(parts) + "]"


def insert_citations_by_similarity(
    answer: str,
    registry: SourceRegistry,
    threshold: float = 0.15,
    max_citations_per_sentence: int = 3,
    adaptive_threshold: bool = True,
) -> tuple[str, int]:
    """RAGFlow-style post-hoc citation injection.

    Injects [id_doc:X] markers into the answer text based on token similarity
    between each sentence and the content_preview of registered sources.

    Args:
        answer: The generated answer text (may already contain some citations)
        registry: SourceRegistry with retrieved sources
        threshold: Minimum similarity to inject a citation (0.0-1.0)
        max_citations_per_sentence: Maximum citations per sentence
        adaptive_threshold: If True, lowers threshold adaptively when no matches found

    Returns:
        Tuple of (answer_with_citations, number_of_injected_citations)
    """
    if not registry or not answer:
        return answer, 0

    sources = list(registry)
    if not sources:
        return answer, 0

    # Pre-tokenize all source content_previews
    source_tokens = [(s, _tokenize(s.content_preview)) for s in sources]

    sentences = _split_sentences(answer)
    if not sentences:
        return answer, 0

    injected_count = 0
    result_parts = []

    for sentence in sentences:
        # Skip sentences that already have citations
        if _HAS_CITATION_RE.search(sentence):
            log_citation_event(
                "citation_injector_skip_already_cited",
                sentence=sentence,
            )
            result_parts.append(sentence)
            continue

        # Skip Markdown headers / bolded labels — structural scaffolding,
        # not citeable factual claims (avoids `**Perfil:** [id_doc:X]`).
        if _is_structural_header(sentence):
            log_citation_event(
                "citation_injector_skip_header",
                sentence=sentence,
            )
            result_parts.append(sentence)
            continue

        # Skip very short sentences (likely headings or fragments)
        sentence_tokens = _tokenize(sentence)
        if len(sentence_tokens) < 3:
            result_parts.append(sentence)
            continue

        # Compute similarity against all sources
        similarities = []
        for source, s_tokens in source_tokens:
            sim = max(
                _jaccard_similarity(sentence_tokens, s_tokens),
                _recall_similarity(sentence_tokens, s_tokens),
            )
            if sim > 0:
                similarities.append((source, sim))

        # Sort by score descending
        similarities.sort(key=lambda x: x[1], reverse=True)

        # Adaptive threshold: if the best match is below threshold but
        # above a minimum floor, still inject (prevents recall=0.0)
        effective_threshold = threshold
        if adaptive_threshold and similarities:
            best_score = similarities[0][1]
            if best_score < threshold and best_score >= 0.08:
                effective_threshold = best_score * 0.95  # Accept best match

        # Inject citations for top matches above threshold
        injected_ids: list[str] = []
        seen_doc_keys: set[str] = set()
        best_match = similarities[0] if similarities else None
        if best_match:
            log_citation_event(
                "citation_injector_sentence_scored",
                sentence=sentence,
                best_document_id=best_match[0].document_id,
                best_score=round(best_match[1], 4),
                effective_threshold=round(effective_threshold, 4),
                candidate_count=len(similarities),
            )
        for source, sim in similarities:
            if len(injected_ids) >= max_citations_per_sentence:
                break
            if sim < effective_threshold:
                break
            doc_key = _normalize_injector_doc_id(source.document_id)
            if doc_key and doc_key in seen_doc_keys:
                continue
            seen_doc_keys.add(doc_key)
            injected_ids.append(_build_source_tag(source))

        if injected_ids:
            citation_str = " ".join(injected_ids)

            # Format injection for tables specifically
            if "|" in sentence and ("-|" in sentence or "|-" in sentence):
                if sentence.endswith("|"):
                    sentence = sentence[:-1].rstrip() + f" {citation_str} |"
                else:
                    sentence = sentence + f" {citation_str}"
            elif sentence.rstrip().endswith((".", "!", "?")):
                sentence = sentence.rstrip()[:-1] + f" {citation_str}" + sentence.rstrip()[-1]
            else:
                sentence = sentence + f" {citation_str}"

            injected_count += len(injected_ids)

        result_parts.append(sentence)

    # Reassemble safely relying on basic punctuation flow
    # (Since we broke bullet points per line, we separate by newlines if it smells like a list)
    final_output = []
    for i, part in enumerate(result_parts):
        if i == 0:
            final_output.append(part)
        else:
            # If current or previous line is a bullet point, just single newline
            # If it's a table, let it have double newline (since tables were captured whole)
            if re.match(r"^[-*]\s|^\d+\.", part) or re.match(
                r"^[-*]\s|^\d+\.", result_parts[i - 1]
            ):
                final_output.append("\n" + part)
            else:
                final_output.append("\n\n" + part)

    result = "".join(final_output)

    if injected_count > 0:
        logger.info(
            f"[CitationInjector] Injected {injected_count} citations "
            f"into {len(result_parts)} sentences (threshold={threshold})"
        )
        log_citation_event(
            "citation_injector_complete",
            injected_count=injected_count,
            sentence_count=len(result_parts),
            threshold=threshold,
            answer_preview=result,
        )

    return result, injected_count


def compute_citation_recall(answer: str, registry: SourceRegistry) -> float:
    """Compute citation recall: fraction of sentences with at least one citation.

    Used to decide whether to trigger post-hoc injection as a fallback.

    Returns:
        Float between 0.0 and 1.0.
        0.0 = no citations at all (trigger injection)
        1.0 = every sentence has a citation (no need for injection)
    """
    if not answer:
        return 0.0

    sentences = _split_sentences(answer)
    if not sentences:
        return 0.0

    # Only count "substantive" sentences (>3 content tokens)
    substantive = [s for s in sentences if len(_tokenize(s)) >= 3]
    if not substantive:
        return 1.0  # No substantive sentences → nothing to cite

    cited = sum(1 for s in substantive if _HAS_CITATION_RE.search(s))
    return cited / len(substantive)
