import logging

from .document_tools import _tool_distill_context, _tool_read_document
from .registry import register_tool
from .utils import _normalize_doc_id

agent_logger = logging.getLogger("PathRAG_Agent")


@register_tool("sql_query")
async def _tool_sql_query(kwargs, namespace: str) -> str:
    query = kwargs.get("query", "")
    lower_q = query.lower().strip()

    if not lower_q.startswith("select"):
        return "PERMISSION DENIED: Only read queries (SELECT) are allowed."

    forbidden_tables = ["pg_shadow", "pg_roles", "pg_authid", "users", "api_keys"]
    if any(ft in lower_q for ft in forbidden_tables):
        return "PERMISSION DENIED: You cannot access system tables or critical authentication data."

    tenant_tables = ["rag_documents", "graph_nodes", "graph_edges", "chunk_embeddings"]
    if any(tt in lower_q for tt in tenant_tables):
        # Multitenant Protection: Force agent to consult only active namespace
        ns_clean = namespace[:-1] + "%" if namespace.endswith("_*") else namespace
        if ns_clean not in query and namespace not in query:
            return (
                f"MULTITENANT ERROR: Security blocked the query because it exposes inter-tenant data. "
                f"You MUST explicitly filter by adding: WHERE namespace = '{namespace}' "
                f"(or LIKE '{ns_clean}' if it ends with a star). Rewrite the query."
            )

    import asyncio

    def _run_sql():
        from sqlalchemy import text

        from pathyderm.db.orm import engine

        try:
            with engine.connect() as conn:
                res = conn.execute(text(query))
                rows = [dict(r._mapping) for r in res.fetchmany(50)]  # Hard cap on rows
                agent_logger.info(
                    f"Running isolated SQL query. Rows capped at 50: {len(rows)}"
                )
                import json

                return json.dumps(rows, default=str)
        except Exception as e:
            agent_logger.error(f"Error running SQL query: {e!s}", exc_info=True)
            return f"Syntax or database error: {e!s}"

    return await asyncio.to_thread(_run_sql)


@register_tool("run_python")
async def _tool_run_python(kwargs, rag_instance, global_config, memory=None) -> str:
    """Execute Python code in a secure sandbox with pre-loaded documents.

    The sandbox blocks: imports, filesystem, network, shell, dangerous builtins.
    Documents are pre-loaded from the DB and injected as variables.
    """
    import asyncio
    import os

    if os.getenv("ENABLE_CODE_EXECUTION", "false").strip().lower() not in (
        "1",
        "true",
        "yes",
    ):
        return (
            "run_python is disabled on this deployment. "
            "Set ENABLE_CODE_EXECUTION=true to enable it (see SECURITY.md)."
        )

    code = kwargs.get("code", "")
    document_ids = kwargs.get("document_ids", [])

    if not code or not code.strip():
        return "Error: no code provided."

    agent_logger.info(
        f"[run_python] Executing code ({len(code)} chars, {len(document_ids)} docs)"
    )

    # --- Pre-load documents from DB ---
    documents: dict[str, str] = {}

    if document_ids:
        # Read up to 150 documents to avoid timeout/memory issues, lifting the limit of 10.
        target_ids = document_ids[:150]
    elif memory and memory.source_registry:
        # Auto-load recent documents from SourceRegistry
        target_ids = [record.document_id for record in list(memory.source_registry)[:30]]
    else:
        target_ids = []

    if target_ids:
        # Read in asynchronous batches so as not to exhaust the SQL pool
        batch_size = 20
        for i in range(0, len(target_ids), batch_size):
            batch = target_ids[i : i + batch_size]
            tasks = []
            for doc_id in batch:
                doc_id_str = _normalize_doc_id(str(doc_id))
                tasks.append(
                    _tool_read_document(
                        {"document_id": doc_id_str, "limit_tokens": 50000},
                        rag_instance,
                        memory,
                    )
                )
            results = await asyncio.gather(*tasks, return_exceptions=True)

            for doc_id, res in zip(batch, results):
                if isinstance(res, Exception):
                    agent_logger.warning(f"[run_python] Failed to load doc {doc_id}: {res}")
                elif res and not res.startswith("Erro"):
                    documents[_normalize_doc_id(str(doc_id))] = res

    # --- Sub Query Bridge (Map-Reduce inside Sandbox) ---
    # Allows sandbox to use LLM (via _tool_distill_context) to read code slices
    main_loop = asyncio.get_running_loop()

    def sub_query_bridge(prompt: str, context: str) -> str:
        # Wrapper running on sandbox synchronous thread but calling LLM async
        async def _do_sub_query():
            try:
                result = await _tool_distill_context(
                    {"document_id": "sandbox_temp", "foco": prompt},
                    rag_instance,
                    global_config,
                    None,
                )
                return result
            except Exception as e:
                return f"[sub_query error: {e!s}]"

        # Hack to _tool_distill_context accept raw text instead of reading from DB:
        # We just need to simulate a document
        pass  # The real distill_context reads from DB. We need a faster standalone prompt here!

        async def _do_sub_query_direct():

            from pathyderm.llm.openai import _get_openai_async_client

            addon = global_config.get("addon_params", {})
            # Strictly respects the 3 layers of the system (Layer 3 -> Layer 2 -> Layer 1)
            model_str = (
                global_config.get("keyword_extraction_model")
                or addon.get("keyword_extraction_model")
                or global_config.get("worker_agent_model")
                or addon.get("worker_agent_model")
                or global_config.get("llm_model_name")
                or "gpt-4o-mini"
            )

            pvd = "openai"
            distill_model = model_str
            if ":" in model_str:
                pvd, distill_model = model_str.split(":", 1)
            else:
                llm_kwargs = global_config.get("llm_model_kwargs", {}) or {}
                pvd = str(llm_kwargs.get("provider", "openai")).lower()

            kw_keys = global_config.get("keyword_extraction_api_keys") or addon.get(
                "keyword_extraction_api_keys", {}
            )
            api_key_val = kw_keys.get(pvd)
            base_url_val = None

            # API key from Settings only (no env var fallbacks)
            if not api_key_val:
                llm_kwargs = global_config.get("llm_model_kwargs", {}) or {}
                api_key_val = llm_kwargs.get("api_key", "")

            # Base URL: canonical provider endpoints or inherited from Settings
            _provider_urls = {
                "openrouter": "https://openrouter.ai/api/v1",
                "deepseek": "https://api.deepseek.com/v1",
                "gemini": "https://generativelanguage.googleapis.com/v1beta/openai/",
                "google_oauth": "https://generativelanguage.googleapis.com/v1beta/openai/",
                "deepinfra": "https://api.deepinfra.com/v1/openai",
                "mimo": "https://api.xiaomimimo.com/v1",
                "moonshot": "https://api.moonshot.cn/v1",
                "huggingface": "https://api-inference.huggingface.co/v1",
                "openai": "https://api.openai.com/v1",
                "openai_oauth": "https://api.openai.com/v1",
            }
            base_url_val = _provider_urls.get(pvd)
            if not base_url_val:
                llm_kwargs = global_config.get("llm_model_kwargs", {}) or {}
                base_url_val = llm_kwargs.get("base_url")

            client = _get_openai_async_client(api_key_val, base_url_val, 30.0)

            messages = [
                {
                    "role": "system",
                    "content": "You are an analytical sub-agent. Answer the question quickly and directly based EXCLUSIVELY on the provided context.",
                },
                {
                    "role": "user",
                    "content": f"Context:\n{context}\n\nQuestion/Command: {prompt}",
                },
            ]
            resp = await client.chat.completions.create(
                model=distill_model, messages=messages, temperature=0.0, max_tokens=2000
            )
            return resp.choices[0].message.content

        fut = asyncio.run_coroutine_threadsafe(_do_sub_query_direct(), main_loop)
        return fut.result(timeout=25.0)

    # --- Execute in sandbox ---
    from pathyderm.agents.sandbox import execute_sandboxed, format_sandbox_result

    # Run sandbox in thread to avoid blocking the event loop
    result = await asyncio.to_thread(
        execute_sandboxed,
        code=code,
        documents=documents,
        variables={"sub_query": sub_query_bridge},
        timeout=30,
    )

    # --- Track in memory ---
    if memory is not None:
        memory.scratchpad.setdefault("code_executions", [])
        memory.scratchpad["code_executions"].append(
            {
                "code_preview": code[:200],
                "status": result.get("status"),
                "duration_s": result.get("duration_s"),
                "docs_loaded": len(documents),
            }
        )

    formatted = format_sandbox_result(result)
    agent_logger.info(
        f"[run_python] Result: {result.get('status')} in {result.get('duration_s', 0):.2f}s"
    )

    # "Claude Code Style" Semantic Augmentation to prevent empty sandbox loops
    if len(documents) == 0:
        formatted += (
            "\n\n[SYSTEM NOTE: docs_loaded=0. CRITICAL ERROR: You called run_python WITHOUT loading documents! "
            "The `docs` variable was left empty `{}` and the script processed nothing.\n"
            "MANDATORY ACTION: Call run_python AGAIN, this time passing explicit document_ids. "
            "You must obtain the IDs of the relevant documents using other search tools FIRST, "
            "and then pass them in the `document_ids` parameter. "
            "DO NOT abandon run_python — FIX the call and try again.]"
        )
        agent_logger.warning("[run_python] System Note appended: docs_loaded=0.")

    # When the code gave execution error, encourage retry with correction
    if result.get("status") == "error":
        formatted += (
            "\n\n[SYSTEM NOTE: The Python code failed with an error. "
            "MANDATORY ACTION: Read the error message above, FIX the code, and call run_python AGAIN. "
            "Common errors: NameError (undefined variable), SyntaxError (quotes/parentheses), "
            "KeyError (nonexistent key in docs). "
            "DO NOT abandon run_python after an error — FIX the code and try again.]"
        )
        agent_logger.warning("[run_python] System Note appended: code with error.")

    return formatted
