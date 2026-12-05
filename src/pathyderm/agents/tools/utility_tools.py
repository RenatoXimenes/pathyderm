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
        return "Nenhum fato fornecido."

    if memory is None:
        return "Erro interno: memória de sessão não disponível."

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
    agent_logger.info(f"[record_findings] +{added} fatos registrados (total: {total})")
    log_citation_event(
        "record_findings_update",
        added=added,
        total=total,
        added_facts=facts,
        tracked_valid_ids=memory.scratchpad.get("valid_document_ids", []),
    )
    return f"✅ {added} fatos registrados na memória ({total} total). Eles serão preservados mesmo que resultados de ferramentas sejam compactados."


@register_tool("manage_todos")
async def _tool_manage_todos(kwargs, memory=None) -> str:
    """Runs the update of the agent task list (TodoWrite pattern)."""
    todos = kwargs.get("todos", [])
    if memory is None:
        return "Erro: memória de sessão indisponível para gerenciamento de tarefas."

    result = memory.update_todos(todos)

    # LLM feedback counters
    pending = sum(1 for t in memory.todos if t.get("status") == "pending")
    in_prog = sum(1 for t in memory.todos if t.get("status") == "in_progress")
    completed = sum(1 for t in todos if t.get("status") == "completed")

    agent_logger.info(
        f"[TodoWrite] Lista atualizada: {pending} pendentes, {in_prog} em progresso, {completed} concluídos."
    )

    return f"{result} Pendentes: {pending} | Em progresso: {in_prog} | Concluídos neste turno: {completed}. Prossiga com as tarefas pendentes."


# Simple cache in memory with TTL 15 minutes
_web_fetch_cache: dict[str, tuple[float, str]] = {}
_WEB_FETCH_CACHE_TTL = 900  # 15 minutos
_WEB_FETCH_MAX_CHARS = 8000
_WEB_FETCH_CACHE_MAX = 256  # hard cap against unlimited growth


@register_tool("web_fetch")
async def _tool_web_fetch(kwargs: dict) -> str:
    """Search for content from a URL and convert to markdown."""
    import time as _time

    url = kwargs.get("url", "").strip()
    if not url:
        return "[Erro] URL não fornecida."

    if not url.startswith(("http://", "https://")):
        return f"[Erro] URL inválida: '{url}'. Use formato completo (https://...)."

    # Check cache
    now = _time.time()
    if url in _web_fetch_cache:
        cached_time, cached_content = _web_fetch_cache[url]
        if now - cached_time < _WEB_FETCH_CACHE_TTL:
            agent_logger.info(f"[web_fetch] Cache hit para {url}")
            return cached_content

    try:
        import aiohttp
        import html2text

        timeout = aiohttp.ClientTimeout(total=15)
        headers = {
            "User-Agent": "PathRAG-Agent/1.0 (Research Bot)",
            "Accept": "text/html,application/xhtml+xml",
        }

        async with aiohttp.ClientSession(timeout=timeout, headers=headers) as session:
            async with session.get(url) as response:
                if response.status != 200:
                    return f"[Erro] HTTP {response.status} ao acessar {url}"

                content_type = response.headers.get("Content-Type", "")
                if "text/html" not in content_type and "application/xhtml" not in content_type:
                    return f"[Erro] Tipo de conteúdo não suportado: {content_type}"

                html = await response.text(errors="replace")

        # Converte HTML → Markdown
        converter = html2text.HTML2Text()
        converter.ignore_links = False
        converter.ignore_images = True
        converter.body_width = 0  # Disable word wrapping.
        converter.ignore_emphasis = False

        markdown = converter.handle(html)

        # Trunca if too long
        if len(markdown) > _WEB_FETCH_MAX_CHARS:
            markdown = markdown[:_WEB_FETCH_MAX_CHARS]
            markdown += "\n\n[...conteúdo truncado]"

        # Tag as external source
        result = (
            f"[⚠️ FONTE EXTERNA - não-verificável pelo RAG]\n"
            f"URL: {url}\n"
            f"---\n"
            f"{markdown}\n"
            f"---\n"
            f"[AVISO: Este conteúdo é externo. NÃO use [E0] para citá-lo. "
            f"Se precisar referenciar, use [web:{url}]]"
        )

        # Cleans expired cache entries (lazy cleanup) before inserting
        expired = [k for k, (t, _) in _web_fetch_cache.items() if now - t > _WEB_FETCH_CACHE_TTL]
        for k in expired:
            del _web_fetch_cache[k]

        # Hard cap: evict oldest (FIFO) if still crossing the limit
        while len(_web_fetch_cache) >= _WEB_FETCH_CACHE_MAX:
            _web_fetch_cache.pop(next(iter(_web_fetch_cache)))

        _web_fetch_cache[url] = (now, result)

        agent_logger.info(f"[web_fetch] Sucesso: {url} → {len(markdown)} chars")
        return result

    except ImportError:
        return "[Erro] Dependências não instaladas: pip install aiohttp html2text"
    except Exception as e:
        agent_logger.warning(f"[web_fetch] Falha ao buscar {url}: {e}")
        return f"[Erro] Falha ao buscar URL: {e!s}"


@register_tool("intuition_exploration")
async def _tool_intuition_exploration(kwargs, global_config) -> str:

    from pathyderm.llm.openai import _get_openai_async_client

    topic = kwargs.get("topic", "")
    if not topic.strip():
        return "Erro: topic é obrigatório para explorar."

    agent_logger.info(f"[intuition_exploration] Explorando conceito: {topic}")

    # Model resolution from Settings only (no hardcoded fallbacks)
    addon = global_config.get("addon_params", {})
    model_str = (
        global_config.get("worker_agent_model")
        or addon.get("worker_agent_model")
        or global_config.get("llm_model_name")
    )
    if not model_str:
        return "Erro: Nenhum modelo configurado nas Settings."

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
            "Você é a Intuição Racional (HyDE) de uma IA investigadora de documentos.\n"
            "Sua função é quebrar o 'Gap Semântico'. O agente chamou você com uma dúvida."
            "Freqüentemente, os documentos contêm jargões técnicos, burocráticos ou muito diretos, em vez dos conceitos guarda-chuva ou abstratos informados no Tópico.\n"
            "Dado o tópico fornecido pela IA investigadora:\n"
            "1. Crie uma hipótese rápida (2 ou 3 frases) de como a resposta poderia estar registrada em um documento do mundo real em um ambiente corporativo ou técnico.\n"
            "2. Forneça uma 'Bag of Words': Liste palavras exatas, jargões cruciais, sinônimos, nomes hipotéticos de documentos ou termos correlatos fortes que seriam essenciais para achar esse trecho via busca léxica.\n"
            "Entregue diretamente a resposta, de forma limpa e direta em markdown sem introduções."
        )

        resp = await client.chat.completions.create(
            model=distill_model,
            messages=[
                {"role": "system", "content": system_prompt},
                {"role": "user", "content": f"Tópico ou dúvida da investigação atual: {topic}"},
            ],
            temperature=0.8,
            max_tokens=600,
        )
        hypos = resp.choices[0].message.content
        return f"\n[RACIOCÍNIO INTUITIVO - HyDE]\n{hypos}\n\n-> ALERTA: As informações acima vieram puramente da *sua inteligência artificial latente*, NÃO foram extraídas de nenhum documento do banco. Use os valiosos jargões, ganchos e blocos de termos que você acabou de gerar para alimentar e refinar seu próximo `keyword_search` estruturado ou `grep_search_db`, garantindo que não perca os documentos por questões de lacuna semântica.\n"
    except Exception as e:
        return f"[Erro na exploração intuitiva: {e!s}]"
