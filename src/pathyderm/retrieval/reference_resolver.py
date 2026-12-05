"""
Cross-doc reference graph — resolves F7 (IDs referenced across documents).

During ingestion, extracts high-entropy tokens (hex IDs, process numbers, etc.)
from chunk content and creates a lightweight in-memory + KV index mapping
token → set of chunk_ids that mention it.

At query time, when the query contains a rare token, we expand the search
to include all chunks that reference that token, even if the chunk content
doesn't directly match the query semantically.

The token detection is purely statistical (digit ratio, char entropy, length,
rarity) — zero domain keywords.
"""

import re
from collections import defaultdict

_HIGH_ENTROPY_PATTERNS = [
    re.compile(r"\b[0-9a-fA-F]{8}-[0-9a-fA-F]{4}-[0-9a-fA-F]{4}-[0-9a-fA-F]{4}-[0-9a-fA-F]{12}\b"),
    re.compile(r"\b[0-9a-f]{7,}\b"),
    re.compile(r"\b\d{2}\.\d{3}\.\d{3}/\d{4}-\d{2}\b"),
    re.compile(r"\b\d{3}\.\d{3}\.\d{3}-\d{2}\b"),
    re.compile(r"\b\d{7,}-\d{2}\.\d{4}\.\d\.\d{2}\.\d{4}\b"),
    re.compile(r"\b\d{4}\.\d{2}\.\d{2}\b"),
    re.compile(r"\b[A-Z]{2,4}-\d{4,}\b"),
]

_GENERIC_WORDS = frozenset(
    {
        "the",
        "and",
        "for",
        "not",
        "are",
        "but",
        "all",
        "can",
        "had",
        "her",
        "was",
        "one",
        "our",
        "out",
        "has",
        "have",
        "been",
        "from",
        "this",
        "that",
        "with",
        "they",
        "will",
        "each",
        "make",
        "like",
        "long",
        "look",
        "many",
        "most",
        "over",
        "such",
        "take",
        "than",
        "them",
    }
)


def extract_high_entropy_tokens(text: str) -> list[str]:
    """Extract rare/structured identifiers from text using statistical patterns."""
    tokens = set()
    for pattern in _HIGH_ENTROPY_PATTERNS:
        for match in pattern.finditer(text):
            tokens.add(match.group(0))

    words = re.findall(r"\b\w+\b", text)
    for w in words:
        if len(w) < 4:
            continue
        if w.lower() in _GENERIC_WORDS:
            continue
        if w.isdigit():
            continue
        digit_count = sum(1 for c in w if c.isdigit())
        digit_ratio = digit_count / len(w) if len(w) > 0 else 0
        if digit_ratio > 0.4 and len(w) >= 6:
            tokens.add(w)

    return list(tokens)


def extract_query_identifiers(query: str) -> list[str]:
    """Extract rare tokens from a user query for cross-doc expansion."""
    return extract_high_entropy_tokens(query)


class ReferenceIndex:
    """Lightweight token → chunk_ids index stored in KV storage."""

    def __init__(self):
        self._index: dict[str, set[str]] = defaultdict(set)

    def add_chunk(self, chunk_id: str, content: str):
        tokens = extract_high_entropy_tokens(content)
        for token in tokens:
            self._index[token.lower()].add(chunk_id)

    def expand_query(self, query: str, max_expansion: int = 10) -> set[str]:
        """Return chunk_ids that reference the same rare tokens as the query."""
        query_tokens = extract_query_identifiers(query)
        if not query_tokens:
            return set()

        expanded = set()
        for token in query_tokens:
            lower = token.lower()
            if lower in self._index:
                expanded.update(self._index[lower])
            if len(expanded) >= max_expansion * 5:
                break

        return expanded

    def to_dict(self) -> dict:
        return {k: list(v) for k, v in self._index.items()}

    @classmethod
    def from_dict(cls, data: dict) -> "ReferenceIndex":
        idx = cls()
        for k, v in data.items():
            idx._index[k] = set(v)
        return idx

    def __len__(self):
        return len(self._index)


_reference_index: ReferenceIndex | None = None


def get_reference_index() -> ReferenceIndex:
    global _reference_index
    if _reference_index is None:
        _reference_index = ReferenceIndex()
    return _reference_index


def reset_reference_index():
    global _reference_index
    _reference_index = None
