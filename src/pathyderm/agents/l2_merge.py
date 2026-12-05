"""
[Slice 15] L2 Scratchpad Merge — Extracted from agent_engine.py (Strangler Fig)

Replaces the old L2 (LLM-based scratchpad distill) with a deterministic merge
of the worker summaries produced by spawn_worker. Executed at the beginning of each
iteration (iteration > 1) before the main LLM call.

Responsible for:
- Detect worker summaries in recent turn messages
- Extract facts (lists, quotations [E.], sentences with [id_doc...]) without LLM
- Deduplicate and maintain window of 100 facts in memory.scratchpad["discovered_facts"]
- Issue NDJSON thinking steps (tool_use/tool_finish) to Agent Trace
- Log audit events via citation_logging
"""

import json
import logging
import re
import uuid
from collections.abc import AsyncGenerator
from typing import Any

from pathyderm.generation.citations.citation_logging import log_citation_event

agent_logger = logging.getLogger("PathRAG_Agent")


async def execute_l2_merge(
    iteration: int,
    messages: list,
    last_turn_idx: int,
    memory: Any,
    prof_start,
    prof_end,
) -> AsyncGenerator[str, None]:
    """L2 Scratchpad deterministic Merge (without LLM).

    Yields NDJSON thinking steps when there are worker summaries to process.
    Mutates memory.scratchpad (discovered_facts, current_state) in-place.
    """
    if iteration <= 1:
        return

    recent_msgs = messages[last_turn_idx:] if last_turn_idx < len(messages) else messages[-4:]

    had_tool_results = any((isinstance(m, dict) and m.get("role") == "tool") for m in recent_msgs)

    should_update_l2 = iteration >= 2 or len(memory.scratchpad.get("discovered_facts", [])) >= 8

    if had_tool_results and should_update_l2:
        worker_summaries = []
        for m in recent_msgs:
            if isinstance(m, dict) and m.get("role") == "tool":
                content = str(m.get("content", ""))
                if (
                    m.get("name") == "spawn_worker"
                    or "📋 RESUMO" in content
                    or "📌 FATOS" in content
                    or "FALHA" in content
                    or "FAILURE" in content
                ):
                    if "--- RESULTADO DO DOCUMENTO" in content:
                        # MAP-REDUCE: split mega string to prevent massive truncation
                        parts = content.split("--- RESULTADO DO DOCUMENTO")
                        for p in parts:
                            if len(p.strip()) > 10:
                                worker_summaries.append(p.strip())
                    else:
                        worker_summaries.append(content[:4000])

        if not worker_summaries:
            memory.scratchpad["current_state"] = f"Turn {iteration}."
            return

        log_citation_event(
            "worker_summary_merge_start",
            iteration=iteration,
            summary_count=len(worker_summaries),
            summaries=worker_summaries,
        )
        _sp_l2 = prof_start(
            "Merge Worker Summaries (L2)",
            "Orchestrator",
            "worker_summary_merge",
            f"iteration {iteration}",
        )

        _merge_id = f"l2_merge_{uuid.uuid4().hex[:6]}"
        yield (
            json.dumps(
                {
                    "type": "thinking",
                    "step": {
                        "id": _merge_id,
                        "type": "tool_use",
                        "title": "↳ System: Extracting Relevant Facts (L2)",
                        "tool": "merge_worker_summaries",
                        "input": {
                            "worker_summaries_detected": len(worker_summaries),
                            "contents": worker_summaries,
                        },
                        "status": "in_progress",
                        "items": [],
                    },
                },
                ensure_ascii=False,
            )
            + "\n"
        )

        new_facts: list[str] = []

        for summary in worker_summaries:
            # Skip worker failure messages — not facts
            _summary_lower = summary.lower()
            if any(
                sig in _summary_lower
                for sig in (
                    "worker_falhou",
                    "falha:",
                    "resultado insuficiente",
                    "nenhuma conclusão",
                    "erro ao",
                    "não encontrado",
                    "falhou:",
                    "failure:",
                    "insufficient result",
                    "no conclusion",
                    "error reading",
                    "error calling",
                    "error executing",
                    "not found",
                    "failed:",
                )
            ):
                agent_logger.info(
                    f"[SHM L2] Worker failure message skipped (not a fact): {summary[:100]}"
                )
                continue

            # Numerical lists (1.) or with markers (-, *, •)
            facts = re.findall(r"^\s*(?:[-*•]|\d+\.)\s*(.+)", summary, re.MULTILINE)
            if not facts:
                facts = [
                    line.strip()
                    for line in summary.split("\n")
                    if "[e" in line.lower() or "[id_doc" in line.lower()
                ]
            if not facts and len(summary.strip()) > 0:
                # Fallback: sentences with quotation [E.] or [id_doc...]
                sentences = [
                    s.strip() for s in summary.replace("\n", " ").split(". ") if len(s.strip()) > 10
                ]
                facts = [f"{s}." for s in sentences[:5] if "[E" in s or "[id_doc" in s]

            new_facts.extend(facts[:10])  # Max 10 per summary

            for f in new_facts:
                if f not in memory.scratchpad.get("discovered_facts", []):
                    memory.scratchpad["discovered_facts"].append(f.strip())

            # 100-fact Window (Map-Reduce Massive)
            if len(memory.scratchpad["discovered_facts"]) > 100:
                memory.scratchpad["discovered_facts"] = memory.scratchpad["discovered_facts"][-100:]

            memory.scratchpad["current_state"] = (
                f"Turn {iteration}: {len(worker_summaries)} worker summaries processed, "
                f"{len(new_facts)} new facts extracted."
            )

        prof_end(
            _sp_l2,
            f"facts={len(memory.scratchpad.get('discovered_facts', []))} | extr: {json.dumps(new_facts, ensure_ascii=False)[:300] if new_facts else '0'}",
        )
        log_citation_event(
            "worker_summary_merge_complete",
            iteration=iteration,
            summary_count=len(worker_summaries),
            extracted_facts=new_facts,
            total_facts=len(memory.scratchpad.get("discovered_facts", [])),
            tracked_valid_ids=memory.scratchpad.get("valid_document_ids", []),
        )

        yield (
            json.dumps(
                {
                    "type": "thinking",
                    "step": {
                        "id": _merge_id,
                        "type": "tool_finish",
                        "status": "completed",
                        "input": {
                            "worker_summaries_detected": len(worker_summaries),
                            "contents": worker_summaries,
                        },
                        "output": {
                            "novos_fatos_extraidos": len(new_facts),
                            "fatos_detalhados": new_facts,
                            "total_fatos_lembrados": len(
                                memory.scratchpad.get("discovered_facts", [])
                            ),
                        },
                        "items": [],
                    },
                },
                ensure_ascii=False,
            )
            + "\n"
        )
    elif had_tool_results and not should_update_l2:
        agent_logger.debug(
            f"[SHM L2] Iteration {iteration}: L2 disabled (iteration < 2 and scratchpad not saturated). "
            f"Current facts: {len(memory.scratchpad.get('discovered_facts', []))}"
        )
    else:
        agent_logger.debug(
            f"[SHM L2] Iteration {iteration}: No tool results, skipping Scratchpad update."
        )
