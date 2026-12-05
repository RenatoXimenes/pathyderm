"""
PathRAG QA evaluation Harness.

Read perguntas/respostas of benchmark/perguntas-respostas.json, run each
asks against the agent (or classic RAG), and uses a "LLM Teacher" for
to judge if the response generated matches the feedback.

Uso:
    python scripts/benchmark/run_local_qa.py -n 10 -u 1 --use-agent

Parâmetros:
    -n / --num-questions how many questions to evaluate (0 = all, default 5)
    -u / --user-id User ID whose API keys will be used (default 1)
    --use-agent tests Agent Engine (if omitted, uses classic RAG)
    --offset skips the first N questions (useful to resume)
    --save-json PATH also persists in JSON beyond BD

Note: the main function name DOES NOT start with `test_` on purpose —
Pytest won't try to collect it as a unit test.
"""

import argparse
import asyncio
import dataclasses
import json
import logging
import os
import re
import sys
import time
import uuid
from datetime import datetime

from tenacity import RetryError

# Stdout line-buffered force — without this, `python script.py > log` shows only
# at the end of the run (Python blocks-buffers when it is not tty).
try:
    sys.stdout.reconfigure(line_buffering=True)
except Exception:
    pass

# Silence noisy logs during the run
logging.basicConfig(level=logging.ERROR)
logging.getLogger().setLevel(logging.ERROR)

# Adds src/ to path by running straight as script
_HERE = os.path.dirname(os.path.abspath(__file__))
_SRC = os.path.abspath(os.path.join(_HERE, "..", "..", "src"))
if _SRC not in sys.path:
    sys.path.insert(0, _SRC)

from pathyderm.agents.agent_engine import agent_query_stream
from pathyderm.api.features.rag_manager import get_user_rag_instance
from pathyderm.db.orm import (
    AgentTrace,
    SessionLocal,
    TestEvaluation,
    TestRun,
    TokenLog,
    UserSettings,
)
from pathyderm.lib.base import QueryParam
from pathyderm.lib.paths import PROJECT_ROOT
from pathyderm.streaming.stream import kg_query_stream

QA_JSON_DEFAULT = PROJECT_ROOT / "benchmark" / "datasets" / "perguntas-respostas.json"


def _print_header():
    print(
        f"\n| {'#':>3} | {'Pergunta':<35} | {'Status':<7} | {'Acc':>9} | {'ms':>6} | {'Tempo':>7} | {'tokens':>7} | {'Sistema':<35} | {'Gabarito':<35} |"
    )
    print("-" * 169)


def _load_questions(json_path: str) -> list[dict]:
    with open(json_path, encoding="utf-8") as f:
        data = json.load(f)
    perguntas = []
    for doc in data.get("documentos", []):
        processo = doc.get("processo", "")
        for page in doc.get("paginas", []):
            for perg in page.get("perguntas", []):
                perguntas.append(
                    {
                        "pergunta": perg.get("pergunta", ""),
                        "solucao": perg.get("solucao", ""),
                        "processo": processo,
                        "pagina": page.get("pagina"),
                    }
                )
    return perguntas


async def _consume_agent_stream(stream) -> tuple[str, str, dict]:
    """Simple utility to collect returned text and the classic RAG context."""
    buf: list[str] = []
    context_data = ""
    system_prompt_data = ""
    meta_data: dict = {}
    async for raw in stream:
        if not raw:
            continue
        line = raw.strip()
        if not line or line == "[DONE]":
            continue
        # Tolerance: If the stream comes with prefix SSE `data: `, remove.
        if line.startswith("data: "):
            line = line[6:].strip()
            if line == "[DONE]":
                continue
        try:
            payload = json.loads(line)
        except json.JSONDecodeError:
            continue
        ptype = payload.get("type")
        if ptype in ("token", "chunk"):
            content = payload.get("content") or payload.get("chunk") or ""
            if content:
                buf.append(content)
        elif ptype == "context" and payload.get("data"):
            c_data = payload["data"]
            if isinstance(c_data, str):
                context_data = c_data
            else:
                context_data = json.dumps(c_data, indent=2, ensure_ascii=False)
        elif ptype == "meta" and isinstance(payload.get("data"), dict):
            meta_data.update(payload["data"])
            _sys = payload["data"].get("system_prompt")
            if _sys:
                system_prompt_data = _sys
        elif ptype == "error":
            err_content = payload.get("content", "Erro Desconhecido")
            print(f"[ERRO NO STREAM] {err_content}")
            raise RuntimeError(f"Stream API Error: {err_content}")

    if system_prompt_data:
        debug_data = meta_data.get("debug")
        debug_block = ""
        if debug_data:
            debug_block = (
                "--- DEBUG DE RECUPERAÇÃO ---\n"
                f"{json.dumps(debug_data, indent=2, ensure_ascii=False)}\n\n"
            )
        context_data = f"{debug_block}--- SYSTEM PROMPT (Com Triplas Injetadas) ---\n{system_prompt_data}\n\n--- CHUNKS RECUPERADOS (Array JSON) ---\n{context_data}"

    return "".join(buf), context_data, meta_data


def _parse_teacher_verdict(raw) -> tuple[bool, str]:
    """Extract (is_correct, feedback) from the return of the LLM Teacher.

    Tolera: already parseated dict, pure JSON, JSON wrapped in texto/code-fence,
    and JSON malformed with unscaped quotes within the feedback field.
    """
    if isinstance(raw, dict):
        return bool(raw.get("is_correct", False)), str(raw.get("feedback", ""))

    text = str(raw).strip()
    if not text:
        return False, "Empty teacher response"

    # Tentativa 1: parse direto
    try:
        obj = json.loads(text)
        return bool(obj.get("is_correct", False)), str(obj.get("feedback", ""))
    except json.JSONDecodeError:
        pass

    # Attempt 2: extract the first external `{...}` object
    start = text.find("{")
    end = text.rfind("}")
    if start >= 0 and end > start:
        try:
            obj = json.loads(text[start : end + 1])
            return bool(obj.get("is_correct", False)), str(obj.get("feedback", ""))
        except json.JSONDecodeError:
            pass

    # Attempt 3: regex fallback for malformed JSON (e.g. unscaped quotes
    # within "feedback"). The "is_correct" key rarely suffers from this problem,
    # So we extract the boolean directly and preserve the judge's verdict.
    m = re.search(r'"is_correct"\s*:\s*(true|false)', text, re.IGNORECASE)
    if m:
        is_correct = m.group(1).lower() == "true"
        fb_match = re.search(r'"feedback"\s*:\s*"(.+?)"\s*\}?\s*$', text, re.DOTALL)
        feedback = fb_match.group(1) if fb_match else text[:200]
        return is_correct, feedback

    return False, f"Teacher returned unparseable output: {text[:120]}"


async def _call_single_judge(
    eval_rag,
    eval_prompt: str,
    teacher_timeout: float,
    label: str = "judge",
) -> tuple[bool, str, str]:
    """Make a call to the judge and return (is_correct, feedback, verdict_raw).

    Internal Retry in structural rate-limit/timeout/erro. Used both in
    unique evaluator as in the consensus of 2 judges.
    """
    _MAX_RETRIES = 2
    _RETRY_DELAYS = [2, 5]
    is_correct, feedback, verdict_raw = False, "", ""
    for _attempt in range(1 + _MAX_RETRIES):
        try:
            verdict_raw = await asyncio.wait_for(
                eval_rag.llm_model_func(
                    prompt=eval_prompt,
                    system_prompt="Você responde EXCLUSIVAMENTE em formato JSON validado.",
                    keyword_extraction=False,
                ),
                timeout=teacher_timeout,
            )
            is_correct, feedback = _parse_teacher_verdict(verdict_raw)
            if (
                verdict_raw
                and "unparseable" not in feedback.lower()
                and "empty teacher response" not in feedback.lower()
            ):
                return is_correct, feedback, verdict_raw
        except TimeoutError:
            is_correct = False
            feedback = f"[{label}] Teacher timeout after {teacher_timeout}s"
        except RetryError as re:
            inner = re.last_attempt.exception() if re.last_attempt else re
            is_correct = False
            feedback = f"[{label}] RateLimit/Retry exausto: {type(inner).__name__}: {inner}"
            return is_correct, feedback, verdict_raw
        except Exception as e:
            is_correct = False
            feedback = f"[{label}] Evaluation Error: {e}"
            if _attempt >= _MAX_RETRIES:
                return is_correct, feedback, verdict_raw
        if _attempt < _MAX_RETRIES:
            await asyncio.sleep(_RETRY_DELAYS[_attempt])
    return is_correct, feedback, verdict_raw


async def _run_one_question(
    idx: int,
    item: dict,
    *,
    target_mode: str,
    main_rag,
    eval_rag,
    eval_rag_secondary=None,
    consensus_mode="AND",
    settings,
    namespace: str,
    run_id: int,
    print_lock: asyncio.Lock,
    counters: dict,
    total: int,
    target_folder_id: int | None = None,
    md_file: str | None = None,
    teacher_timeout: float = 60.0,
    top_k_override: int | None = None,
    with_triples: bool = False,
    triples_top_k: int = 5,
) -> dict:
    """Executes A Point-to-Point Question: Agent → Teacher → persists.

    Uses an exclusive SessionLocal() (SQLAlchemy Session is not thread-safe and
    competing coroutines in the same loop can still intertwine commits).
    """
    query = item["pergunta"]
    expected = item["solucao"]
    thread_uuid = f"qa-{uuid.uuid4().hex[:12]}"

    # Recreates global_config as the production does: asdict(rag_instance)
    # garante llm_model_name, llm_model_kwargs, addon_params, etc. presentes.
    # Overwrite specific fields of the test harness above.
    try:
        base_cfg = dataclasses.asdict(main_rag)
    except TypeError:
        # Defensive fallback if someone changes PathRAG to non-dataclasses
        base_cfg = {}
        for attr in (
            "llm_model_name",
            "llm_model_kwargs",
            "llm_model_func",
            "llm_model_max_token_size",
            "tiktoken_model_name",
            "entity_summary_to_max_tokens",
            "addon_params",
        ):
            if hasattr(main_rag, attr):
                base_cfg[attr] = getattr(main_rag, attr)

    # Settings-driven: top_k comes from user_settings.default_chat_chunks or
    # CLI override (--top-k). No hidden fallback — if missing, loop fails.
    if top_k_override is not None:
        _retrieval_top_k = int(top_k_override)
    elif settings.default_chat_chunks is not None:
        _retrieval_top_k = int(settings.default_chat_chunks)
    else:
        raise ValueError(
            "default_chat_chunks não configurado em user_settings. "
            "Defina no UI ou passe --top-k via CLI."
        )
    global_config = {
        **base_cfg,
        "agent_search_model": settings.worker_agent_model,
        "retrieval_top_k": _retrieval_top_k,
        "max_token_for_text_unit": settings.max_token_for_text_unit or 4000,
    }

    # Inject audit context for LLM count tokens via audit_logger
    if "llm_model_kwargs" not in global_config or not global_config["llm_model_kwargs"]:
        global_config["llm_model_kwargs"] = {}
    global_config["llm_model_kwargs"]["thread_uuid"] = thread_uuid
    global_config["llm_model_kwargs"]["folder_id"] = target_folder_id

    q_start = time.time()
    generated = ""
    context = ""
    context_meta: dict = {}
    try:
        # Override local config to force fact triples if flag is connected
        if with_triples:
            if "addon_params" not in global_config:
                global_config["addon_params"] = {}
            global_config["addon_params"]["fact_triples_enabled"] = True
            global_config["addon_params"]["fact_triples_top_k"] = triples_top_k

        # ── SOTA 2026 fixes — env var overrides (opt-in via ENV) ──
        # Allows ligar/desligar eta-2026-improvement-plan.md fixables without
        # touch the seat. ENV var "1"/"true"/"on" → True. Vazio/qualquer other → keep.
        if "addon_params" not in global_config:
            global_config["addon_params"] = {}
        _ap = global_config["addon_params"]

        def _env_bool(name: str) -> bool | None:
            v = os.getenv(name)
            if v is None:
                return None
            return v.strip().lower() in ("1", "true", "on", "yes")

        def _env_float(name: str) -> float | None:
            v = os.getenv(name)
            if v is None or not v.strip():
                return None
            try:
                return float(v)
            except ValueError:
                return None

        def _env_int(name: str) -> int | None:
            v = os.getenv(name)
            if v is None or not v.strip():
                return None
            try:
                return int(v)
            except ValueError:
                return None

        # Semana 1 — Late expansion + Synthesis v2 + Citation resolver
        for flag, key in [
            ("LATE_EXPANSION_ENABLED", "late_expansion_enabled"),
            ("USE_SYNTHESIS_V2", "use_synthesis_v2"),
            ("ENABLE_QUERY_DECOMPOSITION", "enable_query_decomposition"),
            ("HUB_AWARE_ENABLED", "hub_aware_enabled"),
            ("MMR_ENTITY_ONLY_ENABLED", "mmr_entity_only_enabled"),
        ]:
            v = _env_bool(flag)
            if v is not None:
                _ap[key] = v
        for flag, key in [
            ("LATE_EXPANSION_TOP_N", "late_expansion_top_n"),
            ("LATE_EXPANSION_SIBLING_WINDOW", "late_expansion_sibling_window"),
            ("DECOMP_MAX_SUB_QUESTIONS", "decomp_max_sub_questions"),
            ("MAX_CHUNKS_PER_ENTITY", "max_chunks_per_entity"),
        ]:
            v = _env_int(flag)
            if v is not None:
                _ap[key] = v
        for flag, key in [
            ("CITATION_FUZZY_THRESHOLD", "citation_fuzzy_threshold"),
            ("HUB_SIM_THRESHOLD", "hub_sim_threshold"),
            ("MMR_LAMBDA", "mmr_lambda"),
            ("MMR_SAME_ENTITY_PENALTY", "mmr_same_entity_penalty"),
        ]:
            v = _env_float(flag)
            if v is not None:
                _ap[key] = v
        # Bool with 3 states (None/True/False) p/ late_expansion_include_parent
        v = _env_bool("LATE_EXPANSION_INCLUDE_PARENT")
        if v is not None:
            _ap["late_expansion_include_parent"] = v

        if target_mode == "agent":
            stream = agent_query_stream(
                query,
                rag_instance=main_rag,
                global_config=global_config,
                thread_uuid=thread_uuid,
                namespace=namespace,
                max_iterations=settings.agent_max_iterations or 5,
            )
        else:
            q_mode = "hybrid" if target_mode == "pathrag" else "naive"

            _adv = global_config.get("addon_params", {})
            _q_kwargs = {
                "mode": q_mode,
                "max_token_for_text_unit": global_config["max_token_for_text_unit"],
                "history_messages": [],
                "top_k": global_config["retrieval_top_k"],
            }
            if (
                "max_token_for_global_context" in _adv
                and _adv["max_token_for_global_context"] is not None
            ):
                _q_kwargs["max_token_for_global_context"] = int(
                    _adv["max_token_for_global_context"]
                )
            if (
                "max_token_for_local_context" in _adv
                and _adv["max_token_for_local_context"] is not None
            ):
                _q_kwargs["max_token_for_local_context"] = int(_adv["max_token_for_local_context"])

            stream = kg_query_stream(
                query,
                knowledge_graph_inst=main_rag.chunk_entity_relation_graph,
                entities_vdb=main_rag.entities_vdb,
                relationships_vdb=main_rag.relationships_vdb,
                text_chunks_db=main_rag.text_chunks,
                query_param=QueryParam(**_q_kwargs),
                global_config=global_config,
                hashing_kv=main_rag.llm_response_cache,
                full_docs_db=main_rag.full_docs,
                chunks_vdb=main_rag.chunks_vdb,
            )

        generated, context, context_meta = await _consume_agent_stream(stream)
    except Exception as e:
        import traceback

        err_msg = f"Stream failure on Q#{idx}: {type(e).__name__}: {e}\n{traceback.format_exc()}"
        with open("traceback_error.txt", "w") as f:
            f.write(err_msg)
        logging.getLogger().error(err_msg)

    elapsed_ms = int((time.time() - q_start) * 1000)

    # Gives audit_logger background tasks time to persist in the bank (Postgres)
    await asyncio.sleep(0.5)
    # Token_logs query for input tokens consumed in this issue
    prompt_tokens_used = 0
    db_tok = SessionLocal()
    try:
        from sqlalchemy import func

        row = (
            db_tok.query(func.sum(TokenLog.prompt_tokens))
            .filter(TokenLog.thread_uuid == thread_uuid)
            .scalar()
        )
        prompt_tokens_used = row or 0
    except Exception:
        pass
    finally:
        db_tok.close()

    # LLM-as-Judge prompt based on consolidated standards:
    #   - LangChain QAEvalChain (https://python.langchain.com/docs/guides/evaluation/string/qa)
    #   - RAGAs answer_correctness (Es et al., 2024)
    #   - Zheng et al. 2023 ("Judging LLM-as-a-Judge with MT-Bench")
    # Generic criterion: prediction must answer the same question with the same
    # essential information as the reference, without contradiction or target drift.
    eval_prompt = f"""You are an impartial judge evaluating a question-answering system.

Compare the SYSTEM ANSWER against the REFERENCE ANSWER for the given QUESTION.

Decide if the system answer is CORRECT or INCORRECT according to these rules:

1. CORRECT when the system answer directly answers the QUESTION and aligns with the core conclusion or meaning of the reference answer. 
   - Equivalent phrasing, paraphrasing, different word order, and conceptual synonyms are acceptable (e.g., "ID interno" vs "ID PJe", "técnico" vs "técnico em enfermagem", "EPIs" vs "equipamentos").
   - The system answer DOES NOT need to list every single detail or argument from the reference answer, as long as it correctly answers the main question without contradicting the reference.
   - The system answer may include ADDITIONAL TRUE information beyond what the reference mentions — this is always acceptable.

2. INCORRECT ONLY when the system answer:
   - Fails to answer the core question entirely;
   - Blatantly contradicts a fundamental fact in the reference answer (e.g., different person name, completely different numeric value, opposite legal decision).

3. ALWAYS acceptable (do NOT penalize, ever):
   - Omitting secondary arguments or specific details from the reference, provided the core answer is still correct;
   - Extra facts, numbers, dates, or context not in the reference;
   - Tracking metadata such as document IDs, page numbers, citation tags;
   - Different formatting or spelling.

Output STRICTLY a JSON object on a single line with this schema:
{{"is_correct": true|false, "feedback": "<one short sentence>"}}

QUESTION:
{query}

REFERENCE ANSWER:
{expected}

SYSTEM ANSWER:
{generated or "[EMPTY — the system produced no output]"}
"""
    _TEACHER_MAX_RETRIES = 2
    _TEACHER_RETRY_DELAYS = [2, 5]

    if not generated or not generated.strip():
        is_correct = False
        feedback = "Agent devolveu resposta vazia (não chegou à submit_answer)"
        verdict_raw = "N/A"
    elif eval_rag_secondary is not None:
        # Consensus 2-juiz: regra AND ou OR conforme advanced_config.consensus_mode.
        # AND: Both need to agree to is_correct=true (reduce false positives).
        # OR: Just 1 of the 2 say correct (reduces false negatives).
        # Default: AND (backward-compatible).
        _v1, _v2 = await asyncio.gather(
            _call_single_judge(eval_rag, eval_prompt, teacher_timeout, label="J1"),
            _call_single_judge(eval_rag_secondary, eval_prompt, teacher_timeout, label="J2"),
        )
        ok1, fb1, raw1 = _v1
        ok2, fb2, raw2 = _v2
        is_correct = bool(ok1 and ok2) if consensus_mode != "OR" else bool(ok1 or ok2)
        verdict_raw = f"J1: {raw1} | J2: {raw2}"
        if ok1 == ok2:
            feedback = f"[consensus={ok1}] {fb1}"
        else:
            mode_label = consensus_mode
            feedback = f"[disagree/{mode_label}] J1={ok1}: {fb1[:200]} || J2={ok2}: {fb2[:200]}"
    else:
        is_correct, feedback, verdict_raw = await _call_single_judge(
            eval_rag, eval_prompt, teacher_timeout, label="judge"
        )

    # Remains in exclusive DB session of this task
    db_local = SessionLocal()
    try:
        trace = (
            db_local.query(AgentTrace)
            .filter(AgentTrace.thread_uuid == thread_uuid)
            .order_by(AgentTrace.created_at.desc())
            .first()
        )
        trace_id = trace.id if trace else None

        # Commit structured trace issued by focused_qa_engine
        # (step list with chunks/latency/params).
        _module_trace = (context_meta or {}).get("focused_qa_trace") or []
        _resolved_model = (context_meta or {}).get("resolved_model") or global_config.get(
            "llm_model_name"
        )

        evaluation = TestEvaluation(
            run_id=run_id,
            agent_trace_id=trace_id,
            question=query,
            expected_answer=expected,
            generated_answer=generated,
            is_correct=is_correct,
            professor_feedback=feedback,
            module_trace_json=_module_trace,
            resolved_model=_resolved_model,
        )
        db_local.add(evaluation)
        db_local.commit()
    finally:
        db_local.close()

    if md_file:
        from pathlib import Path

        md_path = Path(md_file)
        logs_dir = md_path.with_name(md_path.stem + "_logs")
        logs_dir.mkdir(parents=True, exist_ok=True)
        log_file = logs_dir / f"q{idx:03d}_{thread_uuid}.txt"
        with open(log_file, "w", encoding="utf-8") as f:
            f.write("=== PATHRAG QA EXECUTION LOG ===\n")
            f.write(f"Question Index : {idx}\n")
            f.write(f"Thread UUID    : {thread_uuid}\n")
            f.write(f"Input Prompt   : {prompt_tokens_used} tokens\n")
            f.write(f"Execution Ms   : {elapsed_ms} ms\n\n")
            if context_meta.get("debug"):
                f.write("--- 0. DEBUG DE RECUPERAÇÃO ---\n")
                f.write(json.dumps(context_meta["debug"], indent=2, ensure_ascii=False))
                f.write("\n\n")
            if context_meta.get("step_timings"):
                f.write("--- 0a. STEP TIMINGS ---\n")
                f.write(json.dumps(context_meta["step_timings"], indent=2, ensure_ascii=False))
                f.write("\n\n")
            if _module_trace:
                f.write("--- 0b. ENGINE MODULE TRACE (rerank scores) ---\n")
                for _mt_entry in _module_trace:
                    f.write(json.dumps(_mt_entry, ensure_ascii=False, default=str))
                    f.write("\n")
                f.write("\n")

            f.write("--- 1. PERGUNTA ORIGINAL ---\n")
            f.write(f"{query}\n\n")

            f.write("--- 2. CONTEXTO RECUPERADO (INPUT PARA SISTEMA) ---\n")
            f.write(f"{context}\n\n")

            f.write("--- 3. RESPOSTA DO SISTEMA (GERADA PELA IA) ---\n")
            f.write(f"{generated}\n\n")

            f.write("--- 4. GABARITO (SOLUÇÃO ESPERADA) ---\n")
            f.write(f"{expected}\n\n")

            f.write("--- 5. PROMPT ENVIADO À PROFESSORA (AVALIAÇÃO) ---\n")
            f.write(f"{eval_prompt}\n\n")

            f.write("--- 6. VEREDITO DA PROFESSORA ---\n")
            f.write(f"Raw Output: {verdict_raw}\n")
            f.write(f"Parse Result: Correct={is_correct} | Feedback={feedback}\n")

    # Imprime linha sob lock — evita print interleaving entre tasks
    async with print_lock:
        if is_correct:
            counters["correct"] += 1
        counters["done"] += 1
        acc_str = f"{counters['correct']}/{counters['done']} ({counters['correct'] * 100 // counters['done']}%)"
        status = "ACERTO" if is_correct else "ERRO"
        label = query.replace("\n", " ")[:35]
        tok_str = str(prompt_tokens_used) if prompt_tokens_used else "-"
        gen_str = generated.replace("\n", " ")[:35] if generated else ""
        exp_str = expected.replace("\n", " ")[:35] if expected else ""

        elapsed_sec = elapsed_ms / 1000.0
        m = int(elapsed_sec // 60)
        s = elapsed_sec % 60
        chrono_str = f"{m:02d}:{s:04.1f}"

        print(
            f"| {idx:>3} | {label:<35} | {status:<7} | {acc_str:>9} | {elapsed_ms:>6} | {chrono_str:>7} | {tok_str:>7} | {gen_str:<35} | {exp_str:<35} |",
            flush=True,
        )
        if md_file:
            md_q_text = query.replace("\n", "<br>").replace("|", " ")
            md_gen_str = generated.replace("\n", "<br>").replace("|", " ") if generated else ""
            md_exp_str = expected.replace("\n", "<br>").replace("|", " ") if expected else ""
            with open(md_file, "a", encoding="utf-8") as f:
                f.write(
                    f"| {idx} | {md_q_text} | {status} | {elapsed_ms} | {chrono_str} | {prompt_tokens_used} | {md_gen_str} | {md_exp_str} |\n"
                )

    return {
        "idx": idx,
        "query": query,
        "expected": expected,
        "generated": generated,
        "is_correct": is_correct,
        "feedback": feedback,
        "elapsed_ms": elapsed_ms,
        "prompt_tokens": prompt_tokens_used,
    }


async def run_qa_accuracy(
    limit: int,
    target_user_id: int,
    target_mode: str,
    json_path: str,
    offset: int = 0,
    save_json: str | None = None,
    concurrency: int = 1,
    folder_id: int | None = None,
    per_question_timeout: float = 300.0,
    teacher_timeout: float = 60.0,
    top_k: int | None = None,
    top_n: int | None = None,
    delay: float = 0.0,
    with_triples: bool = False,
    triples_top_k: int = 5,
    llm_concurrency: int | None = None,
    embedding_concurrency: int | None = None,
    focused_qa_override: str = "auto",
    rerank_pool_k_override: int | None = None,
    secondary_judge_model: str | None = None,
    consensus_mode: str = "AND",
) -> dict:
    """Runs the QA suite and persists results. Returns summary."""
    # Render human-readable mode
    if target_mode == "agent":
        modstr = "Agent Engine"
    elif target_mode == "rag":
        modstr = "Naive RAG (Chunks only)"
    else:
        modstr = "PathRAG (Hybrid Graph+Chunks)"

    db = SessionLocal()
    try:
        settings = db.query(UserSettings).filter(UserSettings.user_id == target_user_id).first()
        if not settings:
            print(f"[ERRO] UserSettings não encontrado para user_id={target_user_id}.")
            return {"error": "user_not_found"}

        test_llm = settings.test_llm_model
        if not test_llm:
            print(
                "[ERRO] `test_llm_model` não configurado em UserSettings. "
                "Configure a LLM Professora em Settings > Swarm de Modelos."
            )
            return {"error": "teacher_not_configured"}

        agent_model = settings.default_chat_model or "default"

        # K's from retrieval/rerank (settings-driven). top_n = final chunks to LLM.
        # Pool always = k_base (rerank reordered everything). Useful for debug
        # compare runs with different retrieval depths.
        _adv_for_k = settings.advanced_config or {}
        _real_top_k = top_k if top_k is not None else settings.default_chat_chunks
        _k_base_print = (
            f"{top_k} (override CLI)" if top_k is not None else settings.default_chat_chunks
        )

        _top_n_db = top_n if top_n is not None else _adv_for_k.get("final_context_k", "default")
        if isinstance(_real_top_k, int) and isinstance(_top_n_db, int) and _real_top_k < _top_n_db:
            _top_n_print = f"{_top_n_db} (limitado a {_real_top_k} pelo funil do K base)"
        elif top_n is not None:
            _top_n_print = f"{top_n} (override CLI)"
        else:
            _top_n_print = _top_n_db

        # Modify advanced config in the mocked object for the pipeline to use
        if top_n is not None:
            if not isinstance(settings.advanced_config, dict):
                settings.advanced_config = {}
            settings.advanced_config["final_context_k"] = top_n

        # Reranker solved for debug — which model will be effectively used.
        # 1) reranker_model (campo unificado novo)
        # 2) fallback: cross_encoder_model (legacy local) ou api_reranker_model
        _adv_for_print = settings.advanced_config or {}
        _reranker_unified = _adv_for_print.get("reranker_model")
        reranker_str = ""
        if _reranker_unified:
            try:
                from pathyderm.retrieval.reranker_catalog import get_reranker_info

                _info = get_reranker_info(_reranker_unified)
                _kind = _info.kind if _info else "?"
            except Exception:
                _kind = "?"
            reranker_str = f"{_reranker_unified} (kind={_kind}, unified)"
        else:
            _legacy_local = _adv_for_print.get("cross_encoder_model")
            _legacy_api_enabled = _adv_for_print.get("api_reranker_enabled", True)
            _legacy_api_model = _adv_for_print.get("api_reranker_model", "Qwen/Qwen3-Reranker-4B")
            if _legacy_local:
                reranker_str = f"{_legacy_local} (kind=local, legacy field)"
            elif _legacy_api_enabled:
                reranker_str = f"{_legacy_api_model} (kind=api, legacy field)"
            else:
                reranker_str = "(nenhum — só ranking do retrieval)"

        # Override IN-MEMORY of competition limiters — does not persist in DB.
        # Affects main_rag + eval_rag that are created right below
        # (embedding/LLM) come from user_settings (OpenAI, DeepInfra, Jina,
        # Gemini, custom, etc.).
        #
        # Script Default: `concurrency` (-c) also measures traffic lights
        # LLM/embedding interns of PathRAG. This avoids the prank of
        # `-c 10` run only 1 at a time because `user_settings.concurrent_requests_llm`
        # was at 1 — the script now assumes that whoever passed `-c N` wants N
        # simultaneous calls to the provider as well
        # (--llm-concurrency/--embedding-concurrency) remains valid for
        # cases where the provider cannot handle (free tiers, DeepInfra in spike).
        effective_llm = llm_concurrency if llm_concurrency is not None else concurrency
        effective_emb = embedding_concurrency if embedding_concurrency is not None else concurrency
        settings.concurrent_requests_llm = effective_llm
        settings.concurrent_requests_embedding = effective_emb

        # Use_focused_qa override in-memory. 'auto' = does not play (DB read).
        # 'on'/'off' = overwrite advanced_config.use_focused_qa before
        # rag_manager mount addon_params. Does not persist in DB.
        # When the test runs, always strength extractive_mode=True (FACTOID prompt)
        # short that marries the facoid benchmark template). Chat uses default
        # rich (inline multi-citation) that would regress accuracy if applied here.
        smm_str = ""
        _new_adv = dict(settings.advanced_config or {})
        _new_adv["extractive_mode"] = True
        if focused_qa_override != "auto":
            _new_adv["use_focused_qa"] = focused_qa_override == "on"
            smm_str = (
                f"OVERRIDE -> {_new_adv['use_focused_qa']} (--focused-qa={focused_qa_override})"
            )
        else:
            _db_focused = bool((settings.advanced_config or {}).get("use_focused_qa", True))
            smm_str = f"{_db_focused} (do DB, --focused-qa=auto)"
        settings.advanced_config = _new_adv

        pool_k_str = None
        if rerank_pool_k_override is not None:
            _new_adv = dict(settings.advanced_config or {})
            _new_adv["rerank_pool_k"] = rerank_pool_k_override
            settings.advanced_config = _new_adv
            pool_k_str = f"OVERRIDE -> {rerank_pool_k_override}"

        if not os.path.exists(json_path):
            print(f"[ERRO] JSON não encontrado: {json_path}")
            return {"error": "json_not_found"}

        perguntas = _load_questions(json_path)
        total_json_q = len(perguntas)

        if offset > 0:
            perguntas = perguntas[offset:]
        if limit > 0:
            perguntas = perguntas[:limit]
        avaliando_str = f"{len(perguntas)} (offset={offset}, limit={limit or 'all'})"

        if not perguntas:
            print("[AVISO] Nenhuma pergunta para avaliar após aplicar offset/limit.")
            return {"error": "no_questions"}

        # Create Run Log
        test_run = TestRun(
            user_id=target_user_id,
            agent_model=agent_model,
            test_llm_model=test_llm,
            total_questions=len(perguntas),
        )
        db.add(test_run)
        db.commit()
        db.refresh(test_run)

        # `get_user_rag_instance(namespace=X)` aceita:
        #   - "12" (folder_id string) → filter that folder
        #   - "default"/"*"/"root"/None → wildcard
        # `agent_query_stream(namespace=X)` already gets storage format
        # `user_{U}_folder_{F}` (which is in rag_documents.namespace).
        # We keep two values separate.
        if folder_id is not None:
            rag_namespace = str(folder_id)
            query_namespace = f"user_{target_user_id}_folder_{folder_id}"
        else:
            rag_namespace = "*"
            query_namespace = f"user_{target_user_id}_folder_*"
        if ":" in agent_model:
            main_provider, main_model = agent_model.split(":", 1)
        else:
            main_provider, main_model = settings.provider, agent_model

        main_rag = get_user_rag_instance(
            db,
            target_user_id,
            namespace=rag_namespace,
            llm_override={"provider": main_provider, "model": main_model},
        )

        if ":" in test_llm:
            test_provider, test_model = test_llm.split(":", 1)
        else:
            test_provider, test_model = settings.provider, test_llm

        eval_rag = get_user_rag_instance(
            db,
            target_user_id,
            namespace=rag_namespace,
            llm_override={"provider": test_provider, "model": test_model},
        )

        # Secondary judge (consensus 2-judge).
        # professor_count explicitly controls: 1=single, 2=dual.
        # None/missing = retrocompatible: decides by the presence of test_llm_model_secondary.
        # CLI --secondary-judge-model always dual force (maximum override).
        _professor_count = (settings.advanced_config or {}).get("professor_count")
        _sec_resolved = None
        _sec_source = None

        if secondary_judge_model:
            # CLI override: always uses 2 DB independent judges
            _sec_resolved = secondary_judge_model
            _sec_source = "CLI"
        elif _professor_count == 1:
            # Explicitly 1 judge — ignores DB test_llm_model_secondary
            pass
        else:
            # professor_count== 2 or None (retrocompatible): uses secondary if configured
            _sec_resolved = (settings.advanced_config or {}).get("test_llm_model_secondary")
            if _sec_resolved:
                _sec_source = "advanced_config"

        # Consensus mode: AND (conservative) or OR (permissive).
        # Resolution: CLI override > advanced_config.consensus_mode > AND.
        _resolved_consensus = consensus_mode
        if _resolved_consensus == "AND":
            _cfg_mode = (settings.advanced_config or {}).get("consensus_mode")
            if _cfg_mode in ("AND", "OR"):
                _resolved_consensus = _cfg_mode

        eval_rag_secondary = None
        test_llm_2_str = None
        if _sec_resolved:
            if ":" in _sec_resolved:
                _sec_provider, _sec_model = _sec_resolved.split(":", 1)
            else:
                _sec_provider, _sec_model = settings.provider, _sec_resolved
            try:
                eval_rag_secondary = get_user_rag_instance(
                    db,
                    target_user_id,
                    namespace=rag_namespace,
                    llm_override={"provider": _sec_provider, "model": _sec_model},
                )
                test_llm_2_str = (
                    f"{_sec_resolved} (consensus {_resolved_consensus}, source={_sec_source})"
                )
            except Exception as _sec_err:
                print(f"    [aviso] Falha criando juiz secundário ({_sec_resolved}): {_sec_err}")
                print("    Voltando a juiz único.")
                eval_rag_secondary = None

        namespace = query_namespace  # used by the tasks below

        print("-" * 65, flush=True)
        print(">>> Iniciando Teste de QA Accuracy…", flush=True)

        info_lines = [
            ("Fonte", json_path),
            ("Total no JSON", str(total_json_q)),
            ("Avaliando", avaliando_str),
            ("Namespace", f"{query_namespace} (folder_id={folder_id or 'wildcard'})"),
            ("TestRun id", str(test_run.id)),
            ("", ""),  # spacer
            ("Modo", modstr),
            (
                "Concorrência",
                f"{concurrency} {'(sequencial)' if concurrency == 1 else '(paralelo)'}",
            ),
            ("Timeout/Q", f"{per_question_timeout:.0f}s"),
        ]
        if delay > 0:
            info_lines.append(("Delay/Q", f"{delay:.1f}s (throttle entre perguntas)"))

        info_lines.extend(
            [
                (
                    "LLM paralelo",
                    f"{effective_llm}  (override? {llm_concurrency is not None}, auto-match -c? {llm_concurrency is None})",
                ),
                (
                    "Embedding paralelo",
                    f"{effective_emb}  (override? {embedding_concurrency is not None}, auto-match -c? {embedding_concurrency is None})",
                ),
                ("", ""),  # spacer
                ("LLM principal", agent_model),
                ("LLM professora", test_llm),
            ]
        )
        if test_llm_2_str:
            info_lines.append(("LLM professora 2", test_llm_2_str))

        info_lines.extend(
            [
                ("", ""),  # spacer
                ("use_focused_qa", smm_str),
            ]
        )
        if pool_k_str:
            info_lines.append(("rerank_pool_k", pool_k_str))
        info_lines.extend(
            [
                ("K base (retrieval)", str(_k_base_print)),
                ("Top-N (LLM)", str(_top_n_print)),
                ("Reranker", reranker_str),
            ]
        )

        for key, val in info_lines:
            if not key and not val:
                print("", flush=True)
            else:
                print(f"    {key + ':':<22} {val}", flush=True)
        print("", flush=True)

        _print_header()

        failures: list[dict] = []
        overall_start = time.time()
        counters = {"done": 0, "correct": 0}
        print_lock = asyncio.Lock()
        sem = asyncio.Semaphore(max(1, concurrency))

        # Starting MD file setup (streaming mode)
        benchmark_dir = PROJECT_ROOT / "benchmark" / "reports" / "qa"
        benchmark_dir.mkdir(parents=True, exist_ok=True)
        md_file_path = str(
            benchmark_dir / f"qa_report_{datetime.now().strftime('%Y%m%d_%H%M%S')}.md"
        )
        advanced_config = settings.advanced_config or {}
        # Settings-driven: top_k comes from user_settings or CLI override. No fallback.
        if top_k is not None:
            effective_top_k = int(top_k)
        elif settings.default_chat_chunks is not None:
            effective_top_k = int(settings.default_chat_chunks)
        else:
            raise ValueError(
                "default_chat_chunks não configurado em user_settings. "
                "Defina no UI ou passe --top-k via CLI."
            )
        effective_text_tokens = settings.max_token_for_text_unit or 4000

        # Triples: real state = override of the harness (--with-triples) OR config
        # resolved by rag_manager (folder/user advanced_config)
        # only the harness flag mind when the feature is globally connected.
        _resolved_addon = getattr(main_rag, "addon_params", {}) or {}
        _focused_qa_active = bool(_resolved_addon.get("use_focused_qa", True))
        _rerank_pool_k = int(_resolved_addon.get("rerank_pool_k", 100) or 100)
        _final_context_k = int(_resolved_addon.get("final_context_k", 8) or 8)
        _triples_active = bool(with_triples or _resolved_addon.get("fact_triples_enabled", False))
        if _triples_active:
            _triples_k = (
                triples_top_k if with_triples else int(_resolved_addon.get("fact_triples_top_k", 5))
            )
            _triples_origin = (
                "harness override" if with_triples else "config (advanced_config/folder)"
            )
            _triples_label = f"{_triples_k} (origem: {_triples_origin})"
        else:
            _triples_label = "Desativado"

        with open(md_file_path, "w", encoding="utf-8") as f:
            f.write("# Benchmark QA Accuracy Report\n\n")
            f.write(f"- **Data de Início**: {datetime.now().isoformat(timespec='seconds')}\n")
            f.write(f"- **Modo**: {modstr}\n")
            f.write(f"- **Top K Efetivo**: {effective_top_k}\n")
            if _focused_qa_active:
                f.write(f"- **Rerank Pool K**: {max(effective_top_k, _rerank_pool_k)}\n")
                f.write(f"- **Final Context K**: {_final_context_k}\n")
            f.write(f"- **Max Tokens Contexto Texto**: {effective_text_tokens}\n")
            f.write(
                f"- **Cross Encoder Rerank**: {advanced_config.get('cross_encoder_model') or 'Desativado'}\n"
            )
            f.write(f"- **Triplas Atômicas (Top K)**: {_triples_label}\n")
            f.write(f"- **LLM Principal**: {agent_model}\n")
            f.write(f"- **LLM Professora**: {test_llm}\n")
            f.write(f"- **Perguntas Totais**: {len(perguntas)}\n\n")
            f.write("## Resultados Stream\n\n")
            f.write("| # | Pergunta | Status | MS | Tempo | Tokens | Sistema | Gabarito |\n")
            f.write("|---|---|---|---|---|---|---|---|\n")

        async def _bounded(idx: int, item: dict, question_delay: float = 0.0):
            if question_delay > 0 and idx > 1:
                await asyncio.sleep(question_delay)
            async with sem:
                try:
                    return await asyncio.wait_for(
                        _run_one_question(
                            idx=idx,
                            item=item,
                            target_mode=target_mode,
                            main_rag=main_rag,
                            eval_rag=eval_rag,
                            eval_rag_secondary=eval_rag_secondary,
                            consensus_mode=_resolved_consensus,
                            settings=settings,
                            namespace=namespace,
                            run_id=test_run.id,
                            print_lock=print_lock,
                            counters=counters,
                            total=len(perguntas),
                            target_folder_id=folder_id,
                            md_file=md_file_path,
                            teacher_timeout=teacher_timeout,
                            top_k_override=top_k,
                            with_triples=with_triples,
                            triples_top_k=triples_top_k,
                        ),
                        timeout=per_question_timeout,
                    )
                except TimeoutError:
                    async with print_lock:
                        counters["done"] += 1
                        acc_str = f"{counters['correct']}/{counters['done']} ({counters['correct'] * 100 // counters['done']}%)"
                        label = item["pergunta"].replace(chr(10), " ")[:35]

                        m = int(per_question_timeout // 60)
                        s = per_question_timeout % 60
                        chrono_str = f"{m:02d}:{s:04.1f}"

                        print(
                            f"| {idx:>3} | {label:<35} "
                            f"| TIMEOUT | {acc_str:>9} | {int(per_question_timeout * 1000):>6} | {chrono_str:>7} | {'-':>7} | {'-':<35} | {'-':<35} |",
                            flush=True,
                        )
                        md_q_text = item["pergunta"].replace("\n", "<br>").replace("|", " ")
                        with open(md_file_path, "a", encoding="utf-8") as f:
                            f.write(
                                f"| {idx} | {md_q_text} | TIMEOUT | {int(per_question_timeout * 1000)} | {chrono_str} | - | - | - |\n"
                            )
                    return {
                        "idx": idx,
                        "query": item["pergunta"],
                        "expected": item["solucao"],
                        "generated": "",
                        "is_correct": False,
                        "feedback": f"Timeout after {per_question_timeout}s",
                        "elapsed_ms": int(per_question_timeout * 1000),
                    }

        tasks = [
            asyncio.create_task(_bounded(i, item, question_delay=delay))
            for i, item in enumerate(perguntas, start=1)
        ]

        # Collects results as they complete (not guaranteed order — but the
        # column `#` in the table preserves the original question).
        results: list[dict] = []
        for fut in asyncio.as_completed(tasks):
            try:
                res = await fut
                results.append(res)
                if not res["is_correct"]:
                    failures.append(
                        {
                            "idx": res["idx"],
                            "q": res["query"],
                            "expected": res["expected"],
                            "got": res["generated"],
                            "feedback": res["feedback"],
                            "prompt_tokens": res.get("prompt_tokens", 0),
                        }
                    )
            except Exception as e:
                try:
                    db.rollback()
                except Exception:
                    pass
                logging.getLogger().error(f"\n❌ Erro crítico no benchmark: {e}")

        correct = counters["correct"]
        total_elapsed = time.time() - overall_start
        accuracy_pct = round((correct / len(perguntas)) * 100, 2)

        test_run.correct_answers = correct
        test_run.accuracy = accuracy_pct
        try:
            db.commit()
        except Exception:
            # In long benchmarks, the Postgres connection can fall by timeout.
            try:
                db.rollback()
            except Exception as rb_e:
                logging.getLogger().warning(f"Ignorando erro de rollback: {rb_e}")
            from sqlalchemy import text

            db2 = SessionLocal()
            try:
                db2.execute(
                    text("UPDATE test_runs SET correct_answers = :c, accuracy = :a WHERE id = :id"),
                    {"c": correct, "a": accuracy_pct, "id": test_run.id},
                )
                db2.commit()
            except Exception as e2:
                logging.getLogger().error(f"Falha fatal ao atualizar test_run: {e2}")
            finally:
                db2.close()

        # Total tokens consumed in this run
        total_prompt_tokens = sum(r.get("prompt_tokens", 0) for r in results)

        print("-" * 159)
        print(
            f">>> Resumo: {correct}/{len(perguntas)} acertos "
            f"({accuracy_pct}%) em {total_elapsed:.1f}s "
            f"(~{total_elapsed / len(perguntas):.1f}s/pergunta) "
            f"| Tokens input total: {total_prompt_tokens:,}"
        )
        print(f">>> Run persistido no BD (TestRun id={test_run.id}).")

        details = []
        for res in sorted(results, key=lambda x: x["idx"]):
            details.append(
                {
                    "idx": res["idx"],
                    "q": res["query"],
                    "expected": res["expected"],
                    "got": res["generated"],
                    "is_correct": res["is_correct"],
                    "feedback": res["feedback"],
                    "prompt_tokens": res.get("prompt_tokens", 0),
                    "elapsed_ms": res.get("elapsed_ms", 0),
                }
            )

        summary = {
            "run_id": test_run.id,
            "user_id": target_user_id,
            "agent_model": agent_model,
            "test_llm_model": test_llm,
            "total": len(perguntas),
            "correct": correct,
            "accuracy_pct": accuracy_pct,
            "elapsed_s": round(total_elapsed, 2),
            "total_prompt_tokens": total_prompt_tokens,
            "timestamp": datetime.now().isoformat(timespec="seconds"),
            "mode": target_mode,
            "failures": failures,
            "details": details,
        }

        # Conclusion of MD
        with open(md_file_path, "a", encoding="utf-8") as f:
            f.write("\n## Resumo Final\n")
            f.write(
                f"- Acertos: {summary['correct']} / {summary['total']} ({summary['accuracy_pct']}%)\n"
            )
            f.write(f"- Tempo Total: {summary['elapsed_s']}s\n")
            f.write(f"- Tokens Consumidos: {total_prompt_tokens:,}\n")
        print(f">>> Relatório Markdown salvo em {md_file_path}")

        if save_json:
            with open(save_json, "w", encoding="utf-8") as f:
                json.dump(summary, f, ensure_ascii=False, indent=2)
            print(f">>> Resumo salvo em {save_json}")

        return summary
    finally:
        try:
            db.close()
        except Exception as e:
            logging.getLogger().warning(f"Ignorando erro ao fechar DB principal: {e}")


def main():
    parser = argparse.ArgumentParser(description="PathRAG QA Accuracy Tester")
    parser.add_argument(
        "-n",
        "--num-questions",
        type=int,
        default=5,
        help="Quantas perguntas avaliar (0 = todas). Default 5.",
    )
    parser.add_argument(
        "-u",
        "--user-id",
        type=int,
        default=1,
        help="ID do User cujas chaves serão usadas.",
    )
    parser.add_argument(
        "--mode",
        choices=["pathrag", "rag", "agent"],
        default="pathrag",
        help="Estratégia de RAG a usar: 'pathrag' (Hybrid/Graph), 'rag' (Naive Vector), ou 'agent' (SQL+Tools).",
    )
    parser.add_argument(
        "--offset",
        type=int,
        default=0,
        help="Pula as primeiras N perguntas (útil pra retomar).",
    )
    parser.add_argument(
        "--json",
        type=str,
        default=str(QA_JSON_DEFAULT),
        help="Path do JSON de perguntas (default: {QA_JSON_DEFAULT}).",
    )
    parser.add_argument(
        "--save-json",
        type=str,
        default=None,
        help="Se fornecido, salva o resumo final como JSON neste path.",
    )
    parser.add_argument(
        "-c",
        "--concurrency",
        type=int,
        default=1,
        help="Perguntas rodando em paralelo. Default 1 (sequencial). "
        "Valores típicos: 4-8. Cuidado com rate limits do LLM.",
    )
    parser.add_argument(
        "--folder-id",
        type=int,
        default=None,
        help="ID da pasta a consultar (namespace = user_{U}_folder_{F}). "
        "Se omitido, usa wildcard que agrega todas as pastas do usuário.",
    )
    parser.add_argument(
        "--timeout",
        type=float,
        default=300.0,
        help="Timeout em segundos por pergunta (agent+teacher combinado, default 300s). "
        "Protege contra LLM travando em retry infinito.",
    )
    parser.add_argument(
        "--teacher-timeout",
        type=float,
        default=60.0,
        help="Timeout isolado da LLM Professora em segundos (default 60s). "
        "Se estourar, a resposta é marcada como ERRO sem consumir o budget total da pergunta.",
    )
    parser.add_argument(
        "--secondary-judge-model",
        type=str,
        default=None,
        help="Habilita avaliador 2-juiz consensus. Especifique 'provider:model' "
        "(ex: 'openrouter:openai/gpt-oss-120b'). Sem flag = avaliador único (default).",
    )
    parser.add_argument(
        "--consensus-mode",
        choices=["AND", "OR"],
        default=None,
        help="Regra de consenso quando 2 juízes estão ativos. "
        "AND: ambos devem concordar pra correto (padrão, conservador). "
        "OR: basta 1 dizer correto (permissivo, reduz falsos negativos). "
        "Default: lê de advanced_config.consensus_mode, senão AND.",
    )
    parser.add_argument(
        "--top-k",
        type=int,
        default=None,
        help="Substitui o top_k configurado no banco de dados para a busca RAG.",
    )
    parser.add_argument(
        "--top-n",
        type=int,
        default=None,
        help="Substitui o final_context_k (Top-N LLM) no banco de dados.",
    )
    parser.add_argument(
        "--delay",
        type=float,
        default=0.0,
        help="Delay em segundos entre perguntas (evita rate-limit em APIs externas). "
        "Para OpenRouter free tier, recomenda-se 2.0.",
    )
    parser.add_argument(
        "--with-triples",
        action="store_true",
        help="Força a ativação dos Fact Triples (inserindo no contexto do agent ou RAG clássico).",
    )
    parser.add_argument(
        "--triples-top-k",
        type=int,
        default=5,
        help="Quantidade máxima de triplas atômicas injetadas no contexto (default: 5). "
        "Requer a flag --with-triples para ter efeito nesse script de teste.",
    )
    parser.add_argument(
        "--llm-concurrency",
        type=int,
        default=None,
        help="LLM max_async (calls simultâneas ao provider). "
        "Default: auto-match com -c (se -c 10, usa 10). Passe um valor para "
        "sobrescrever — ex.: reduzir para 2-4 em providers free tier ou "
        "quando DeepInfra/OpenRouter devolvem 429.",
    )
    parser.add_argument(
        "--embedding-concurrency",
        type=int,
        default=None,
        help="Embedding max_async (calls simultâneas ao provider de embedding). "
        "Default: auto-match com -c. Reduza (1-4) se bater 'Model busy' "
        "em DeepInfra/Jina; OpenAI dedicado aguenta 16+.",
    )
    parser.add_argument(
        "--focused-qa",
        "--small-model-mode",
        dest="focused_qa",
        choices=["auto", "on", "off"],
        default="auto",
        help="Override do focused_qa engine (rerank+fusion+extractive prompt). "
        "'auto' = lê advanced_config.use_focused_qa do DB (default True). "
        "'on' = força ligado. 'off' = força path verboso clássico (contexto "
        "completo pro LLM). Alias --small-model-mode mantido por compat.",
    )
    parser.add_argument(
        "--rerank-pool-k",
        "--small-model-retrieval-pool-k",
        dest="rerank_pool_k",
        type=int,
        default=None,
        help="Override in-memory do pool de rerank usado pelo focused_qa. "
        "Default: lê advanced_config.rerank_pool_k.",
    )
    args = parser.parse_args()

    asyncio.run(
        run_qa_accuracy(
            limit=args.num_questions,
            target_user_id=args.user_id,
            target_mode=args.mode,
            json_path=args.json,
            offset=args.offset,
            save_json=args.save_json,
            concurrency=args.concurrency,
            folder_id=args.folder_id,
            per_question_timeout=args.timeout,
            teacher_timeout=args.teacher_timeout,
            top_k=args.top_k,
            top_n=args.top_n,
            delay=args.delay,
            with_triples=args.with_triples,
            triples_top_k=args.triples_top_k,
            llm_concurrency=args.llm_concurrency,
            embedding_concurrency=args.embedding_concurrency,
            focused_qa_override=args.focused_qa,
            rerank_pool_k_override=args.rerank_pool_k,
            secondary_judge_model=args.secondary_judge_model,
            consensus_mode=args.consensus_mode or "AND",
        )
    )


if __name__ == "__main__":
    main()
