"""
[Slice 28] Claim Matching Helpers — Extracted from citation_validator.py (Strangler Fig)

Pure Helpers for Semantic Clam Scoring Against Candidate Text and
line spans detection. No status, no I/O — only regex + set ops.

Exports:
    _SEMANTIC_STOPWORDS (pt-BR + en core stopwords)
    IDDOC_FULL_TAG_REGEX (root re-export for use in helpers)
    _normalize_text_for_match — NFKD + lowercase
    _semantic_tokenize        — words longer than two characters, excluding stop words
    _recall_similarity        — |A∩B| / |A|
    _extract_claim_parts      — "label: value" → (label, value, line)
    _delive_cue_tokens — label tokens, fallback to top-3 value
    _extract_exact_entities — dates, emails, currencies (regex)
    _claim_match_score — weighted combination (cue/label/value/full/entity)
    _extract_numbered_lines   — "[ln:N] texto" → [(N, texto), ...]
    _extract_line_range_from_tag — "|ln:A-B" → (A, B)
    _ranges_overlap           — AABB intersection
    _find_best_line_span_for_claim — slider window → best score
    _extract_page_from_tag    — "|pag:N" → N
"""

import re
import unicodedata

# ── Citation Regexes (shared) ────────────────────────────────────────────
# Matches [id_doc:X], [id_doc:X|pag:Y], [id_doc:X|pag:Y|ln:Z] — captures the id.
IDDOC_CITATION_REGEX = re.compile(
    r"\[id_doc:\s*([a-zA-Z0-9_.:\-]+)(?:\|[^\]]+)?\]",
    re.IGNORECASE,
)

# Full tag capture (preserving pag/ln suffixes). Used to remove tags from text.
IDDOC_FULL_TAG_REGEX = re.compile(
    r"\[id_doc:\s*[a-zA-Z0-9_.:\-]+(?:\|[^\]]+)?\]",
    re.IGNORECASE,
)


_SEMANTIC_STOPWORDS = frozenset(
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


def _normalize_text_for_match(text: str) -> str:
    text = unicodedata.normalize("NFKD", text or "")
    text = "".join(ch for ch in text if not unicodedata.combining(ch))
    return text.lower()


def _semantic_tokenize(text: str) -> set[str]:
    text = IDDOC_FULL_TAG_REGEX.sub(" ", text)
    text = re.sub(r"[*_`#>|]+", " ", text)
    text = _normalize_text_for_match(text)
    words = re.findall(r"\w+", text)
    return {w for w in words if len(w) > 2 and w not in _SEMANTIC_STOPWORDS}


def _recall_similarity(tokens_a: set[str], tokens_b: set[str]) -> float:
    if not tokens_a or not tokens_b:
        return 0.0
    inter = tokens_a & tokens_b
    return len(inter) / max(len(tokens_a), 1)


def _extract_claim_parts(raw_line: str) -> tuple[str, str, str]:
    line = IDDOC_FULL_TAG_REGEX.sub("", raw_line).strip()
    line = re.sub(r"^\s*(?:[-*•]|\d+\.)\s*", "", line)
    line = re.sub(r"\s+", " ", line).strip()

    m = re.match(r"(?:\*\*([^*]+)\*\*|([^:]+))\s*:\s*(.+)", line)
    if m:
        label = (m.group(1) or m.group(2) or "").strip()
        value = (m.group(3) or "").strip()
        return label, value, line
    return "", line, line


def _derive_cue_tokens(label: str, value: str) -> set[str]:
    """Cue tokens from label; fallback to top-3 value tokens when label is empty."""
    cues = set(_semantic_tokenize(label))
    if not cues:
        cues.update(list(_semantic_tokenize(value))[:3])
    return cues


_PROPER_NOUN_PHRASE_RE = re.compile(
    r"\b[A-ZÁÉÍÓÚÂÊÔÃÕÇ][\wÁÉÍÓÚÂÊÔÃÕÇáéíóúâêôãõç]+"
    r"(?:\s+(?:de|da|do|das|dos|à|e)\s+[A-ZÁÉÍÓÚÂÊÔÃÕÇa-záéíóúâêôãõç][\wÁÉÍÓÚÂÊÔÃÕÇáéíóúâêôãõç]+"
    r"|\s+[A-ZÁÉÍÓÚÂÊÔÃÕÇ][\wÁÉÍÓÚÂÊÔÃÕÇáéíóúâêôãõç]+)+"
)
_PARENS_ABBREV_RE = re.compile(r"\(([A-ZÁÉÍÓÚÂÊÔÃÕÇ]{3,})\)")


def _extract_exact_entities(text: str) -> set[str]:
    norm = _normalize_text_for_match(text)
    entities = set()
    patterns = [
        r"\b\d{2}\.\d{2}\.\d{4}\b",  # Date (DD.MM.YYYY)
        r"\b\d{1,2}/\d{1,2}/\d{4}\b",  # Date (DD/MM/YYYY)
        r"\b\d{1,2}\s+de\s+[a-z]+\s+de\s+\d{4}\b",  # Date (Extended pt-br / es)
        r"[a-z0-9._%+-]+@[a-z0-9.-]+\.[a-z]{2,}",  # Email
        r"(?:r\$|us\$|\$|€|£)\s*[\d\.,]+",  # Universal Currency
    ]
    for pattern in patterns:
        for match in re.findall(pattern, norm, flags=re.IGNORECASE):
            entities.add(match.strip())

    if not text:
        return entities
    cleaned = re.sub(r"\*+", "", text)
    for abbr in _PARENS_ABBREV_RE.findall(cleaned):
        entities.add(abbr.lower())
    _connectors = {"de", "da", "do", "das", "dos", "à", "e"}
    for m in _PROPER_NOUN_PHRASE_RE.finditer(cleaned):
        phrase = m.group(0).strip()
        if len(phrase) < 9:
            continue
        norm_phrase = phrase.lower()
        tokens = norm_phrase.split()
        if all(t in _connectors for t in tokens):
            continue
        entities.add(norm_phrase)
    return entities


def _claim_match_score(
    label: str, value: str, full_text: str, candidate_text: str
) -> tuple[float, dict]:
    candidate_tokens = _semantic_tokenize(candidate_text)
    label_tokens = _semantic_tokenize(label)
    value_tokens = _semantic_tokenize(value)
    full_tokens = _semantic_tokenize(full_text)
    cue_tokens = _derive_cue_tokens(label, value)
    candidate_norm = _normalize_text_for_match(candidate_text)
    entities = _extract_exact_entities(value or full_text)

    cue_score = len(cue_tokens & candidate_tokens) / max(len(cue_tokens), 1)
    label_score = _recall_similarity(label_tokens, candidate_tokens)
    value_score = _recall_similarity(value_tokens, candidate_tokens)
    full_score = _recall_similarity(full_tokens, candidate_tokens)
    entity_hits = sum(1 for ent in entities if ent and ent in candidate_norm)
    entity_score = entity_hits / max(len(entities), 1) if entities else 0.0

    total = (
        0.10 * cue_score
        + 0.05 * label_score
        + 0.50 * value_score
        + 0.05 * full_score
        + 0.30 * entity_score
    )
    return total, {
        "cue_score": round(cue_score, 3),
        "label_score": round(label_score, 3),
        "value_score": round(value_score, 3),
        "full_score": round(full_score, 3),
        "entity_score": round(entity_score, 3),
    }


def _extract_numbered_lines(candidate_text: str) -> list[tuple[int, str]]:
    numbered = []
    for line in str(candidate_text or "").splitlines():
        m = re.match(r"\[ln:(\d+)\]\s*(.*)", line.strip())
        if m:
            numbered.append((int(m.group(1)), m.group(2).strip()))
    return numbered


def _extract_line_range_from_tag(tag: str) -> tuple[int | None, int | None]:
    m = re.search(r"\|ln:(\d+)(?:-(\d+))?", tag)
    if not m:
        return None, None
    start = int(m.group(1))
    end = int(m.group(2)) if m.group(2) else start
    return start, end


def _ranges_overlap(
    start_a: int | None, end_a: int | None, start_b: int | None, end_b: int | None
) -> bool:
    if None in {start_a, end_a, start_b, end_b}:
        return False
    return max(start_a, start_b) <= min(end_a, end_b)


def _find_best_line_span_for_claim(
    label: str, value: str, full_text: str, source_text: str
) -> tuple[int | None, int | None, float]:
    """Search for the best `[ln:N]` line window on `source_text` that maximizes clay match score.

    Note: Signature receives `source_text` already resolved (before legacy received `src: dict` and
    called `_get_source_text(src)` internally). The only local caller now makes the resolution
    once and pass the string — keeps the module free from source representation.
    """
    numbered = _extract_numbered_lines(source_text)
    if not numbered:
        return None, None, 0.0

    best: tuple[int | None, int | None, float] = (None, None, 0.0)
    entities = _extract_exact_entities(value or full_text)
    max_window = 4 if "|" in full_text else 3
    if len(entities) >= 2:
        max_window = max(max_window, 7)
    elif len(entities) == 1:
        max_window = max(max_window, 5)
    for window_size in range(1, max_window + 1):
        for idx in range(0, len(numbered) - window_size + 1):
            window = numbered[idx : idx + window_size]
            start_line = window[0][0]
            end_line = window[-1][0]
            window_text = " ".join(text for _, text in window if text)
            score, _ = _claim_match_score(label, value, full_text, window_text)
            if score > best[2]:
                best = (start_line, end_line, score)
    return best


def _extract_page_from_tag(tag: str) -> int | None:
    m = re.search(r"\|pag:(\d+)", tag)
    return int(m.group(1)) if m else None
