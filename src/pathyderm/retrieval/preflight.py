import json
import logging
import os
import re
import time
from collections import OrderedDict

agent_logger = logging.getLogger("PathRAG_Agent")

# TTL PreflightTOC cache — keyed by (namespace, query_normalized, top_k, detail_level).
# On reruns of the same harness or similar questions in the same namespace, avoids
# the 0.9-1.2s cost of generating the TOC again. Short TTL (60s) avoids
# staleness if documents are added/removed between calls.
_TOC_CACHE_TTL = 60.0
_TOC_CACHE_MAX = 64
_toc_cache: "OrderedDict[tuple, tuple[float, str]]" = OrderedDict()


def _toc_cache_get(key: tuple) -> str | None:
    """Returns the cached TOC if not expired, or None. Evicts expired entries along the way."""
    now = time.time()
    # Evict expired entries (lazy)
    _stale = [k for k, (ts, _) in _toc_cache.items() if now - ts > _TOC_CACHE_TTL]
    for k in _stale:
        _toc_cache.pop(k, None)
    hit = _toc_cache.get(key)
    if hit is None:
        return None
    _ts, value = hit
    # Move to the end (LRU)
    _toc_cache.move_to_end(key)
    return value


def _toc_cache_put(key: tuple, value: str) -> None:
    """Store in the cache with LRU eviction."""
    _toc_cache[key] = (time.time(), value)
    _toc_cache.move_to_end(key)
    while len(_toc_cache) > _TOC_CACHE_MAX:
        _toc_cache.popitem(last=False)


def estimate_model_capability(
    provider: str, model_name: str, global_config: dict | None = None
) -> dict:
    """Estimates the capacity of the model based on the name, provider and data of LiteLLM.

    For custom/local models (llama.cpp, vLLM, Ollama), probes the
    /v1/models endpoint for real data: n_ctx_train, n_params, size.

    Inspired by Claude-Code (SKILL_BUDGET_CONTEXT_PERCENT) and Qwen-Agent (max_ref_token).
    Empirically calibrated with scientific test (test_model_capability.py).

    Returns dict with:
        context_window: int — context window in tokens (safe estimate)
        est_params_b: float — estimated billion parameters
        toc_budget_tokens: int — maximum budget for TOC/preflight
        toc_detail_level: str  — "skip"|"nano"|"micro"|"standard"|"full"
    """
    _cfg = global_config or {}
    model_lower = str(model_name or "").lower()

    # --- 0. For custom models: probe the server for REAL data ---
    _server_meta = {}
    _server_model_ids: list[str] = []  # IDs of all listed models (vLLM/Ollama)
    if provider == "custom":
        try:
            import requests as _req

            _base = _cfg.get("custom_api_base_url") or os.getenv("CUSTOM_API_BASE_URL", "")
            if _base:
                _r = _req.get(
                    f"{_base.rstrip('/')}/models",
                    headers={"Authorization": f"Bearer {_cfg.get('custom_api_key', 'admin')}"},
                    timeout=3,
                )
                if _r.status_code == 200:
                    _data = _r.json().get("data", [])
                    # Collect IDs from ALL models (vLLM lists several)
                    for _m in _data:
                        if isinstance(_m, dict) and _m.get("id"):
                            _server_model_ids.append(str(_m["id"]))
                    if _data and isinstance(_data[0], dict):
                        _server_meta = _data[0].get("meta", {})
                        agent_logger.info(
                            f"[ModelCapability] Server probe: n_ctx_train={_server_meta.get('n_ctx_train')}, "
                            f"n_params={_server_meta.get('n_params')}, size={_server_meta.get('size')}, "
                            f"model_ids={_server_model_ids}"
                        )
        except Exception as e:
            agent_logger.debug(f"[ModelCapability] Server probe failed: {e}")

    # --- 1. Get context window ---
    context_window = int(os.getenv("MAX_TOKENS", 0))

    # Most reliable source: server probe (n_ctx_train is real data from the GGUF).
    # Takes precedence over `llm_model_max_token_size` — that legacy default of 8192
    # limited actual use of the model to 16k when the real measurement was 262k (e.g.
    # Qwen3.5 with extended RoPE). Cap at 131k keeps latency predictable without
    # strangling wide-context models. Explicit override via MAX_TOKENS
    # still wins over everything.
    if context_window <= 0 and _server_meta.get("n_ctx_train"):
        _train_ctx = int(_server_meta["n_ctx_train"])
        context_window = min(_train_ctx, 131_072)

    if context_window <= 0:
        try:
            from pathyderm.llm.litellm_data import litellm_get_context_window

            context_window = litellm_get_context_window(provider, model_name, default=0)
        except Exception:
            pass

    if context_window <= 0:
        if any(k in model_lower for k in ["gemini", "llama-4"]):
            context_window = 1_000_000
        elif any(k in model_lower for k in ["gpt-4.1", "claude", "gpt-4o"]):
            context_window = 128_000
        elif any(k in model_lower for k in ["deepseek", "mistral"]):
            context_window = 64_000
        elif provider == "custom":
            context_window = int(_cfg.get("llm_model_max_token_size", 8192))
        else:
            context_window = 32_000

    # --- 2. Extract model parameters ---
    est_params_b = 0.0
    # Server probe takes absolute precedence — it is the real measurement of the
    # loaded GGUF (n_params from llama.cpp).
    if _server_meta.get("n_params"):
        est_params_b = round(int(_server_meta["n_params"]) / 1e9, 2)

    if est_params_b == 0.0:
        param_match = re.search(r"(\d+(?:\.\d+)?)\s*[bB](?:\b|[^a-zA-Z])", model_lower)
        if param_match:
            est_params_b = float(param_match.group(1))

    # Fallback: if the requested model name has no size indication
    # (e.g. "nexus-chat"), scans ALL IDs listed by the vLLM server
    # ex: "nexus-qwen-4b-q8" → 4B.
    if est_params_b == 0.0 and _server_model_ids:
        for _mid in _server_model_ids:
            _mid_match = re.search(r"(\d+(?:\.\d+)?)\s*[bB](?:\b|[^a-zA-Z])", _mid.lower())
            if _mid_match:
                _candidate = float(_mid_match.group(1))
                if _candidate > est_params_b:
                    est_params_b = _candidate
        if est_params_b > 0:
            agent_logger.info(
                f"[ModelCapability] Params extracted from server model_ids: "
                f"{est_params_b}B (model '{model_name}' had no size indication)"
            )

    if est_params_b == 0.0 and _server_meta.get("size"):
        _size_gb = int(_server_meta["size"]) / 1e9
        est_params_b = round(_size_gb / 0.65, 1)

    if est_params_b == 0.0:
        if "nexus" in model_lower:
            est_params_b = 4.0
        elif provider == "custom":
            est_params_b = 1.0
        elif any(
            k in model_lower
            for k in ["flash", "scout", "mini", "lite", "tiny", "nano", "turbo", "haiku"]
        ):
            est_params_b = 8.0
        elif any(k in model_lower for k in ["pro", "plus", "max", "ultra"]):
            est_params_b = 70.0
        elif any(k in model_lower for k in ["gpt-4o", "claude-sonnet", "gemini-2"]):
            est_params_b = 200.0
        else:
            est_params_b = 30.0

    # --- 3. Compute TOC budget ---
    if est_params_b <= 1.5:
        toc_pct = 0.03
    elif est_params_b <= 8:
        toc_pct = 0.04
    elif est_params_b <= 32:
        toc_pct = 0.05
    elif est_params_b <= 70:
        toc_pct = 0.06
    else:
        toc_pct = 0.08

    toc_budget_tokens = int(context_window * toc_pct)
    toc_budget_tokens = max(toc_budget_tokens, 0)
    toc_budget_tokens = min(toc_budget_tokens, 8000)

    # --- 4. Determine TOC detail level ---
    if toc_budget_tokens < 50:
        detail_level = "skip"
    elif toc_budget_tokens < 200:
        detail_level = "nano"
    elif toc_budget_tokens < 600:
        detail_level = "micro"
    elif toc_budget_tokens < 2000:
        detail_level = "standard"
    else:
        detail_level = "full"

    return {
        "context_window": context_window,
        "est_params_b": est_params_b,
        "toc_budget_tokens": toc_budget_tokens,
        "toc_detail_level": detail_level,
        "toc_pct": toc_pct,
    }


async def generate_preflight_toc(
    query: str,
    rag_instance,
    namespace: str,
    global_config: dict | None = None,
    toc_budget_tokens: int = 8000,
    toc_detail_level: str = "full",
) -> str:
    """Extracts a tiered TOC/index from the documents."""
    import asyncio

    from sqlalchemy import text

    from pathyderm.db.orm import engine
    from pathyderm.lib.base import QueryParam
    from pathyderm.retrieval.context_builder import _build_query_context

    if toc_detail_level == "skip":
        return ""

    _cfg = global_config or {}

    if toc_detail_level == "nano":
        _toc_top_k = 3
    elif toc_detail_level == "micro":
        _toc_top_k = min(_cfg.get("retrieval_top_k", 10), 10)
    else:
        _toc_top_k = _cfg.get("retrieval_top_k", 15)

    # Cache check — normalized query (lowercase + strip) to tolerate variations.
    _query_norm = " ".join((query or "").strip().lower().split())
    _cache_key = (namespace, _query_norm, _toc_top_k, toc_detail_level, toc_budget_tokens)
    _cached = _toc_cache_get(_cache_key)
    if _cached is not None:
        agent_logger.info(
            f"[PreflightTOC] Cache HIT ns={namespace} top_k={_toc_top_k} "
            f"level={toc_detail_level} ({len(_cached)} chars)"
        )
        return _cached

    _toc_tokens = _cfg.get("max_token_for_text_unit", 4000)
    query_param = QueryParam(mode="hybrid", top_k=_toc_top_k, max_token_for_text_unit=_toc_tokens)

    _, context_data, _ = await _build_query_context(
        [query, query],
        knowledge_graph_inst=rag_instance.chunk_entity_relation_graph,
        entities_vdb=rag_instance.entities_vdb,
        relationships_vdb=rag_instance.relationships_vdb,
        text_chunks_db=rag_instance.text_chunks,
        query_param=query_param,
        full_docs_db=rag_instance.full_docs,
        chunks_vdb=rag_instance.chunks_vdb,
        original_query=query,
        start_doc_id=0,
        global_config=global_config,
    )

    if not context_data:
        _toc_cache_put(_cache_key, "")
        return ""

    unique_doc_ids = []
    for item in context_data:
        d_id = item.get("full_doc_id") or item.get("document_id") or item.get("original_uuid")
        if d_id and str(d_id) not in unique_doc_ids:
            unique_doc_ids.append(str(d_id))
            if len(unique_doc_ids) >= 20:
                break

    if not unique_doc_ids:
        _toc_cache_put(_cache_key, "")
        return ""

    _budget_chars = toc_budget_tokens * 4

    def _build_adaptive_toc() -> str:
        toc_lines: list[str] = []
        _used_chars = 0

        def _add_line(line: str) -> bool:
            nonlocal _used_chars
            line_len = len(line) + 1
            if _used_chars + line_len > _budget_chars:
                return False
            toc_lines.append(line)
            _used_chars += line_len
            return True

        try:
            with engine.connect() as conn:
                op = "LIKE" if namespace.endswith("_*") else "="
                ns_val = namespace[:-1] + "%" if namespace.endswith("_*") else namespace

                stmt_count = text(
                    """
                    SELECT COUNT(*) FROM rag_documents
                    WHERE namespace {op} :ns AND parent_doc_id = -1
                """.replace("{op}", op)
                )
                total_docs = conn.execute(stmt_count, {"ns": ns_val}).scalar() or 0

                if toc_detail_level == "nano":
                    _add_line(
                        f"Workspace with {total_docs} documents available. Use your search tools to investigate."
                    )
                    return "\\n".join(toc_lines)

                _add_line(
                    f"[ RECONNAISSANCE MAP: {len(unique_doc_ids)} Relevant Files | {total_docs} Total ]"
                )

                for idx, doc_id in enumerate(unique_doc_ids):
                    safe_int = int(doc_id) if doc_id.isdigit() else -1

                    stmt = text(
                        """
                        SELECT meta, content FROM rag_documents
                        WHERE (id::text = :doc_id
                               OR (parent_doc_id = :doc_id_int AND :doc_id_int != -1)
                               OR meta->>'full_doc_id' = :doc_id
                               OR meta->>'document_id' = :doc_id)
                        AND namespace {op} :ns
                        LIMIT 1
                    """.replace("{op}", op)
                    )

                    res = conn.execute(
                        stmt, {"doc_id": doc_id, "doc_id_int": safe_int, "ns": ns_val}
                    ).fetchone()

                    if not res:
                        continue

                    meta = res.meta
                    content = res.content or ""
                    if isinstance(meta, str):
                        try:
                            meta = json.loads(meta)
                        except Exception:
                            meta = {}

                    filename = meta.get("filename") or f"Document_{doc_id}"

                    if not _add_line(f"[{doc_id}] {filename}"):
                        break

                    if toc_detail_level == "micro":
                        continue

                    if toc_detail_level in ("standard", "full"):
                        topics = meta.get("topics", [])
                        entities = meta.get("entities", [])
                        kw_limit = 5 if toc_detail_level == "standard" else 10
                        keywords = list(set(topics + entities))[:kw_limit]
                        if keywords and not _add_line(f"  Keywords: {', '.join(keywords)}"):
                            break

                    if content and toc_detail_level in ("standard", "full"):
                        valid_lines = [ln.strip() for ln in content.split("\\n")][:500]
                        show_h2 = toc_detail_level == "full" and idx < 5
                        show_bold = toc_detail_level == "full" and idx < 5
                        h_limit = 5 if toc_detail_level == "standard" else 25
                        h_count = 0

                        for ln in valid_lines:
                            if h_count >= h_limit:
                                break
                            is_h1 = ln.startswith("# ")
                            is_h2 = ln.startswith("## ") or ln.startswith("### ")

                            if is_h1 or (is_h2 and show_h2):
                                if not _add_line(f"  {ln}"):
                                    break
                                h_count += 1

                            if show_bold and "**" in ln and not ln.startswith("#"):
                                bolds = re.findall(r"\\*\\*([^*]+)\\*\\*", ln)
                                if bolds:
                                    if not _add_line(f"  * Highlights: {', '.join(bolds[:3])}"):
                                        break
                                    h_count += 1

                if toc_detail_level == "full" and _used_chars < _budget_chars * 0.8:
                    stmt_all = text(
                        """
                        SELECT id, meta->>'filename' as fname
                        FROM rag_documents
                        WHERE namespace {op} :ns AND parent_doc_id = -1
                        LIMIT 200
                    """.replace("{op}", op)
                    )
                    res_all = conn.execute(stmt_all, {"ns": ns_val}).fetchall()
                    if res_all:
                        _add_line(f"\\n[ INVENTORY: {len(res_all)} Total Files ]")
                        for r in res_all:
                            nm = r.fname or "Unknown"
                            if str(r.id) not in unique_doc_ids and not _add_line(
                                f"  - [{r.id}] {nm}"
                            ):
                                break

            return "\\n".join(toc_lines)
        except Exception as e:
            agent_logger.error(f"Error in DB TOC: {e}")
            return ""

    _result = await asyncio.to_thread(_build_adaptive_toc)
    _toc_cache_put(_cache_key, _result)
    return _result
