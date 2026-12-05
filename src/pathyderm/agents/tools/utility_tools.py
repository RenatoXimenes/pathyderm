import logging
import re

from pathyderm.generation.citations.citation_logging import (
    log_citation_event,
)

from .registry import register_tool

agent_logger = logging.getLogger("PathRAG_Agent")


@register_tool("record_findings")
async def _tool_record_findings(kwargs, memory=None) -> str:
    """Record findings — Manus ACCE-inspired active memory.

    Lets the agent intentionally store discovered facts in the session scratchpad.
    Facts survive tool result compaction and are always visible in <agent-memory>.
    """
    facts = kwargs.get("facts", [])
    # CRITICAL GUARD: LLMs sometimes serialize the array as a JSON string inside the argument.
    if isinstance(facts, str):
        import json

        try:
            parsed = json.loads(facts)
            if isinstance(parsed, list):
                facts = parsed
            else:
                facts = [facts]
        except json.JSONDecodeError:
            facts = [facts] if facts.strip() else []
    if not facts:
        return "No facts provided."

    if memory is None:
        return "Internal error: session memory not available."

    existing = set(memory.scratchpad.get("discovered_facts", []))
    added = 0

    def _rewrite_id(match):
        raw_id = match.group(1)  # e.g. doc-2464 or 2464
        name = None
        if hasattr(memory, "source_registry") and memory.source_registry:
            for v in memory.source_registry:
                # v is a SourceRecord
                if (
                    str(getattr(v, "document_id", "")) == raw_id
                    or str(getattr(v, "id", "")) == raw_id
                    or str(getattr(v, "full_doc_id", "")) == raw_id
                    or f"doc-{getattr(v, 'document_id', '')}" == raw_id
                ):
                    name = getattr(v, "filename", None) or getattr(v, "source_filename", None)
                    break
        if name:
            return f"[{name} (doc-{raw_id.replace('doc-', '')})]"
        return match.group(0)

    for fact in facts:
        fact_clean = str(fact).strip()

        # Rewrite IDs to Human-Readable Formats for Facts
        # This solves the UX issue where UI just shows [id_doc:doc-2464] randomly
        fact_clean = re.sub(r"\[id_doc:([^\]|]+)(?:\|[^\]]+)?\]", _rewrite_id, fact_clean)
        fact_clean = re.sub(r"\[(?:doc-)([^\]|]+)(?:\|[^\]]+)?\]", _rewrite_id, fact_clean)

        if not fact_clean or fact_clean in existing:
            continue
        memory.scratchpad["discovered_facts"].append(fact_clean)
        existing.add(fact_clean)
        added += 1

        # Extract and track doc IDs from citation markers [E...] and our rewritten (doc-XXX)
        # Ex: [E42|ln:10] -> 42 or [Filename (doc-2464)] -> doc-2464
        id_matches = re.findall(r"\[(?:E)([^|\]]+)", fact_clean)
        # Also catch the rewritten (doc-XXX)
        id_matches += re.findall(r"\(doc-([^)]+)\)", fact_clean)

        for doc_id in id_matches:
            if doc_id not in memory.scratchpad.get("valid_document_ids", []):
                memory.scratchpad.setdefault("valid_document_ids", []).append(doc_id)
                # Ensure the full doc- prefix is added if missing
                if (
                    not doc_id.startswith("doc-")
                    and f"doc-{doc_id}" not in memory.scratchpad["valid_document_ids"]
                ):
                    memory.scratchpad["valid_document_ids"].append(f"doc-{doc_id}")

    # Cap at 100 facts to align with L2 merge and CoT distillation limits
    if len(memory.scratchpad["discovered_facts"]) > 100:
        memory.scratchpad["discovered_facts"] = memory.scratchpad["discovered_facts"][-100:]

    total = len(memory.scratchpad["discovered_facts"])
    agent_logger.info(f"[record_findings] +{added} facts recorded (total: {total})")
    log_citation_event(
        "record_findings_update",
        added=added,
        total=total,
        added_facts=facts,
        tracked_valid_ids=memory.scratchpad.get("valid_document_ids", []),
    )
    return f"✅ {added} facts recorded in memory ({total} total). They will be preserved even if tool results are compacted."


@register_tool("manage_todos")
async def _tool_manage_todos(kwargs, memory=None) -> str:
    """Runs the update of the agent task list (TodoWrite pattern)."""
    todos = kwargs.get("todos", [])
    if memory is None:
        return "Error: session memory unavailable for task management."

    result = memory.update_todos(todos)

    # LLM feedback counters
    pending = sum(1 for t in memory.todos if t.get("status") == "pending")
    in_prog = sum(1 for t in memory.todos if t.get("status") == "in_progress")
    completed = sum(1 for t in todos if t.get("status") == "completed")

    agent_logger.info(
        f"[TodoWrite] List updated: {pending} pending, {in_prog} in progress, {completed} completed."
    )

    return f"{result} Pending: {pending} | In progress: {in_prog} | Completed this turn: {completed}. Proceed with the pending tasks."


# Simple cache in memory with TTL 15 minutes
_web_fetch_cache: dict[str, tuple[float, str]] = {}
_WEB_FETCH_CACHE_TTL = 900  # 15 minutes
_WEB_FETCH_MAX_CHARS = 8000
_WEB_FETCH_CACHE_MAX = 256  # hard cap against unlimited growth


@register_tool("web_fetch")
async def _tool_web_fetch(kwargs: dict) -> str:
    """Fetch content from a URL and convert it to markdown."""
    import time as _time

    url = kwargs.get("url", "").strip()
    if not url:
        return "[Error] URL not provided."

    if not url.startswith(("http://", "https://")):
        return f"[Error] Invalid URL: '{url}'. Use the full format (https://...)."

    # Check cache
    now = _time.time()
    if url in _web_fetch_cache:
        cached_time, cached_content = _web_fetch_cache[url]
        if now - cached_time < _WEB_FETCH_CACHE_TTL:
            agent_logger.info(f"[web_fetch] Cache hit for {url}")
            return cached_content

    try:
        import aiohttp
        import html2text

        timeout = aiohttp.ClientTimeout(total=15)
        headers = {
            "User-Agent": "PathRAG-Agent/1.0 (Research Bot)",
            "Accept": "text/html,application/xhtml+xml",
        }

        async with (
            aiohttp.ClientSession(timeout=timeout, headers=headers) as session,
            session.get(url) as response,
        ):
            if response.status != 200:
                return f"[Error] HTTP {response.status} when accessing {url}"

            content_type = response.headers.get("Content-Type", "")
            if "text/html" not in content_type and "application/xhtml" not in content_type:
                return f"[Error] Unsupported content type: {content_type}"

            html = await response.text(errors="replace")

        # Convert HTML → Markdown
        converter = html2text.HTML2Text()
        converter.ignore_links = False
        converter.ignore_images = True
        converter.body_width = 0  # Disable word wrapping.
        converter.ignore_emphasis = False

        markdown = converter.handle(html)

        # Truncate if too long
        if len(markdown) > _WEB_FETCH_MAX_CHARS:
            markdown = markdown[:_WEB_FETCH_MAX_CHARS]
            markdown += "\n\n[...content truncated]"

        # Tag as external source
        result = (
            f"[⚠️ EXTERNAL SOURCE - not verifiable by the RAG]\n"
            f"URL: {url}\n"
            f"---\n"
            f"{markdown}\n"
            f"---\n"
            f"[WARNING: This content is external. DO NOT use [E0] to cite it. "
            f"If you need to reference it, use [web:{url}]]"
        )

        # Cleans expired cache entries (lazy cleanup) before inserting
        expired = [k for k, (t, _) in _web_fetch_cache.items() if now - t > _WEB_FETCH_CACHE_TTL]
        for k in expired:
            del _web_fetch_cache[k]

        # Hard cap: evict oldest (FIFO) if still crossing the limit
        while len(_web_fetch_cache) >= _WEB_FETCH_CACHE_MAX:
            _web_fetch_cache.pop(next(iter(_web_fetch_cache)))

        _web_fetch_cache[url] = (now, result)

        agent_logger.info(f"[web_fetch] Success: {url} → {len(markdown)} chars")
        return result

    except ImportError:
        return "[Error] Dependencies not installed: pip install aiohttp html2text"
    except Exception as e:
        agent_logger.warning(f"[web_fetch] Failed to fetch {url}: {e}")
        return f"[Error] Failed to fetch URL: {e!s}"


@register_tool("intuition_exploration")
async def _tool_intuition_exploration(kwargs, global_config) -> str:

    from pathyderm.llm.openai import _get_openai_async_client

    topic = kwargs.get("topic", "")
    if not topic.strip():
        return "Error: topic is required for exploration."

    agent_logger.info(f"[intuition_exploration] Exploring concept: {topic}")

    # Model resolution from Settings only (no hardcoded fallbacks)
    addon = global_config.get("addon_params", {})
    model_str = (
        global_config.get("worker_agent_model")
        or addon.get("worker_agent_model")
        or global_config.get("llm_model_name")
    )
    if not model_str:
        return "Error: No model configured in Settings."

    pvd = "openai"
    distill_model = model_str
    if ":" in model_str:
        pvd, distill_model = model_str.split(":", 1)
    elif "gemini" in model_str.lower():
        pvd = "gemini"

    # API Key from Settings only (no env var fallbacks)
    kw_keys = global_config.get("keyword_extraction_api_keys") or addon.get(
        "keyword_extraction_api_keys", {}
    )
    api_key_val = kw_keys.get(pvd)
    base_url_val = None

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
        "openai": "https://api.openai.com/v1",
        "openai_oauth": "https://api.openai.com/v1",
    }
    base_url_val = _provider_urls.get(pvd)
    if not base_url_val:
        llm_kwargs = global_config.get("llm_model_kwargs", {}) or {}
        base_url_val = llm_kwargs.get("base_url") or llm_kwargs.get("api_base")

    # For local llama.cpp without API key needed, don't fail immediately, wait for base_url
    if not api_key_val and not base_url_val and "localhost" not in str(base_url_val):
        pass  # Let it fail downstream if really empty and not localhost

    try:
        if "gemini-oauth" in pvd:
            from pathyderm.llm.gemini_oauth_agent import get_gemini_oauth_agent_client

            client = get_gemini_oauth_agent_client()
        else:
            client = _get_openai_async_client(api_key=api_key_val or "local", base_url=base_url_val)

        system_prompt = (
            "You are the Rational Intuition (HyDE) of a document-investigating AI.\n"
            "Your role is to break the 'Semantic Gap'. The agent called you with a question."
            "Frequently, documents contain technical, bureaucratic or very direct jargon, instead of the umbrella or abstract concepts given in the Topic.\n"
            "Given the topic provided by the investigating AI:\n"
            "1. Create a quick hypothesis (2 or 3 sentences) of how the answer could be recorded in a real-world document in a corporate or technical setting.\n"
            "2. Provide a 'Bag of Words': List exact words, crucial jargon, synonyms, hypothetical document names or strong related terms that would be essential to find this excerpt via lexical search.\n"
            "Deliver the answer directly, in a clean and direct way in markdown without introductions."
        )

        resp = await client.chat.completions.create(
            model=distill_model,
            messages=[
                {"role": "system", "content": system_prompt},
                {
                    "role": "user",
                    "content": f"Topic or question of the current investigation: {topic}",
                },
            ],
            temperature=0.8,
            max_tokens=600,
        )
        hypos = resp.choices[0].message.content
        return f"\n[INTUITIVE REASONING - HyDE]\n{hypos}\n\n-> ALERT: The information above came purely from *your latent artificial intelligence*, it was NOT extracted from any document in the database. Use the valuable jargon, hooks and term blocks you just generated to feed and refine your next structured `keyword_search` or `grep_search_db`, making sure you do not miss documents due to semantic gap issues.\n"
    except Exception as e:
        return f"[Error in intuitive exploration: {e!s}]"
