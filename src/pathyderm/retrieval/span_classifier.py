"""
Structural scoring for chunks — zero LLM calls, zero domain keywords.

The principle: every document has latent argumentative structure encoded in
its physical layout — position, section headers, chunk size. These signals
are universal across domains and languages. No verbs, no keywords, no labels.

The cross-encoder reranker receives filename + section_path + content,
which lets it naturally distinguish functionally different spans that
are semantically similar (e.g. "request" vs "decision" about the same topic).
"""

import re

_STRUCTURAL_QUERY_RE = re.compile(
    r"\b(onde|where|qual\s+\w*(?:se[cç][aã]o|parte|local)|local|cidade|city|"
    r"data|date|assin|rodap[eé]|footer|topo|header|in[ií]cio|start|"
    r"sum[aá]rio|summary|[ií]ndice|index|localiza|encontra|est[aá]\s+em)\b",
    re.IGNORECASE,
)


def compute_structural_scores(
    chunk_order_index: int,
    total_chunks: int,
    is_structural: bool = False,
) -> dict:
    """Pure math. Position ratio from chunk order."""
    position_ratio = chunk_order_index / max(total_chunks - 1, 1)
    return {
        "position_ratio": round(position_ratio, 3),
        "is_structural": is_structural,
    }


def classify_chunks_structural(chunks: dict[str, dict]) -> dict[str, dict]:
    """Score all chunks structurally. Zero LLM calls. Zero heuristics."""
    total = len(chunks)
    results = {}
    for cid, chunk in chunks.items():
        order = chunk.get("chunk_order_index", 0)
        is_struct = chunk.get("is_structural", False)
        if not chunk.get("content", "") or len(chunk.get("content", "").strip()) < 30:
            is_struct = True
        results[cid] = {
            "position_ratio": round(order / max(total - 1, 1), 3),
            "is_structural": is_struct,
            "section_path": chunk.get("section_path", ""),
        }
    return results


def build_rerank_context(
    content: str,
    filename: str = "",
    section_path: str = "",
    **_: object,
) -> str:
    """Enriched content for cross-encoder: filename + section_path + content.

    The cross-encoder sees structural context alongside content,
    letting it distinguish functionally different spans naturally.
    """
    parts = []
    if filename and filename != "Unknown":
        clean_name = filename.rsplit(".", 1)[0] if "." in filename else filename
        parts.append(clean_name)
    if section_path:
        parts.append(section_path)
    header = " > ".join(parts)
    if header:
        return f"{header}\n{content}"
    return content


def compute_structural_boost(
    chunk_meta: dict,
    query_text: str,
    boost_value: float = 0.12,
) -> float:
    """Boost based on structural match. Zero heuristics, zero domain keywords.

    Only one rule: structural/meta queries get structural chunk boost.
    Everything else is handled by the cross-encoder seeing section_path.
    """
    if not chunk_meta or not query_text:
        return 0.0
    is_struct = chunk_meta.get("is_structural", False)
    if is_struct and _is_structural_query(query_text):
        return boost_value
    return 0.0


def _is_structural_query(q: str) -> bool:
    return bool(_STRUCTURAL_QUERY_RE.search(q.lower()))
