"""
[Post-Slice 35] Agent Trace Recorder – restores lost persistence in refactoring.

Context: the legacy (legacy_v1/query/agent_engine.py:7265-7447) used a wrapper
`agent_query_stream` that intercepted each NDJSON chunk, enriched with timing
and tokens, accumulated in `execution_trace`, and finally inserted a `AgentTrace`
in the bank (in separate thread). Slices extracted the loop but this wrapper
trace was NOT migrated — result: table `agent_traces` was empty.

This module restores behavior as enveloping layer over
`agent_query_stream` — the caller (stream.py) involves the original stream:

    async for chunk in record_agent_trace(
        agent_query_stream(...),
        thread_uuid=..., model_name=..., query=...,
    ):
        yield chunk

Persistence happens in background thread (does not block the final yield to
user). If save fails, loga warning only — never propagates.
"""

import json
import logging
import threading
import time
from collections.abc import AsyncGenerator

logger = logging.getLogger("PathRAG_Agent")


def _get_lgit_commit() -> str | None:
    """Read the .git_llm HEAD commit (if any) for trace traceability."""
    try:
        import subprocess

        from pathyderm.lib.paths import PROJECT_ROOT as project_root

        git_dir = project_root / ".git_llm"
        if not git_dir.exists():
            return None
        res = subprocess.run(
            [
                "git",
                f"--git-dir={git_dir}",
                f"--work-tree={project_root}",
                "rev-parse",
                "HEAD",
            ],
            capture_output=True,
            text=True,
            check=True,
            cwd=str(project_root),
            timeout=2.0,
        )
        return res.stdout.strip()
    except Exception as _e:
        logger.debug(f"[_get_lgit_commit] Falha ao ler .git_llm: {_e}")
        return None


def _build_token_summary_entry(
    total_prompt: int,
    total_completion: int,
    llm_calls: int,
    total_duration_ms: int,
) -> dict:
    """Builds the abstract entry (seq=0) that goes to the top of the execution_trace."""
    total = total_prompt + total_completion
    return {
        "seq": 0,
        "type": "token_summary",
        "step_type": "summary",
        "title": (
            f"Total: {total} tokens "
            f"(in:{total_prompt} out:{total_completion}) "
            f"em {llm_calls} chamada(s) LLM"
        ),
        "tokens_prompt": total_prompt,
        "tokens_completion": total_completion,
        "tokens_total": total,
        "llm_calls": llm_calls,
        "elapsed_since_start_ms": 0,
        "step_duration_ms": 0,
        "duration_ms": total_duration_ms,
    }


def _save_trace_to_db(
    thread_uuid: str,
    model_name: str,
    query: str,
    execution_trace: list,
    final_answer: str,
    total_duration_ms: int,
) -> None:
    """Insert no AgentTrace + prune lazy de traces antigos. Best-effort."""
    try:
        from pathyderm.db.orm import AgentTrace, SessionLocal, prune_agent_traces

        commit_id = _get_lgit_commit()
        with SessionLocal() as db:
            new_trace = AgentTrace(
                thread_uuid=thread_uuid,
                model=model_name,
                input_question=query,
                final_answer=final_answer,
                execution_trace=execution_trace,
                total_duration_ms=total_duration_ms,
                llm_commit_id=commit_id,
            )
            db.add(new_trace)
            db.commit()
            # GC: Keep only last 100 threads per user
            prune_agent_traces(db, thread_uuid=thread_uuid, keep_last_n_threads=100)
    except Exception as e:
        logger.warning(f"[AgentTrace] Failed to save trace for {thread_uuid}: {e}")


def _enrich_chunk(
    chunk_str: str, seq: int, wall_start: float, last_step_time: float
) -> tuple[dict | None, float, str]:
    """Parseia 1 chunk NDJSON and returns (enriched_dict, new_last_step_time, final_answer_delta).

    Returns (None, last_step_time, '') if chunk cannot be parsed.
    """
    try:
        chunk_str = chunk_str.strip()
        if not chunk_str:
            return None, last_step_time, ""

        event = json.loads(chunk_str)
        e_type = event.get("type")
        step = event.get("step", {})
        now = time.time()
        step_elapsed_ms = int((now - last_step_time) * 1000)

        enriched = {
            "seq": seq,
            "type": e_type,
            "elapsed_since_start_ms": int((now - wall_start) * 1000),
            "step_duration_ms": step_elapsed_ms,
        }

        # Step metadata Timing/tokens
        metadata = step.get("metadata", {})
        if metadata.get("duration_s") is not None:
            enriched["duration_ms"] = int(metadata["duration_s"] * 1000)
        if metadata.get("tokens_prompt") is not None:
            enriched["tokens_prompt"] = metadata["tokens_prompt"]
        if metadata.get("tokens_completion") is not None:
            enriched["tokens_completion"] = metadata["tokens_completion"]

        # Identification
        if step.get("id"):
            enriched["step_id"] = step["id"]
        if step.get("type"):
            enriched["step_type"] = step["type"]
        if step.get("title"):
            enriched["title"] = step["title"]
        if step.get("tool"):
            enriched["tool"] = step["tool"]
        if metadata.get("model"):
            enriched["model"] = metadata["model"]
        if metadata.get("iteration"):
            enriched["iteration"] = metadata["iteration"]

        # Event data. Output captured up to 16k chars (increased 2000) —
        # for small models each line of tool result may contain the answer;
        # Truncar in 2k loses the evidence. DB handles it via JSONB TOAST.
        if step.get("input"):
            enriched["input"] = step["input"]
        if step.get("output"):
            enriched["output"] = str(step["output"])[:16000]
        if step.get("items"):
            enriched["items"] = step["items"]
        # reasoning_content LLM (models with separate thinking block, e.g. DeepSeek-R1)
        if step.get("reasoning"):
            enriched["reasoning"] = str(step["reasoning"])[:16000]

        # Meta data block
        if e_type == "meta":
            meta_data = event.get("data", {})
            enriched["iterations"] = meta_data.get("iterations")
            enriched["confidence"] = meta_data.get("confidence")
            enriched["llm_model"] = meta_data.get("llm_model")
            profiler = meta_data.get("profiler", {})
            if profiler.get("total_elapsed_s"):
                enriched["total_elapsed_s"] = profiler["total_elapsed_s"]

        # Incremental capture of final_answer via tokens/citation_fix
        final_delta = ""
        if e_type == "token":
            content = event.get("content", "")
            final_delta = content
            enriched["content_len"] = len(content)
        elif e_type == "citation_fix":
            text_content = event.get("text", "")
            enriched["corrected_len"] = len(text_content)
            # For citation_fix: the text is the full final_answer, not delta;
            # the caller replaces instead of concatenate.

        return enriched, now, final_delta
    except Exception:
        return None, last_step_time, ""


async def record_agent_trace(
    stream: AsyncGenerator[str, None],
    thread_uuid: str,
    model_name: str,
    query: str,
) -> AsyncGenerator[str, None]:
    """It involves `stream` (agent_query_stream) and records trace in the bank at the end.

    Pass each original chunk without modifying. In the end, shoot thread
    background for INSERT in `agent_traces`. Persistence failures are logged in
    But they never interrupt the end yield to the user.
    """
    execution_trace: list = []
    final_answer = ""
    _has_citation_fix = False  # After citation_fix, tokens are duplicates
    wall_start = time.time()
    last_step_time = wall_start
    seq = 0
    total_tokens_prompt = 0
    total_tokens_completion = 0
    llm_call_count = 0

    try:
        async for chunk in stream:
            yield chunk
            seq += 1
            enriched, last_step_time, final_delta = _enrich_chunk(
                chunk, seq, wall_start, last_step_time
            )
            if enriched is None:
                continue
            execution_trace.append(enriched)

            # Acumula tokens por chamada LLM (loop principal + workers).
            if enriched.get("step_type") == "llm_call":
                _p = enriched.get("tokens_prompt") or 0
                _c = enriched.get("tokens_completion") or 0
                if _p or _c:
                    total_tokens_prompt += _p
                    total_tokens_completion += _c
                    llm_call_count += 1

            # Final_answer update:
            # - citation_fix → replaces (is full re-written version)
            # - token (ANTES de citation_fix) → concat delta
            # - token (APOS citation_fix) → ignore (already definitive text)
            if enriched.get("type") == "citation_fix":
                try:
                    event = json.loads(chunk.strip())
                    cf_text = event.get("text", "")
                    if cf_text:
                        final_answer = cf_text
                        _has_citation_fix = True
                except Exception:
                    pass
            elif enriched.get("type") == "token" and not _has_citation_fix:
                final_answer += final_delta

        # Send the final summary to the stream — UI live gets the total at the end.
        total_duration_ms_now = int((time.time() - wall_start) * 1000)
        try:
            yield (
                json.dumps(
                    {
                        "type": "token_summary",
                        "data": {
                            "tokens_prompt": total_tokens_prompt,
                            "tokens_completion": total_tokens_completion,
                            "tokens_total": total_tokens_prompt + total_tokens_completion,
                            "llm_calls": llm_call_count,
                            "total_duration_ms": total_duration_ms_now,
                        },
                    },
                    ensure_ascii=False,
                )
                + "\n"
            )
        except Exception as _e:
            logger.debug(f"[AgentTrace] yield token_summary falhou: {_e}")
    finally:
        total_duration_ms = int((time.time() - wall_start) * 1000)
        # Prep the summary at the top of the trace persisted — seq=0 ensures that
        # Who orders by seq sees first the total count of tokens.
        summary_entry = _build_token_summary_entry(
            total_tokens_prompt,
            total_tokens_completion,
            llm_call_count,
            total_duration_ms,
        )
        persisted_trace = [summary_entry] + execution_trace
        threading.Thread(
            target=_save_trace_to_db,
            args=(
                thread_uuid,
                model_name,
                query,
                persisted_trace,
                final_answer,
                total_duration_ms,
            ),
            daemon=True,
        ).start()
