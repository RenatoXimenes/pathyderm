import asyncio
import datetime
import json
import logging
import os
import uuid as uuid_pkg
from typing import Any

from fastapi import APIRouter, Depends, File, HTTPException, UploadFile
from fastapi.responses import StreamingResponse
from sqlalchemy.orm import Session

from pathyderm.api.auth.jwt_handler import get_current_active_user
from pathyderm.api.features.rag_manager import get_user_rag_instance
from pathyderm.db.orm import (
    Chat,
    Document,
    Folder,
    Thread,
    User,
    UserSettings,
    get_db,
)
from pathyderm.generation.citations.citation_logging import (
    log_citation_event,
    summarize_source_item,
)

from .schemas import (
    ChatCreate,
    ChatList,
    NamespaceMemoryUpdate,
    NamespaceMemoryView,
    ThreadCreate,
    ThreadList,
    ThreadResponse,
    ThreadWithChats,
)

logger = logging.getLogger(__name__)


# ---------------------------------------------------------------------------
# Chit-chat / greeting detection -- skip RAG retrieval for trivial messages
# ---------------------------------------------------------------------------
import re

_CHIT_CHAT_PATTERN = re.compile(
    r"""^
    (?:
        # Greetings (PT/EN)
        (?:ol\u00e1|oi|hey|hi|hello|e a\u00ed|e ai|salve|fala|boa\s+(?:tarde|noite|manh\u00e3)|bom\s+(?:dia|dia!)|good\s+(?:morning|afternoon|evening|night))
        # Optionally followed by name/emoji/punctuation but NO question words or request verbs
        (?:[\s!,.?\u2019\u2018]*(?:[A-Z\u00C0-\u00FF][a-z\u00C0-\u00FF]+|\U0001F600-\U0001FFFF|\U00002702-\U000027B0))*
    |   # Simple acknowledgments
        (?:ok|okay|tudo\s+bem|tudo\s+bom|tudo\s+certo|claro|beleza|entendido|obrigad[oa]|obg|vlw|valeu|thanks?|thank\s+you|ty)
    |   # Pure interjections
        (?:ah|oh|uau|uau!|nossa|caramba|que\s+\u00f3timo|legal|show)
    )
    [\s!,.?\U0001F600-\U0001FFFF]*$""",
    re.IGNORECASE | re.VERBOSE,
)


def is_chit_chat(message: str) -> bool:
    """Return True if the message is a simple greeting/chit-chat with no substantive query."""
    stripped = message.strip()
    if len(stripped) > 80:
        # Anything longer than a short greeting is almost certainly a real query
        return False
    # Must match the pattern AND not contain question/request signals
    if _CHIT_CHAT_PATTERN.match(stripped):
        # Extra safety: reject if it has a question mark AFTER the greeting
        # (e.g. "Good night, which applicant?" should NOT be chit-chat)
        question_signals = re.search(
            r"(?:qual|quem|como|quando|onde|por que|porque|gostaria|poderia|pode|me d[ie]|me fale|fale|explique|liste|mostre|busque|encontre|\?)",
            stripped,
            re.IGNORECASE,
        )
        return question_signals is None
    return False


_QUANTITATIVE_PATTERN = re.compile(
    r"""(?:^|\s)(?:
        quant[oa]s?                  # quantas, quantos, quanto
        | contagem                   # contagem
        | contar                     # contar
        | total\s+de                 # total de
        | n[uú]mero\s+de            # número de
        | how\s+many                 # English
        | count\s+of                 # English
        | liste\s+todos?             # liste todos/todas
        | liste\s+todas?
    )""",
    re.IGNORECASE | re.VERBOSE,
)


def is_quantitative_query(message: str) -> bool:
    """Return True if the message asks for counting or enumeration."""
    return bool(_QUANTITATIVE_PATTERN.search(message.strip()))


def _source_text_for_citation(item: dict) -> str:
    text = item.get("validation_content") or item.get("content") or item.get("content_preview")
    if text:
        return str(text)
    meta = item.get("meta") if isinstance(item.get("meta"), dict) else {}
    return str(meta.get("description") or meta.get("content") or "")


def _source_value(item: dict, *keys: str) -> Any:
    meta = item.get("meta") if isinstance(item.get("meta"), dict) else {}
    for key in keys:
        value = item.get(key)
        if value is None:
            value = meta.get(key)
        if value not in (None, ""):
            return value
    return None


def _source_registry_from_context(sources: list[dict]):
    """Build the citation injector registry from API context sources."""
    from pathyderm.generation.citations.source_registry import SourceRegistry

    registry = SourceRegistry()
    for item in sources or []:
        if not isinstance(item, dict):
            continue
        citation_id = _source_value(
            item,
            "citation_id",
            "id",
            "document_id",
            "doc_id",
            "full_doc_id",
            "chunk_id",
        )
        content_preview = _source_text_for_citation(item)
        if citation_id is None or not content_preview.strip():
            continue
        try:
            registry.add(
                document_id=str(citation_id),
                full_doc_id=str(_source_value(item, "full_doc_id") or ""),
                chunk_id=str(_source_value(item, "chunk_id") or ""),
                filename=str(_source_value(item, "filename", "source", "entity_name") or ""),
                content_preview=content_preview[:500],
                score=float(_source_value(item, "score") or 0.0),
                retriever="api_context",
                page=_source_value(item, "page_number", "page"),
                start_line=_source_value(item, "start_line"),
                end_line=_source_value(item, "end_line"),
                parent_doc_id=(str(_source_value(item, "parent_doc_id") or "") or None),
            )
        except Exception as exc:
            logger.debug("Skipping source for citation injection: %s", exc)
    return registry


async def _validate_and_enforce_citations(
    response_text: str,
    sources_list: list[dict],
    embedding_func=None,
) -> tuple[str, list[dict], dict]:
    """Validate citations and inject missing references for sourced answers."""
    from pathyderm.generation.citation_validator import validate_and_fix_citations

    fixed_text, corrections, metrics = await validate_and_fix_citations(
        response_text,
        sources_list,
        embedding_func=embedding_func,
    )

    if not fixed_text or not sources_list:
        return fixed_text, corrections, metrics

    try:
        from pathyderm.generation.citations.citation_injector import (
            compute_citation_recall,
            insert_citations_by_similarity,
        )

        registry = _source_registry_from_context(sources_list)
        if not registry:
            return fixed_text, corrections, metrics

        sentence_recall = compute_citation_recall(fixed_text, registry)
        if sentence_recall >= 1.0:
            return fixed_text, corrections, metrics

        injected_text, injected_count = insert_citations_by_similarity(
            fixed_text,
            registry,
        )
        if injected_count <= 0 or injected_text == fixed_text:
            return fixed_text, corrections, metrics

        fixed_text, post_corrections, metrics = await validate_and_fix_citations(
            injected_text,
            sources_list,
            embedding_func=embedding_func,
        )
        corrections = (
            (corrections or [])
            + [
                {
                    "status": "ragflow_injected",
                    "count": injected_count,
                    "reason": "API post-processing enforced citation coverage",
                }
            ]
            + (post_corrections or [])
        )
        log_citation_event(
            "api_citation_injection_applied",
            injected_count=injected_count,
            sentence_recall_before=round(sentence_recall, 3),
            metrics=metrics,
        )
    except Exception as exc:
        logger.warning("Citation injection failed (non-fatal): %s", exc)

    return fixed_text, corrections, metrics


# ---------------------------------------------------------------------------

router = APIRouter(prefix="/chats", tags=["Chats"], dependencies=[Depends(get_current_active_user)])


# Thread endpoints
@router.get("/threads", response_model=ThreadList)
async def get_threads(
    db: Session = Depends(get_db), current_user: User = Depends(get_current_active_user)
):
    """Get all chat threads for the current user"""
    threads = (
        db.query(Thread)
        .filter(Thread.user_id == current_user.id, Thread.is_deleted == False)
        .order_by(Thread.updated_at.desc())
        .all()
    )
    return {"threads": threads}


@router.post("/threads", response_model=ThreadResponse)
async def create_thread(
    thread: ThreadCreate = None,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_active_user),
):
    """Create a new chat thread"""
    if thread and thread.folder_id is not None:
        folder = (
            db.query(Folder)
            .filter(Folder.id == thread.folder_id, Folder.user_id == current_user.id)
            .first()
        )
        if not folder:
            raise HTTPException(status_code=403, detail="Folder not found or unauthorized")

    # Generate a unique UUID for the thread
    thread_uuid = str(uuid_pkg.uuid4())

    # Create thread record
    db_thread = Thread(
        uuid=thread_uuid,
        user_id=current_user.id,
        title=thread.title if thread and thread.title else "New Conversation",
        folder_id=thread.folder_id if thread else None,
    )
    db.add(db_thread)
    db.commit()
    db.refresh(db_thread)
    return db_thread


@router.get("/threads/{thread_uuid}", response_model=ThreadWithChats)
async def get_thread(
    thread_uuid: str,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_active_user),
):
    """Get a specific thread with all its chats"""
    thread = (
        db.query(Thread)
        .filter(
            Thread.uuid == thread_uuid,
            Thread.user_id == current_user.id,
            Thread.is_deleted == False,
        )
        .first()
    )

    if thread is None:
        raise HTTPException(status_code=404, detail="Thread not found")

    # Get all chats for this thread
    chats = (
        db.query(Chat)
        .filter(Chat.thread_id == thread.id, Chat.user_id == current_user.id)
        .order_by(Chat.created_at.asc())
        .all()
    )

    # Create response with thread and chats
    result = ThreadWithChats.model_validate(thread)
    result.chats = chats

    return result


@router.delete("/threads/{thread_uuid}", response_model=dict)
async def delete_thread(
    thread_uuid: str,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_active_user),
):
    """Mark a thread as deleted"""
    thread = (
        db.query(Thread)
        .filter(Thread.uuid == thread_uuid, Thread.user_id == current_user.id)
        .first()
    )

    if thread is None:
        raise HTTPException(status_code=404, detail="Thread not found")

    # Mark as deleted instead of actually deleting
    thread.is_deleted = True
    db.commit()

    return {"success": True, "message": "Thread deleted successfully"}


@router.put("/threads/{thread_uuid}", response_model=ThreadResponse)
async def update_thread(
    thread_uuid: str,
    thread_data: ThreadCreate,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_active_user),
):
    """Update a thread's title"""
    thread = (
        db.query(Thread)
        .filter(
            Thread.uuid == thread_uuid,
            Thread.user_id == current_user.id,
            Thread.is_deleted == False,
        )
        .first()
    )

    if thread is None:
        raise HTTPException(status_code=404, detail="Thread not found")

    # Update title
    if thread_data.title is not None:
        thread.title = thread_data.title

    # Update folder_id
    if thread_data.folder_id is not None:
        folder = (
            db.query(Folder)
            .filter(
                Folder.id == thread_data.folder_id,
                Folder.user_id == current_user.id,
            )
            .first()
        )
        if not folder:
            raise HTTPException(status_code=403, detail="Folder not found or unauthorized")

        thread.folder_id = thread_data.folder_id

    db.commit()
    db.refresh(thread)

    return thread


# Chat endpoints
@router.get("/", response_model=ChatList)
async def get_chats(
    db: Session = Depends(get_db), current_user: User = Depends(get_current_active_user)
):
    """Get all chats for the current user"""
    chats = db.query(Chat).filter(Chat.user_id == current_user.id).all()
    return {"chats": chats}


@router.get("/recent", response_model=ThreadList)
async def get_recent_threads(
    db: Session = Depends(get_db), current_user: User = Depends(get_current_active_user)
):
    """Get the 5 most recent chat threads for the current user"""
    recent_threads = (
        db.query(Thread)
        .filter(Thread.user_id == current_user.id, Thread.is_deleted == False)
        .order_by(Thread.updated_at.desc())
        .limit(5)
        .all()
    )

    return {"threads": recent_threads}


@router.post("/chat/{thread_uuid}")
async def create_chat(
    thread_uuid: str,
    chat: ChatCreate,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_active_user),
):
    """Create a new chat message and get a response (Streaming)"""
    try:
        logger.info(
            f"Received chat for thread {thread_uuid} with folder_id: {chat.folder_id}, vcd_mode: {chat.vcd_mode}"
        )
        # Validate message
        if not chat.message or not chat.message.strip():
            raise HTTPException(status_code=400, detail="Message cannot be empty")

        # Find or create thread
        thread_id = None
        thread = None
        if thread_uuid:
            # Use existing thread ID
            thread = (
                db.query(Thread)
                .filter(
                    Thread.uuid == thread_uuid,
                    Thread.user_id == current_user.id,
                    Thread.is_deleted == False,
                )
                .first()
            )

            if thread is None:
                raise HTTPException(status_code=404, detail="Thread not found")

            thread_id = thread.id

        # Search mode: "hybrid" (PathRAG graph+vector+BM25) or "naive" (vector+BM25 only)
        # Controlled by the "Grafo" toggle in the UI. Same mechanism as benchmark mode="rag".
        search_mode = "hybrid" if chat.graph_mode else "naive"

        # Get PathRAG instance configured with user's API settings

        logger.info(f"Getting RAG instance for user {current_user.id}")

        # Prepare overrides
        llm_override = {}
        if chat.llm_provider:
            llm_override["provider"] = chat.llm_provider
        if chat.model:
            llm_override["model"] = chat.model

        # Determine effective folder (request folder overrides thread folder)
        effective_folder_id = (
            chat.folder_id if chat.folder_id is not None else (thread.folder_id if thread else None)
        )

        # Determine namespace from folder_id
        namespace = str(effective_folder_id) if effective_folder_id else "root"

        rag = get_user_rag_instance(
            db, current_user.id, llm_override=llm_override, namespace=namespace
        )
        logger.info("RAG instance obtained successfully")

        # Query PathRAG
        # Get user settings for max_token_for_text_unit
        user_settings = (
            db.query(UserSettings).filter(UserSettings.user_id == current_user.id).first()
        )

        # IMPORTANT: chat.max_tokens = LLM generation limit (e.g. 100 response tokens).
        # max_token_for_text_unit = context retrieval budget (e.g., 4000 tokens de contexto).
        # These are DIFFERENT concepts and must NOT be mixed.
        max_tokens = chat.max_tokens  # For LLM generation (passed via llm_kwargs)

        # Context retrieval budget: Request > UserSettings > Default (4000)
        # Floor: minimum 2000 tokens to prevent misconfigured values from zeroing out retrieval
        if chat.max_token_for_text_unit:
            context_token_budget = chat.max_token_for_text_unit
        elif user_settings and user_settings.max_token_for_text_unit:
            context_token_budget = user_settings.max_token_for_text_unit
        else:
            context_token_budget = 4000
        context_token_budget = max(context_token_budget, 2000)

        # Determine actual model name for metadata
        used_model = chat.model
        if not used_model:
            used_model = (
                user_settings.model if user_settings and user_settings.model else "Not configured"
            )

        # If provider is custom and model is custom, try to get custom model name
        if (chat.llm_provider == "custom" and used_model == "custom") or (
            not chat.llm_provider
            and user_settings
            and user_settings.provider == "custom"
            and used_model == "custom"
        ):
            used_model = user_settings.custom_api_model or "Custom Local"

        # Prepare history messages
        history_messages = []
        if chat.history_limit and chat.history_limit > 0 and thread_id:
            recent_chats = (
                db.query(Chat)
                .filter(Chat.thread_id == thread_id)
                .filter(Chat.user_id == current_user.id)
                .order_by(Chat.created_at.desc())
                .limit(chat.history_limit * 2)
                .all()
            )
            recent_chats.reverse()
            for c in recent_chats:
                role = "user" if c.role == "user" else "assistant"
                content = c.message

                # --- Citation Sanitization (Multi-Turn Collision Prevention) ---
                # Strip [id_doc:X|...] tags from previous assistant answers.
                # These IDs are local sequential indices that change every turn;
                # keeping them causes the LLM to regurgitate stale pointers that
                # map to completely different documents in the current context.
                if role == "assistant" and content:
                    content = re.sub(r"\s*\[id_doc:[^\]]+\]", "", content)

                # --- Claude Code Memory Parity ---
                # Import memory context if present to give LLM continuity.
                # SKIP in Agent Mode: the agent has its own Postgres-backed
                # session_memory with canonical source_ids; injecting legacy
                # sequential IDs here causes cross-turn index corruption.
                if role == "assistant" and c.context and not getattr(chat, "agent_mode", False):
                    try:
                        ctx = json.loads(c.context)
                        sources = ctx.get("sources", [])
                        if sources:
                            # We limit the context size so it doesn't blow up the prompt
                            mem_str = "\n\n[System Internal Memory - Documentos Recuperados Anteriormente]:\n"
                            mem_str += "Abaixo estão trechos que você consultou para gerar esta resposta. Use-os internamente para manter continuidade caso o usuário faça perguntas de seguimento:\n"
                            for src in sources[:3]:  # Top 3 to avoid token limit overflow
                                doc_id = src.get("id", "?")
                                text = src.get("content", "")
                                if len(text) > 400:
                                    text = text[:400] + "..."
                                mem_str += f'<document id="{doc_id}">\n{text}\n</document>\n'

                            content = f"{content}{mem_str}"
                    except Exception as e:
                        logger.warning(f"Failed to parse history context: {e}")

                history_messages.append({"role": role, "content": content})

        # Create user message record immediately
        user_chat = Chat(
            user_id=current_user.id,
            thread_id=thread_id,
            role="user",
            message=chat.message,
        )

        db.add(user_chat)
        db.commit()
        db.refresh(user_chat)

        # Generator for streaming response
        async def event_generator():
            full_response_text = ""
            full_context_json = None
            system_chat_id = None

            def make_event(type_name: str, **kwargs):
                return json.dumps({"type": type_name, **kwargs}) + "\n"

            try:
                # Long context = RAG bypass (send all docs as context).
                # Own pipeline (long_context_query_stream) — not yet migrated
                # for Pipeline contract; it consumes directly.
                # Caminho RAG normal vai via pipelines.registry (legacy_bridge).
                from pathyderm.streaming.stream import long_context_query_stream

                # ---------- LONG CONTEXT MODE ----------
                if chat.long_context:
                    logger.info("Long Context mode enabled — fetching all document texts")

                    def _fetch_all_doc_texts():
                        doc_query = db.query(Document).filter(Document.user_id == current_user.id)
                        if chat.document_ids:
                            doc_query = doc_query.filter(
                                Document.id.in_([int(d) for d in chat.document_ids if d.isdigit()])
                            )
                        elif effective_folder_id is not None:
                            doc_query = doc_query.filter(Document.folder_id == effective_folder_id)
                        return doc_query.all()

                    docs = await asyncio.to_thread(_fetch_all_doc_texts)
                    documents_for_lc = []
                    for doc in docs:
                        content = doc.extracted_text or ""
                        if content:
                            documents_for_lc.append(
                                {
                                    "id": doc.id,
                                    "filename": doc.filename,
                                    "content": content,
                                }
                            )

                    if not documents_for_lc:
                        yield make_event(
                            "error",
                            content="No documents with extracted text are available for long-context mode.",
                        )
                        yield make_event("done")
                        return

                    lc_llm_kwargs = dict(rag.llm_model_kwargs or {})
                    lc_llm_kwargs["folder_id"] = effective_folder_id

                    lc_global_config = {
                        "llm_model_func": rag.llm_model_func,
                        "llm_model_max_token_size": rag.llm_model_max_token_size,
                        "tiktoken_model_name": rag.tiktoken_model_name,
                        "entity_summary_to_max_tokens": rag.entity_summary_to_max_tokens,
                        "addon_params": rag.addon_params,
                        "llm_model_kwargs": lc_llm_kwargs,
                        "llm_model_name": rag.llm_model_name,
                    }

                    # --- SAVE SYSTEM MESSAGE EARLY ---
                    def _create_system_chat_lc():
                        from pathyderm.db.orm import SessionLocal

                        with SessionLocal() as db_session:
                            local_system_chat = Chat(
                                user_id=current_user.id,
                                thread_id=thread_id,
                                role="system",
                                message="",  # Store empty initially
                                context=None,
                            )
                            db_session.add(local_system_chat)

                            if thread_id:
                                local_thread = (
                                    db_session.query(Thread).filter(Thread.id == thread_id).first()
                                )
                                if local_thread:
                                    if (
                                        local_thread.title in ["New Conversation", "New Chat"]
                                        or not local_thread.title
                                    ):
                                        local_thread.title = (
                                            chat.message[:50] + "..."
                                            if len(chat.message) > 50
                                            else chat.message
                                        )
                                    local_thread.updated_at = datetime.datetime.utcnow()

                            db_session.commit()
                            db_session.refresh(local_system_chat)
                            return local_system_chat.id

                    system_chat_id = await asyncio.to_thread(_create_system_chat_lc)
                    yield make_event("message_id", id=system_chat_id)

                    stream = long_context_query_stream(
                        query=chat.message,
                        documents=documents_for_lc,
                        global_config=lc_global_config,
                        history_messages=history_messages,
                        llm_kwargs=lc_llm_kwargs,
                    )

                    try:
                        async for event in stream:
                            yield event
                            try:
                                data = json.loads(event)
                                if data["type"] == "token":
                                    full_response_text += data["content"]
                                elif data["type"] == "context":
                                    full_context_json = json.dumps(
                                        {
                                            "sources": data["data"],
                                            "meta": {},
                                            "model": used_model,
                                        }
                                    )
                                elif data["type"] == "meta":
                                    if full_context_json:
                                        ctx = json.loads(full_context_json)
                                        if isinstance(ctx.get("meta"), dict) and isinstance(
                                            data.get("data"), dict
                                        ):
                                            ctx["meta"].update(data["data"])
                                        else:
                                            ctx["meta"] = data.get("data", {})
                                        full_context_json = json.dumps(ctx)
                            except:
                                pass
                    finally:
                        # Update the previously created system chat
                        original_response_text_lc = full_response_text

                        def _update_system_chat_lc():
                            from pathyderm.db.orm import SessionLocal

                            with SessionLocal() as db_session:
                                local_system_chat = (
                                    db_session.query(Chat).filter(Chat.id == system_chat_id).first()
                                )
                                if local_system_chat:
                                    local_system_chat.message = original_response_text_lc
                                    local_system_chat.context = full_context_json
                                    db_session.commit()

                        # Run in background thread to avoid blocking the asyncio event loop
                        # and to ensure execution even if the current task is cancelled
                        loop = asyncio.get_running_loop()
                        loop.run_in_executor(None, _update_system_chat_lc)

                    # --- CiteFix: Validate and correct citations (AFTER save) ---
                    if full_response_text and full_context_json:
                        try:
                            ctx = json.loads(full_context_json)
                            sources_list = ctx.get("sources", []) or []
                            # No mini-agents — embedding-only for speed
                            pre_citefix_text = full_response_text
                            (
                                fixed_text,
                                corrections,
                                metrics,
                            ) = await _validate_and_enforce_citations(
                                full_response_text,
                                sources_list,
                                embedding_func=rag.embedding_func,
                            )
                            text_changed = fixed_text != pre_citefix_text
                            full_response_text = fixed_text

                            if corrections or text_changed:
                                if corrections:
                                    logger.info(
                                        f"CiteFix (LC): {len(corrections)} citation(s) corrected"
                                    )
                                yield make_event(
                                    "citation_fix",
                                    corrections=corrections or [],
                                    text=fixed_text,
                                )

                                # Update DB with corrected text
                                saved_chat_id_lc = system_chat_id

                                def _update_citefix_lc():
                                    from pathyderm.db.orm import SessionLocal

                                    with SessionLocal() as db_session:
                                        chat_to_update = (
                                            db_session.query(Chat)
                                            .filter(Chat.id == saved_chat_id_lc)
                                            .first()
                                        )
                                        if chat_to_update:
                                            chat_to_update.message = fixed_text
                                            db_session.commit()

                                try:
                                    await asyncio.to_thread(_update_citefix_lc)
                                except Exception as e:
                                    logger.warning(f"CiteFix LC DB update failed (non-fatal): {e}")
                        except Exception as e:
                            logger.warning(f"CiteFix validation failed (non-fatal): {e}")

                    yield make_event("done")
                    return

                # ---------- NORMAL RAG MODE ----------

                llm_kwargs = dict(rag.llm_model_kwargs or {})
                llm_kwargs["folder_id"] = effective_folder_id
                llm_kwargs["thread_uuid"] = thread_uuid
                llm_kwargs["agent_mode"] = chat.agent_mode
                llm_kwargs["vcd_mode"] = chat.vcd_mode
                llm_kwargs["namespace"] = getattr(rag, "kb_namespace", "default")

                # Load Custom System Prompts
                from pathyderm.db.orm import SystemPrompt

                custom_prompts = (
                    db.query(SystemPrompt).filter(SystemPrompt.user_id == current_user.id).all()
                )
                sys_prompts_map = {p.name: p.content for p in custom_prompts}

                global_config = {
                    "system_prompts": sys_prompts_map,
                    "advanced_config": user_settings.advanced_config if user_settings else {},
                    "llm_model_func": rag.llm_model_func,
                    "llm_model_max_token_size": rag.llm_model_max_token_size,
                    "tiktoken_model_name": rag.tiktoken_model_name,
                    "entity_summary_to_max_tokens": rag.entity_summary_to_max_tokens,
                    "addon_params": rag.addon_params,
                    "llm_model_kwargs": llm_kwargs,
                    "llm_model_name": rag.llm_model_name,
                    "worker_agent_model": user_settings.worker_agent_model
                    if user_settings
                    else None,
                    "secondary_chat_model": user_settings.secondary_chat_model
                    if user_settings
                    else None,
                    "keyword_extraction_model": user_settings.keyword_extraction_model
                    if user_settings
                    else None,
                    "keyword_extraction_api_keys": {
                        "openai": user_settings.openai_api_key,
                        "deepseek": user_settings.deepseek_api_key,
                        "openrouter": user_settings.openrouter_api_key,
                        "deepinfra": user_settings.deepinfra_api_key,
                        "mimo": user_settings.mimo_api_key,
                        "custom": user_settings.custom_api_key,
                        "moonshot": user_settings.moonshot_api_key,
                        "anthropic": user_settings.anthropic_api_key,
                        "google_oauth": f"oauth:{user_settings.google_access_token}"
                        if user_settings.google_access_token
                        else None,
                        "openai_oauth": f"oauth:{user_settings.openai_access_token}:{user_settings.openai_account_id or ''}"
                        if user_settings.openai_access_token
                        else None,
                    }
                    if user_settings
                    else {},
                    "agent_max_iterations": (
                        (getattr(user_settings, "agent_max_iterations", 0) or 0)
                        if user_settings
                        else 0
                    ),
                    # Top-K and Token Budget: propagated for agent tools
                    "retrieval_top_k": (
                        (getattr(user_settings, "default_chat_chunks", None) or 15)
                        if user_settings
                        else 15
                    ),
                    "max_token_for_text_unit": context_token_budget,
                    "custom_api_base_url": user_settings.custom_api_base_url
                    if user_settings
                    else None,
                    "custom_api_key": user_settings.custom_api_key if user_settings else None,
                    # Graph mode toggle: propagated to agent tool_selector for gating pathrag_search
                    "graph_mode": chat.graph_mode,
                }

                # Determine effective top_k (skip RAG for chit-chat)
                _user_top_k = global_config.get("retrieval_top_k", 15)
                effective_top_k = chat.top_k or _user_top_k
                if is_chit_chat(chat.message):
                    effective_top_k = 0
                    logger.info(
                        f"Chit-chat detected — skipping RAG retrieval for message: {chat.message!r}"
                    )

                # Detect quantitative queries — emit suggestion for agent mode
                _is_quantitative = is_quantitative_query(chat.message)
                if _is_quantitative and not chat.agent_mode:
                    _suggestion_event = json.dumps(
                        {
                            "type": "suggestion",
                            "content": (
                                "💡 Dica: Para contagens e totais precisos, ative o modo "
                                "agente (🤖) que pode consultar o banco de dados diretamente "
                                "via SQL. A busca semântica mostra apenas uma amostra dos "
                                "documentos e pode não incluir todos os resultados."
                            ),
                        }
                    )
                    yield _suggestion_event + "\n"
                    logger.info(
                        f"Quantitative query detected — suggestion emitted for: {chat.message!r}"
                    )

                # --- SAVE SYSTEM MESSAGE EARLY ---
                def _create_system_chat():
                    from pathyderm.db.orm import SessionLocal

                    with SessionLocal() as db_session:
                        local_system_chat = Chat(
                            user_id=current_user.id,
                            thread_id=thread_id,
                            role="system",
                            message="",
                            context=None,
                        )
                        db_session.add(local_system_chat)

                        if thread_id:
                            local_thread = (
                                db_session.query(Thread).filter(Thread.id == thread_id).first()
                            )
                            if local_thread:
                                if (
                                    local_thread.title in ["New Conversation", "New Chat"]
                                    or not local_thread.title
                                ):
                                    local_thread.title = (
                                        chat.message[:50] + "..."
                                        if len(chat.message) > 50
                                        else chat.message
                                    )
                                local_thread.updated_at = datetime.datetime.utcnow()

                        db_session.commit()
                        db_session.refresh(local_system_chat)
                        return local_system_chat.id

                system_chat_id = await asyncio.to_thread(_create_system_chat)
                yield make_event("message_id", id=system_chat_id)

                _adv = global_config.get("addon_params", {})
                _q_kwargs = {
                    "mode": search_mode,
                    "max_token_for_text_unit": context_token_budget,
                    "history_messages": history_messages,
                    "top_k": effective_top_k,
                    "document_ids": chat.document_ids,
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
                    _q_kwargs["max_token_for_local_context"] = int(
                        _adv["max_token_for_local_context"]
                    )

                # Route via pipelines.registry (official post-Phase 0.6 path).
                # `legacy_bridge.kg_query_stream_via_registry` envolve o legado
                # kg_query_stream in Pipeline contract + filter lifecycle events
                # (Started/Final). Wire NDJSON 100% compat with direct call.
                # Manually validated in Phase 0.5 (response + OK quotes).
                from pathyderm.api.features.chats.legacy_bridge import (
                    kg_query_stream_via_registry,
                )

                stream = kg_query_stream_via_registry(
                    chat.message,
                    rag=rag,
                    history_messages=history_messages,
                    global_config=global_config,
                    q_kwargs=_q_kwargs,
                    trace_id=thread_uuid,
                )

                has_citation_fix = False

                try:
                    async for event in stream:
                        yield event

                        # Record Trace events to disk for agentic tracing visibility
                        try:
                            _trace_dir = "./logs/traces"
                            import os as _trace_os

                            _trace_os.makedirs(_trace_dir, exist_ok=True)
                            _trace_id = thread_uuid or "unknown"
                            with open(
                                f"{_trace_dir}/trace_{_trace_id}.jsonl", "a", encoding="utf-8"
                            ) as _tf:
                                _tf.write(event.strip() + "\n")
                        except Exception:
                            pass

                        # Accumulate response for saving
                        try:
                            data = json.loads(event)
                            if data["type"] == "token" and not has_citation_fix:
                                full_response_text += data["content"]
                            elif data["type"] == "citation_fix":
                                # Agent mode emits citation_fix with full corrected text.
                                # This is the definitive response — ignore any subsequent tokens
                                # to prevent text duplication (agent emits citation_fix THEN tokens).
                                cf_text = data.get("text", "")
                                if cf_text:
                                    full_response_text = cf_text
                                    has_citation_fix = True
                            elif data["type"] == "context":
                                # Save context structure
                                full_context_json = json.dumps(
                                    {
                                        "sources": data["data"],
                                        "meta": {},  # Will be updated by meta event
                                        "model": used_model,
                                    }
                                )
                            elif data["type"] == "meta":
                                if full_context_json:
                                    ctx = json.loads(full_context_json)
                                    if isinstance(ctx.get("meta"), dict) and isinstance(
                                        data.get("data"), dict
                                    ):
                                        ctx["meta"].update(data["data"])
                                    else:
                                        ctx["meta"] = data.get("data", {})
                                    full_context_json = json.dumps(ctx)
                        except:
                            pass
                finally:
                    original_response_text = full_response_text  # Keep original for save

                    # Update the previously created system chat
                    def _update_system_chat():
                        from pathyderm.db.orm import SessionLocal

                        with SessionLocal() as db_session:
                            local_system_chat = (
                                db_session.query(Chat).filter(Chat.id == system_chat_id).first()
                            )
                            if local_system_chat:
                                local_system_chat.message = original_response_text
                                local_system_chat.context = full_context_json
                                db_session.commit()

                    # Run in background thread to avoid blocking the asyncio event loop
                    # and to ensure execution even if the current task is cancelled
                    loop = asyncio.get_running_loop()
                    loop.run_in_executor(None, _update_system_chat)

                # --- CiteFix v2: Hybrid 5-Layer Citation Engine ---
                # Runs AFTER save so refresh won't lose the response
                if full_response_text and full_context_json:
                    try:
                        ctx = json.loads(full_context_json)
                        sources_list = ctx.get("sources", []) or []
                        # NOTE: Intentionally NOT passing fast_llm_func/main_llm_func.
                        # Mini-agent LLM calls were added in cb5cdb7 but cause extreme latency
                        # (2+ LLM calls per grey-zone citation). Using embedding-only approach
                        # (NLI-lite + lexical) is fast and sufficient for citation validation.
                        pre_citefix_text = full_response_text
                        (
                            fixed_text,
                            corrections,
                            metrics,
                        ) = await _validate_and_enforce_citations(
                            full_response_text,
                            sources_list,
                            embedding_func=rag.embedding_func,
                        )
                        text_changed = fixed_text != pre_citefix_text
                        full_response_text = fixed_text

                        if corrections:
                            logger.info(f"CiteFix: {len(corrections)} citation(s) corrected")

                        # Emit only when something actually changed.
                        if corrections or text_changed:
                            yield make_event(
                                "citation_fix",
                                corrections=corrections or [],
                                text=fixed_text,
                            )

                        if metrics.get("abstention_count", 0) > 0:
                            logger.warning(
                                f"CiteFix Abstention: {metrics.get('abstention_count')} paragraph(s) without citation support"
                            )

                        if metrics.get("recall", 1.0) < 0.7:
                            yield make_event("coverage_warning", data=metrics)

                        # Update DB with CiteFix-corrected text (non-blocking)
                        if fixed_text != original_response_text:
                            saved_chat_id = system_chat_id

                            def _update_citefix():
                                from pathyderm.db.orm import SessionLocal

                                with SessionLocal() as db_session:
                                    chat_to_update = (
                                        db_session.query(Chat)
                                        .filter(Chat.id == saved_chat_id)
                                        .first()
                                    )
                                    if chat_to_update:
                                        chat_to_update.message = fixed_text
                                        db_session.commit()
                                        logger.info(
                                            f"CiteFix: Updated chat {saved_chat_id} with corrected text"
                                        )

                            try:
                                await asyncio.to_thread(_update_citefix)
                            except Exception as e:
                                logger.warning(f"CiteFix DB update failed (non-fatal): {e}")

                    except Exception as e:
                        logger.warning(f"CiteFix validation failed (non-fatal): {e}")

                # Citation audit: record which source resolved each citation
                # in the final response text, for traceability.
                try:
                    import re as _re

                    _ctx = json.loads(full_context_json) if full_context_json else {}
                    _audit = []
                    for m in _re.finditer(
                        r"\[id_doc:([^\]|]+)\|pag:([^\]|]+)\|ln:([^\]]+)\]",
                        full_response_text,
                    ):
                        _did, _dp, _dln = m.group(1), m.group(2), m.group(3)
                        _audit.append(
                            {
                                "tag": m.group(0),
                                "doc_id": _did,
                                "page": _dp,
                                "lines": _dln,
                                "pos": m.start(),
                            }
                        )
                    if _audit and isinstance(_ctx, dict):
                        _ctx["citation_audit"] = _audit
                        full_context_json = json.dumps(_ctx)
                        log_citation_event(
                            "citation_audit_written",
                            chat_id=system_chat_id,
                            audit_count=len(_audit),
                        )
                except Exception:
                    pass

                yield make_event("done")

            except Exception as e:
                # Sort the exception into user-facing message before
                # to play for the UI. Avoid showing trash like
                # "RetryError[<Future at 0x… state=finished raised RateLimitError>]".
                from pathyderm.api.features.chats.error_messages import classify_error_message

                friendly_msg = classify_error_message(e)
                logger.error(
                    f"Error in stream generator: {e} | user-facing: {friendly_msg}",
                    exc_info=True,
                )
                yield make_event("error", content=friendly_msg)

                # Safeguard: ensure that everything that has been generated until the error is saved in DB
                def _update_system_chat_on_error():
                    if not system_chat_id:
                        return
                    from pathyderm.db.orm import SessionLocal

                    with SessionLocal() as db_session:
                        local_system_chat = (
                            db_session.query(Chat).filter(Chat.id == system_chat_id).first()
                        )
                        if local_system_chat:
                            # Saves friendly MESSAGE (not RetryError trash) on DB
                            # for the user to see something useful in the history by reopening the thread.
                            error_append = f"\n\n🚨 **[System Error]** {friendly_msg}"
                            local_system_chat.message = full_response_text + error_append
                            local_system_chat.context = full_context_json
                            db_session.commit()

                try:
                    await asyncio.to_thread(_update_system_chat_on_error)
                except Exception as db_e:
                    logger.error(f"Failed to update chat on error: {db_e}")

                yield make_event("done")

        return StreamingResponse(event_generator(), media_type="application/x-ndjson")

    except HTTPException:
        raise
    except Exception as e:
        logger.error(f"Unexpected error in create_chat: {e}", exc_info=True)
        raise HTTPException(status_code=500, detail=f"Unexpected error: {e!s}")


@router.post("/transcribe")
async def transcribe_audio(
    file: UploadFile = File(...),
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_active_user),
):
    """Receive an audio file and transcribe it to text using the user's STT model."""
    import tempfile

    from pathyderm.llm.openai import openai_transcribe_audio

    if not file or not file.filename:
        raise HTTPException(status_code=422, detail="No audio file provided.")

    settings = db.query(UserSettings).filter(UserSettings.user_id == current_user.id).first()
    if not settings:
        raise HTTPException(status_code=400, detail="User settings not found.")

    stt_model_raw = settings.stt_model or "openai:whisper-1"

    provider = "openai"
    model = stt_model_raw
    if ":" in stt_model_raw:
        parts = stt_model_raw.split(":", 1)
        provider = parts[0]
        model = parts[1]

    # Select correct api_key based on provider
    if provider == "openai":
        api_key = settings.openai_api_key or os.getenv("OPENAI_API_KEY")
        base_url = None
    elif provider == "groq":
        # Groq also uses OpenAI-compatible audio transcriptions
        api_key = settings.custom_api_key or os.getenv("GROQ_API_KEY")
        base_url = "https://api.groq.com/openai/v1"
    elif provider == "openrouter":
        api_key = settings.openrouter_api_key or os.getenv("OPENROUTER_API_KEY")
        base_url = "https://openrouter.ai/api/v1"
    else:
        # Fallback
        api_key = settings.custom_api_key or os.getenv("OPENAI_API_KEY")
        base_url = settings.custom_api_base_url

    # Save UploadFile to a temporary physical file
    with tempfile.NamedTemporaryFile(delete=False, suffix=".webm") as tmp:
        content = await file.read()
        tmp.write(content)
        tmp_path = tmp.name

    try:
        with open(tmp_path, "rb") as audio_file:
            transcript = await openai_transcribe_audio(
                audio_file=audio_file, model=model, api_key=api_key, base_url=base_url
            )
        return {"text": transcript}
    except Exception as e:
        logger.error(f"Error transcribing audio: {e}", exc_info=True)
        raise HTTPException(status_code=500, detail=f"Transcription failed: {e!s}")
    finally:
        if os.path.exists(tmp_path):
            os.remove(tmp_path)


@router.get("/citation-content/{chat_id}/{citation_index}", response_model=dict)
async def get_citation_content(
    chat_id: int,
    citation_index: str,
    filename: str | None = None,
    page: str | None = None,
    line: int | None = None,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_active_user),
):
    """Get the content of a specific citation from a chat message"""
    chat = db.query(Chat).filter(Chat.id == chat_id, Chat.user_id == current_user.id).first()

    if chat is None:
        raise HTTPException(status_code=404, detail="Chat message not found")

    # If the current chat has no context (e.g. Agent mode recalling past context),
    # find the most recent previous assistant chat in the same thread that does have context.
    context_to_use = chat.context

    if not context_to_use or context_to_use.strip() in ("", "[]", "{}"):
        if chat.thread_id:
            previous_chats = (
                db.query(Chat)
                .filter(
                    Chat.thread_id == chat.thread_id,
                    Chat.user_id == current_user.id,
                    Chat.id < chat.id,
                    Chat.context.isnot(None),
                )
                .order_by(Chat.id.desc())
                .all()
            )
            for prev_chat in previous_chats:
                if prev_chat.context and prev_chat.context.strip() not in (
                    "",
                    "[]",
                    "{}",
                ):
                    try:
                        parsed = json.loads(prev_chat.context)
                        # Check if it has actual sources
                        has_sources = False
                        if (
                            isinstance(parsed, dict) and "sources" in parsed and parsed["sources"]
                        ) or (isinstance(parsed, list) and parsed):
                            has_sources = True

                        if has_sources:
                            context_to_use = prev_chat.context
                            logger.info(f"Fallback to context from previous chat {prev_chat.id}")
                            break
                    except json.JSONDecodeError:
                        continue

    if not context_to_use or context_to_use.strip() in ("", "[]", "{}"):
        raise HTTPException(
            status_code=404,
            detail="No context found for this message or prior messages",
        )

    try:
        context_data = json.loads(context_to_use)

        # Handle new context structure {"sources": [...], "meta": {...}}
        if isinstance(context_data, dict) and "sources" in context_data:
            context_data = context_data["sources"]

        # Ensure context_data is a list
        if not isinstance(context_data, list):
            # Try to handle if it's a dict (though it should be a list from operate.py)
            if isinstance(context_data, dict):
                context_data = list(context_data.values())
            else:
                raise ValueError("Context data is not a list or dict")

        citation_key = str(citation_index).strip()
        citation_index_num = None
        if re.fullmatch(r"-?\d+", citation_key):
            try:
                citation_index_num = int(citation_key)
            except ValueError:
                citation_index_num = None

        logger.info(
            f"DEBUG: get_citation_content - Index: {citation_key}, Filename: '{filename}', Page: '{page}'"
        )
        log_citation_event(
            "sidebar_citation_lookup_start",
            chat_id=chat_id,
            citation_key=citation_key,
            filename=filename,
            page=page,
            context_count=len(context_data),
        )
        available_files = []
        for i, item in enumerate(context_data):
            fname = item.get("source_filename") or item.get("filename")
            pg = item.get("page_number")
            available_files.append(f"[{i}] {fname} (p{pg})")
        logger.info(f"DEBUG: Available files in context: {available_files}")

        # Helper to normalize page numbers for comparison
        def normalize_page(p):
            if p is None:
                return None
            return str(p).strip()

        target_page = normalize_page(page)

        def prepare_citation_response(item):
            meta = item.get("meta") if isinstance(item.get("meta"), dict) else {}
            content = (
                item.get("content")
                or item.get("content_preview")
                or meta.get("description")
                or meta.get("content")
                or "No content available"
            )
            start_line = item.get("start_line") or meta.get("start_line")

            # Inject line numbers if available (same logic as context_builder)
            if start_line is not None:
                from pathyderm.lib.utils import inject_line_numbers

                content = inject_line_numbers(
                    content, start_line, item.get("source_filename") or item.get("filename")
                )

            response_payload = {
                "content": content,
                "filename": item.get("source_filename") or item.get("filename") or "Unknown",
                "page_number": item.get("page_number"),
                "citation_id": item.get("citation_id") or item.get("id"),
                "document_id": item.get("document_id")
                or item.get("full_doc_id")
                or item.get("doc_hash_id")
                or item.get("id"),
            }
            log_citation_event(
                "sidebar_citation_lookup_match",
                chat_id=chat_id,
                citation_key=citation_key,
                filename=filename,
                page=page,
                matched_source=summarize_source_item(item),
                response={
                    "filename": response_payload["filename"],
                    "page_number": response_payload["page_number"],
                    "citation_id": response_payload["citation_id"],
                    "document_id": response_payload["document_id"],
                    "content_preview": str(response_payload["content"])[:240],
                },
            )
            return response_payload

        uses_canonical_citation_ids = any(
            str(item.get("citation_id", "")).strip() for item in context_data
        )

        def iter_item_ids(item):
            candidates = [
                item.get("citation_id"),
                item.get("document_id"),
                item.get("parent_doc_id"),
                item.get("full_doc_id"),
                item.get("original_uuid"),
                item.get("doc_hash_id"),
                item.get("chunk_id"),
                item.get("id"),
            ]
            seen = set()
            for value in candidates:
                if value is None:
                    continue
                text_value = str(value).strip()
                if not text_value or text_value in seen:
                    continue
                seen.add(text_value)
                yield text_value
                if "::" in text_value:
                    safe = text_value.replace("::", "_")
                    if safe and safe not in seen:
                        seen.add(safe)
                        yield safe
                    root = text_value.split("::", 1)[0].strip()
                    if root and root not in seen:
                        seen.add(root)
                        yield root
                if text_value.startswith("doc-") and "_" in text_value:
                    root = text_value.split("_", 1)[0].strip()
                    if root and root not in seen:
                        seen.add(root)
                        yield root

        # Strategy 1: ID-based lookup (Highest Priority)
        # Resolve canonical citation_id first, then document/chunk aliases.
        # When multiple sources share the same ID (different pages/chunks),
        # pick the one that actually contains the cited page and line range.
        id_matches = []
        for item in context_data:
            if citation_key in set(iter_item_ids(item)):
                id_matches.append(item)

        if id_matches:
            best = id_matches[0]
            if len(id_matches) > 1:
                # When multiple sources share the same doc ID, pick the one
                # whose content actually covers the cited page+line.
                # The line param comes from the frontend citation click.
                cited_line = line

                for item in id_matches:
                    item_pages = item.get("page_number")
                    page_ok = True
                    if target_page is not None:
                        if isinstance(item_pages, list):
                            page_ok = any(normalize_page(p) == target_page for p in item_pages)
                        else:
                            page_ok = normalize_page(item_pages) == target_page
                    if not page_ok:
                        continue

                    if cited_line is not None:
                        s = item.get("start_line")
                        e = item.get("end_line")
                        if s is not None and e is not None and s <= cited_line <= e:
                            best = item
                            break
                            # Fallback: check if content has [ln:cited_line]
                            content = item.get("content") or ""
                            if _re_ln.search(rf"\[ln:{cited_line}\]", content):
                                best = item
                                break
                    else:
                        # Prefer the source that starts earlier on the same page
                        # (it likely contains the cited content).
                        best_start = best.get("start_line") or 0
                        item_start = item.get("start_line") or 0
                        best_end = best.get("end_line") or 0
                        item_end = item.get("end_line") or 0
                        if (
                            item_start <= (best_start or 0) and (item_end or 0) >= (best_end or 0)
                        ) or item_start < (best_start or 0):
                            best = item
            log_citation_event(
                "sidebar_citation_strategy1_resolved",
                chat_id=chat_id,
                citation_key=citation_key,
                page=page,
                match_count=len(id_matches),
                selected_eid=best.get("evidence_id"),
                selected_page=best.get("page_number"),
                selected_ln=f"{best.get('start_line')}-{best.get('end_line')}",
            )
            return prepare_citation_response(best)

        # Strategy 2: If filename is provided, search by filename and page
        if not uses_canonical_citation_ids and filename and filename != "lookup":
            # First try to find exact match with filename AND page (if page provided)
            for item in context_data:
                item_filename = item.get("source_filename") or item.get("filename")
                if item_filename == filename:
                    # Check page if provided
                    if target_page:
                        item_pages = item.get("page_number")
                        if isinstance(item_pages, list):
                            if any(normalize_page(p) == target_page for p in item_pages):
                                return prepare_citation_response(item)
                        elif normalize_page(item_pages) == target_page:
                            return prepare_citation_response(item)
                    else:
                        # If no page specified, return the first filename match
                        return prepare_citation_response(item)

            # If still not found, just return the first item with matching filename
            for item in context_data:
                item_filename = item.get("source_filename") or item.get("filename")
                if item_filename == filename:
                    return prepare_citation_response(item)

        # Strategy 3: Fallback to array index-based lookup (Legacy pipeline)
        if not uses_canonical_citation_ids and citation_index_num is not None:
            if 0 <= citation_index_num < len(context_data):
                item = context_data[citation_index_num]
                return prepare_citation_response(item)
            # Fallback: Try index - 1 (in case LLM used 1-based indexing instead of 0-based)
            elif 0 <= citation_index_num - 1 < len(context_data):
                logger.info(
                    f"Citation index {citation_index_num} out of range or fallback, checking {citation_index_num - 1}."
                )
                item = context_data[citation_index_num - 1]
                return prepare_citation_response(item)
            logger.warning(
                f"Citation index {citation_index_num} out of range (0-{len(context_data) - 1}) and no ID match found for chat {chat_id}"
            )
            log_citation_event(
                "sidebar_citation_lookup_miss",
                level="warning",
                chat_id=chat_id,
                citation_key=citation_key,
                filename=filename,
                page=page,
                reason="index_out_of_range",
                context_count=len(context_data),
                available_sources=[summarize_source_item(item) for item in context_data[:30]],
            )
            return {
                "content": "Citation source not found or index out of range.",
                "filename": "Unknown",
                "page_number": None,
            }
        else:
            logger.warning(
                f"Citation key '{citation_key}' not resolved and no ID match found for chat {chat_id}"
            )
            log_citation_event(
                "sidebar_citation_lookup_miss",
                level="warning",
                chat_id=chat_id,
                citation_key=citation_key,
                filename=filename,
                page=page,
                reason="id_not_resolved",
                context_count=len(context_data),
                available_sources=[summarize_source_item(item) for item in context_data[:30]],
            )
            return {
                "content": "Citation source not found or index out of range.",
                "filename": "Unknown",
                "page_number": None,
            }
    except json.JSONDecodeError:
        logger.error(f"Error parsing chat context JSON for chat {chat_id}")
        raise HTTPException(status_code=500, detail="Error parsing chat context")
    except Exception as e:
        logger.error(f"Error retrieving citation content: {e}", exc_info=True)
        raise HTTPException(status_code=500, detail=f"Error retrieving citation content: {e!s}")


from sqlalchemy import text


@router.get("/namespace-memory/{namespace}", response_model=NamespaceMemoryView)
async def get_namespace_memory(
    namespace: str,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_active_user),
):
    """Get the auto-memory (facts and valid ids) for a given namespace."""
    try:
        if namespace == "*":
            secure_namespace = f"user_{current_user.id}_*"
        elif namespace == "root":
            secure_namespace = f"user_{current_user.id}_root"
        else:
            secure_namespace = f"user_{current_user.id}_folder_{namespace}"

        row = db.execute(
            text("""
                SELECT facts, valid_ids
                FROM agent_namespace_memory
                WHERE namespace = :ns
            """),
            {"ns": secure_namespace},
        ).fetchone()

        if not row:
            return NamespaceMemoryView(namespace=namespace, facts=[], valid_ids=[])

        facts = row[0] if isinstance(row[0], list) else json.loads(row[0] or "[]")
        valid_ids = row[1] if isinstance(row[1], list) else json.loads(row[1] or "[]")

        id_to_filename = {}
        if valid_ids:
            doc_ids_to_fetch = []
            for vid in valid_ids:
                vid_str = str(vid).strip()
                if vid_str.startswith("doc-"):
                    try:
                        doc_ids_to_fetch.append(int(vid_str[4:]))
                    except ValueError:
                        pass
                elif vid_str.isdigit():
                    doc_ids_to_fetch.append(int(vid_str))

            if doc_ids_to_fetch:
                from pathyderm.db.orm import Document

                docs = (
                    db.query(Document.id, Document.filename)
                    .filter(Document.id.in_(doc_ids_to_fetch))
                    .all()
                )
                for d in docs:
                    id_to_filename[f"doc-{d.id}"] = d.filename

        return NamespaceMemoryView(
            namespace=namespace, facts=facts, valid_ids=valid_ids, id_to_filename=id_to_filename
        )
    except Exception as e:
        logger.error(f"Error fetching namespace memory: {e}", exc_info=True)
        raise HTTPException(status_code=500, detail="Failed to fetch namespace memory")


@router.put("/namespace-memory/{namespace}", response_model=NamespaceMemoryView)
async def update_namespace_memory(
    namespace: str,
    payload: NamespaceMemoryUpdate,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_active_user),
):
    """Update or overwrite the auto-memory for a given namespace. Sending empty lists will clear it."""
    try:
        facts_json = json.dumps(payload.facts, ensure_ascii=False)
        ids_json = json.dumps(payload.valid_ids, ensure_ascii=False)

        if namespace == "*":
            secure_namespace = f"user_{current_user.id}_*"
        elif namespace == "root":
            secure_namespace = f"user_{current_user.id}_root"
        else:
            secure_namespace = f"user_{current_user.id}_folder_{namespace}"

        # Upsert logic
        existing = db.execute(
            text("SELECT id FROM agent_namespace_memory WHERE namespace = :ns"),
            {"ns": secure_namespace},
        ).fetchone()

        if existing:
            db.execute(
                text("""
                    UPDATE agent_namespace_memory 
                    SET facts = CAST(:facts AS jsonb),
                        valid_ids = CAST(:ids AS jsonb),
                        updated_at = NOW()
                    WHERE id = :mid
                """),
                {"facts": facts_json, "ids": ids_json, "mid": existing[0]},
            )
        else:
            db.execute(
                text("""
                    INSERT INTO agent_namespace_memory (namespace, facts, valid_ids)
                    VALUES (:ns, CAST(:facts AS jsonb), CAST(:ids AS jsonb))
                """),
                {"ns": secure_namespace, "facts": facts_json, "ids": ids_json},
            )

        db.commit()

        return NamespaceMemoryView(
            namespace=namespace,
            facts=payload.facts,
            valid_ids=payload.valid_ids,
        )
    except Exception as e:
        db.rollback()
        logger.error(f"Error updating namespace memory: {e}", exc_info=True)
        raise HTTPException(status_code=500, detail="Failed to update namespace memory")
