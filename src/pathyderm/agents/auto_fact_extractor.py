"""
[Slice 37] Auto-Fact Extractor — restored from legacy_v1:5995-6049.

"Latent Intelligence" pattern: O(n) string scan of `tool_results_list`
that promotes to `discovered_facts` the lines that intersect with terms of the query.
Zero LLM cost.

## Why this is critical

Without this pattern, `discovered_facts` is only populated when LLM calls
`record_findings` or when L2 Merge processes a `spawn_worker`. Small
models (0.5B-2B) often forget to call record_findings even
when the tool result contains the answer — result: scratchpad shows
"None yet" and OverflowGuard discards the tool result before the
next turn, losing the information.

In trace 9d471f10, iter 3's `read_document` returned 12072 chars including
"Maj. J. EXAMPLE, Reg. 00000-0." With AutoFact active,
this line would have been promoted to `discovered_facts` immediately,
surviving the compaction. The agent would have seen the fact via L2 Merge in scratchpad
in iter 4 and submitted the right answer.

## Heuristics

1. Extracts tokens ≥3 chars from the query (NFKD normalization).
2. For each tool result (except submit_answer/manage_todos/list_documents):
   - Split into lines.
   - Skip short lines (<15) or long lines (>300 — probably paragraphs).
   - Skip structural lines ([ln:1], `<!--`, Quick Map, ---, headers).
   - Match: ≥2 tokens of the query present on the line.
3. Attaches the closest [EX] tag when the line does not have one.
4. Cap of 5 new facts per iteration (avoids inflating the scratchpad).
"""

import logging
import re
import unicodedata

agent_logger = logging.getLogger("PathRAG_Agent")


# Universal structural prefixes of the system (not domain specific).
# Domain-specific institutional letterhead prefixes were removed —
# they are not universal across datasets, so they cannot be listed exhaustively.
# Noisy lines of domain are naturally filtered by the heuristic of
# overlap ≥2 tokens of the Query (institutional headers rarely match
# specific terms of the question).
_SKIP_LINE_PREFIXES = ("[ln:1]", "<!--", "---")
_SKIP_TOOL_NAMES = {"submit_answer", "manage_todos", "list_documents"}


def extract_auto_facts_from_tool_results(
    tool_results_list: list,
    query: str,
    memory,
) -> int:
    """Scan tool_results_list and promotes relevant lines for memory.scratchpad.discovered_facts.

    Returns number of new facts added.
    """
    if not tool_results_list:
        return 0

    q_words = {
        w.lower()
        for w in re.findall(r"\w{3,}", unicodedata.normalize("NFKD", query or ""))
        if len(w) >= 3
    }
    if not q_words:
        return 0

    existing_facts = set(f[:60] for f in memory.scratchpad.get("discovered_facts", []))
    new_facts: list[str] = []

    for tr in tool_results_list:
        if not isinstance(tr, dict) or tr.get("role") != "tool":
            continue
        t_name = tr.get("name", "")
        if t_name in _SKIP_TOOL_NAMES:
            continue
        t_content = str(tr.get("content", ""))

        for line in t_content.split("\n"):
            line_clean = line.strip()
            if len(line_clean) < 15 or len(line_clean) > 300:
                continue
            if line_clean.startswith(_SKIP_LINE_PREFIXES):
                continue
            line_lower = unicodedata.normalize("NFKD", line_clean).lower()
            line_words = set(re.findall(r"\w{3,}", line_lower))
            overlap = len(q_words & line_words)
            if overlap >= 2 and line_clean[:60] not in existing_facts:
                # Extract evidence tag if present in the line
                etag_match = re.search(r"\[E(\d+)\]", line_clean)
                fact = line_clean[:200]
                if not etag_match:
                    # Try to find the nearest [EX] context before this line
                    prefix = t_content[: t_content.find(line_clean) + 1]
                    eid_ctx = re.findall(r"\[E\d+\]", prefix)
                    if eid_ctx:
                        fact = f"{fact} {eid_ctx[-1]}"
                new_facts.append(fact)
                existing_facts.add(line_clean[:60])
                if len(new_facts) >= 5:
                    break
        if len(new_facts) >= 5:
            break

    if new_facts:
        memory.scratchpad.setdefault("discovered_facts", []).extend(new_facts)
        agent_logger.info(
            f"[AutoFact] Extracted {len(new_facts)} facts from tool results: "
            f"{[f[:60] for f in new_facts]}"
        )

    return len(new_facts)
