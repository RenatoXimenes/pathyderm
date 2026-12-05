import asyncio
import json
import logging
import os

# Additional libraries for file processing
import shutil
from datetime import UTC, datetime

from fastapi import APIRouter, Depends, File, Form, HTTPException, UploadFile
from sqlalchemy import text
from sqlalchemy.orm import Session

from pathyderm.api.auth.jwt_handler import get_current_active_user
from pathyderm.api.features.rag_manager import get_user_rag_instance

# Docling imports
# OlmOCR imports
from pathyderm.api.services.files.extractor import extract_text_from_file
from pathyderm.db.orm import (
    Document,
    Folder,
    User,
    UserSettings,
    get_db,
)

from .schemas import DocumentList, DocumentResponse

logger = logging.getLogger("PathRAG")
# Create uploads directory if it doesn't exist
UPLOAD_DIR = os.getenv("UPLOAD_DIR", "./uploads")
os.makedirs(UPLOAD_DIR, exist_ok=True)

router = APIRouter(prefix="/documents", tags=["Documents"])

# No WebSocket or upload status tracking needed

# Setup a working directory for PathRAG.
# Note: This should match the WORKING_DIR in rag_manager.py
WORKING_DIR = os.path.join(os.getcwd(), "data")
if not os.path.exists(WORKING_DIR):
    os.mkdir(WORKING_DIR)


# Global dictionary to track document processing tasks by document_id
processing_tasks: dict[int, asyncio.Task] = {}

# Dictionary to track active processing docs per user for dynamic limits
_user_active_docs: dict[int, int] = {}
_concurrency_lock = asyncio.Lock()

# Backpressure: caps simultaneous /upload requests so the bg-task surge
# can't saturate the DB pool. New uploads beyond this limit will wait at
# the endpoint, not after creating dangling tasks.
_upload_semaphore = asyncio.Semaphore(20)


async def acquire_processing_slot(user_id: int, limit: int):
    while True:
        async with _concurrency_lock:
            current = _user_active_docs.get(user_id, 0)
            if current < limit:
                _user_active_docs[user_id] = current + 1
                return
        await asyncio.sleep(2)


def release_processing_slot(user_id: int):
    # This is called synchronously in finally block, but it's safe to update dict
    current = _user_active_docs.get(user_id, 0)
    if current > 0:
        _user_active_docs[user_id] = current - 1


# In-memory LRU cache for extracted text fallback (avoids repeated OCR)
_extracted_text_cache: dict[int, str] = {}
_EXTRACTED_CACHE_MAX = 50


# Global Settings
def _parse_entity_types_override(raw: str | None) -> list | None:
    if not raw:
        return None
    try:
        parsed = json.loads(raw)
        if isinstance(parsed, list):
            return parsed
    except json.JSONDecodeError:
        return None
    return None


async def background_process_document(
    db_document_id: int,
    user_id: int,
    filename: str,
    file_path: str,
    folder_id: int | None = None,
    extraction_engine: str | None = None,
    allow_pymupdf_fallback: bool = False,
    entity_types: str | None = None,
    embedding_model: str | None = None,
    embedding_provider: str | None = None,
    llm_model: str | None = None,
    llm_provider: str | None = None,
    max_pages_limit: int | None = None,
    is_reprocessing: bool = False,
    fact_triples_enabled: str | None = None,
    rag_enabled: bool = True,
    pathrag_enabled: bool = True,
):
    # The dependency-injected 'db' session is closed after the request finishes
    from pathyderm.db.orm import SessionLocal, UserSettings

    # Long-lived session for this bg task; opened AFTER slot acquired to avoid
    # holding a pool connection while waiting in the queue.
    bg_db = None

    # Needs to be extracted before try block so it can be released in finally
    slot_acquired = False

    try:
        # Read concurrency limit using a short-lived session — does NOT hold
        # a connection during the (potentially long) slot wait below.
        with SessionLocal() as quick_s:
            user_settings_pre = (
                quick_s.query(UserSettings).filter(UserSettings.user_id == user_id).first()
            )
            max_concurrent = (
                user_settings_pre.max_concurrent_docs
                if user_settings_pre and user_settings_pre.max_concurrent_docs
                else 5
            )

        # Throttle concurrent processing per user dynamically based on settings
        await acquire_processing_slot(user_id, max_concurrent)
        slot_acquired = True

        # Open the long-lived session only AFTER we have a slot.
        bg_db = SessionLocal()

        import json
        import time

        logger.info(
            f"🐛 DEBUG: Background task started for {filename} (Concurrent config={max_concurrent})"
        )

        timings = {}
        t0_total = time.time()

        # Persist ingestion flags so reprocess can repeat the same choices
        timings["rag_enabled"] = rag_enabled
        timings["pathrag_enabled"] = pathrag_enabled

        # Helper: save processing_meta incrementally to DB
        def _save_meta(
            stage_name: str = None, is_complete: bool = True, custom_meta: dict = None
        ) -> bool:
            """Save current timings to DB after each stage completes. Returns False if document was deleted."""
            try:
                doc = bg_db.query(Document).filter(Document.id == db_document_id).first()
                if doc:
                    existing_meta = {}
                    if doc.processing_meta:
                        try:
                            existing_meta = json.loads(doc.processing_meta)
                        except:
                            pass

                    meta = existing_meta.copy()
                    meta.update(timings)

                    if stage_name and not is_complete:
                        meta["_current_stage"] = stage_name
                        if (
                            existing_meta.get("_current_stage") == stage_name
                            and "_stage_started_at" in existing_meta
                        ):
                            meta["_stage_started_at"] = existing_meta["_stage_started_at"]
                        else:
                            meta["_stage_started_at"] = round(time.time(), 1)
                    else:
                        # Stage completed, clean up in-progress markers
                        meta.pop("_current_stage", None)
                        meta.pop("_stage_started_at", None)

                    if custom_meta:
                        meta.update(custom_meta)

                    doc.processing_meta = json.dumps(meta)
                    bg_db.commit()
                    return True
                else:
                    return False
            except Exception as meta_err:
                logger.warning(f"Failed to save incremental meta: {meta_err}")
                try:
                    bg_db.rollback()
                except:
                    pass
                return True  # Assume it exists to avoid false cancellation on DB error

        logger.info(f"🚀 [1/3] Starting document processing for file: {filename}")

        t0_extraction = time.time()
        _save_meta("extraction", is_complete=False)

        # Get User Settings
        user_settings = bg_db.query(UserSettings).filter(UserSettings.user_id == user_id).first()

        # Determine extraction engine (Override > Settings > Default)
        final_extraction_engine = extraction_engine or (
            user_settings.extraction_engine
            if user_settings and user_settings.extraction_engine
            else "docling"
        )

        deepinfra_api_key = user_settings.deepinfra_api_key if user_settings else None
        zai_api_key = user_settings.zai_api_key if user_settings else None
        olmocr_safety_enabled = user_settings.olmocr_safety_enabled if user_settings else True
        olmocr_max_pages = user_settings.olmocr_max_pages if user_settings else 10
        exclude_headers_footers = user_settings.exclude_headers_footers if user_settings else False

        if max_pages_limit is not None:
            extension = os.path.splitext(filename)[1].lower()
            if extension in [".pdf"]:
                try:
                    import fitz

                    with fitz.open(file_path) as doc:
                        pdf_pages = len(doc)
                    if pdf_pages > max_pages_limit:
                        logger.warning(
                            f"File {filename} has {pdf_pages} pages, limit is {max_pages_limit}. Marking as warning."
                        )
                        doc_to_warn = (
                            bg_db.query(Document).filter(Document.id == db_document_id).first()
                        )
                        if doc_to_warn:
                            doc_to_warn.status = "warning"
                            doc_to_warn.error_message = f"Processing skipped. The document has {pdf_pages} pages and the limit is {max_pages_limit}."
                            bg_db.commit()
                        return
                except Exception as eval_err:
                    logger.warning(f"Failed to check page count before extraction: {eval_err}")

        # Try to resume extraction if text already exists
        doc_record = bg_db.query(Document).filter(Document.id == db_document_id).first()
        if doc_record and doc_record.extracted_text and len(doc_record.extracted_text.strip()) > 0:
            logger.info(f"♻️ Reusing extracted text for {filename}...")
            content = doc_record.extracted_text
            page_map = []
            try:
                if doc_record.processing_meta:
                    old_meta = json.loads(doc_record.processing_meta)
                    if "page_map" in old_meta:
                        page_map = old_meta["page_map"]
            except Exception as e:
                logger.warning(f"Could not load old page_map: {e}")

            extraction_method = doc_record.extraction_method or "cached"
            api_image_count = 0
            cached_image_count = 0
            page_count_extracted = (
                doc_record.page_count
                if hasattr(doc_record, "page_count") and doc_record.page_count
                else 0
            )
        elif final_extraction_engine == "none":
            logger.info(f"⏭️  Pulando extração para {filename} — lendo arquivo como UTF-8.")
            with open(file_path, "rb") as f:
                content_bytes = f.read()
            content = content_bytes.decode("utf-8", errors="ignore").replace("\x00", "")
            page_map = None
            extraction_method = "skipped"
            api_image_count = 0
            cached_image_count = 0
            page_count_extracted = 1
        else:
            # Extract text from file
            with open(file_path, "rb") as f:
                # Create a temporary UploadFile-like object
                class TempUploadFile:
                    def __init__(self, file_path):
                        self.filename = os.path.basename(file_path)
                        self.file = open(file_path, "rb")

                    async def seek(self, pos):
                        self.file.seek(pos)

                    async def read(self):
                        return self.file.read()

                temp_file = TempUploadFile(file_path)
                (
                    content,
                    page_map,
                    extraction_method,
                    api_image_count,
                    cached_image_count,
                    page_count_extracted,
                ) = await extract_text_from_file(
                    temp_file,
                    extraction_engine=final_extraction_engine,
                    deepinfra_api_key=deepinfra_api_key,
                    zai_api_key=zai_api_key,
                    olmocr_safety_enabled=olmocr_safety_enabled,
                    olmocr_max_pages=olmocr_max_pages,
                    exclude_headers_footers=exclude_headers_footers,
                    allow_pymupdf_fallback=allow_pymupdf_fallback,
                )
                temp_file.file.close()

        if not content or len(content.strip()) == 0:
            raise ValueError("Extracted content is empty. The file may be corrupted or empty.")

        logger.info(f"✅ [1/3] Extraction complete. Extracted {len(content)} characters.")

        # Record extraction time
        timings["extraction"] = time.time() - t0_extraction
        timings["extraction_method"] = extraction_method
        timings["image_count"] = api_image_count + cached_image_count
        timings["api_image_count"] = api_image_count
        timings["cached_image_count"] = cached_image_count

        # Calculate page count
        page_count = page_count_extracted
        if page_count == 0 and page_map:
            try:
                # page_map is list of (page_num, start, end)
                page_count = max([p[0] for p in page_map]) if page_map else 0
            except:
                page_count = len(page_map)
        timings["page_count"] = page_count
        timings["page_map"] = page_map

        # Cache extracted text directly so we can resume insertion if it fails
        try:
            current_doc = bg_db.query(Document).filter(Document.id == db_document_id).first()
            if current_doc and content:
                current_doc.extracted_text = content
                current_doc.extraction_method = extraction_method
                if hasattr(current_doc, "page_count"):
                    current_doc.page_count = page_count
                bg_db.commit()
        except Exception as e:
            logger.warning(f"Failed to cache extracted_text early: {e}")
            try:
                bg_db.rollback()
            except:
                pass

        # Save metadata after extraction completes
        _save_meta()

        # Get PathRAG instance with user's API settings
        # This ensures we use the user's API keys for processing

        # Prepare overrides
        embedding_override = {}
        if embedding_model:
            embedding_override["model"] = embedding_model
        if embedding_provider:
            embedding_override["provider"] = embedding_provider

        llm_override = {}
        if llm_model:
            llm_override["model"] = llm_model
        if llm_provider:
            llm_override["provider"] = llm_provider

        # Determine Namespace
        # If folder_id is present, use it as namespace. Else use default (user_id).
        namespace = str(folder_id) if folder_id else None

        # We can pass bg_db here if get_user_rag_instance supports it,
        # or it might create its own session?
        # get_user_rag_instance takes 'db'.
        entity_types_override = _parse_entity_types_override(entity_types)
        user_rag = get_user_rag_instance(
            bg_db,
            user_id,
            llm_override=llm_override,
            embedding_override=embedding_override,
            namespace=namespace,
            entity_types_override=entity_types_override,
            fact_triples_override=fact_triples_enabled,
            rag_enabled=rag_enabled,
            pathrag_enabled=pathrag_enabled,
        )

        # Critical debug: trace what embedding model the RAG instance actually has
        _emb_func = getattr(user_rag, "embedding_func", None)
        _emb_model_name = getattr(_emb_func, "model_name", "MISSING") if _emb_func else "NO_FUNC"
        _emb_dim = getattr(_emb_func, "embedding_dim", "MISSING") if _emb_func else "NO_FUNC"
        logger.info(
            f"🔍 DEBUG EMBEDDING: user_rag.embedding_func.model_name={_emb_model_name}, "
            f"embedding_dim={_emb_dim}, type={type(_emb_func).__name__}, "
            f"embedding_override={embedding_override}"
        )

        logger.info(f"⚙️ [2/3] Initializing PathRAG (provider: {user_rag.llm_model_name})")

        # Compute doc_id beforehand to store it
        from pathyderm.lib.utils import compute_content_hash

        if not content or not content.strip():
            logger.warning(f"Document {filename} extracted content is empty.")
            # We might want to fail here, or proceed.
            # If we proceed, it will likely collide with other empty docs.
            # Let's fail to prevent "empty" duplicates.
            document = bg_db.query(Document).filter(Document.id == db_document_id).first()
            if document:
                document.status = "failed"
                document.error_message = "Extraction failed: Document content is empty."
                bg_db.commit()
            return

        doc_hash_id = compute_content_hash(content, prefix="doc-")

        # Process with PathRAG - this will extract entities, create embeddings, etc.
        logger.info("🧠 [3/3] Starting PathRAG ingestion (Vectorization + Entity Extraction)...")
        _save_meta("ingestion", is_complete=False)

        last_progress_time = 0.0
        is_cancelled_state = [False]

        def _check_cancel() -> bool:
            # In addition to checking the state, we can do a quick poll on every X call if we want to,
            # but _on_progress already checks the DB.
            return is_cancelled_state[0]

        def _on_progress(completed: int, total: int):
            nonlocal last_progress_time
            if is_cancelled_state[0]:
                raise asyncio.CancelledError("Document was deleted by user. Aborting extraction.")

            now = time.time()
            # Updates maximum every 1.5s or if last (100%)
            if now - last_progress_time > 1.5 or completed == total:
                percent = int((completed / total) * 100) if total > 0 else 0
                exists = _save_meta(
                    "Extração de Entidades (LLM)",
                    is_complete=False,
                    custom_meta={
                        "progress_percent": percent,
                        "progress_text": f"{completed}/{total} chunks",
                    },
                )
                last_progress_time = now

                if exists is False:
                    is_cancelled_state[0] = True
                    raise asyncio.CancelledError(
                        "Document was deleted by user. Aborting extraction."
                    )

        max_ingestion_attempts = 3
        base_delay = 60  # seconds

        for attempt in range(max_ingestion_attempts):
            try:
                # If it's an attempt to retry, we force reingestion (force=True)
                # because the first attempt has already saved the chunks in the bank and force=False
                # I'd ignore the Chunks and not re-extract entities.
                current_force = is_reprocessing or (attempt > 0)

                await asyncio.wait_for(
                    user_rag.ainsert(
                        content,
                        doc_metadata={
                            "filename": filename,
                            "document_id": db_document_id,
                            "page_map": page_map,
                        },
                        timings=timings,
                        force=current_force,
                        progress_callback=_on_progress,
                        check_cancel=_check_cancel,
                    ),
                    timeout=3600,  # 60 min max for entire ingestion pipeline
                )

                # Check for silent failures (e.g. Rate Limits causing 0 entities)
                # Only relevant when PathRAG graph extraction is enabled
                chunks_processed = timings.get("vector_chunks", 0)
                entities_extracted = timings.get("extracted_entities", 0)

                if pathrag_enabled and chunks_processed > 0 and entities_extracted == 0:
                    raise RuntimeError(
                        "Entity extraction yielded 0 entities despite processing chunks. Likely API Rate Limit (429) silently failed."
                    )

                # Success! Break out of the retry loop.
                break

            except Exception as e:
                if attempt < max_ingestion_attempts - 1:
                    wait_time = base_delay * (2**attempt)
                    logger.warning(
                        f"⚠️ Ingestion attempt {attempt + 1}/{max_ingestion_attempts} failed: {e}. "
                        f"Retrying in {wait_time}s with exponential backoff..."
                    )
                    _save_meta(f"Throttling: Retrying in {wait_time}s...", is_complete=False)
                    await asyncio.sleep(wait_time)
                else:
                    if isinstance(e, asyncio.TimeoutError):
                        raise TimeoutError(
                            "Document processing timed out after 60 minutes. "
                            "The file may be very large or the API may be responding slowly."
                        )
                    raise e

        # Record total time
        timings["total"] = time.time() - t0_total
        timings["llm_model"] = getattr(user_rag, "llm_model_name", "Unknown")
        timings["embedding_model"] = (
            getattr(user_rag.embedding_func, "model_name", "Unknown")
            if hasattr(user_rag, "embedding_func")
            else "Unknown"
        )

        logger.info(f"Document processed successfully. Data saved to {WORKING_DIR}")

        # Update document status
        document = bg_db.query(Document).filter(Document.id == db_document_id).first()
        if document:
            # Check for duplicate hash
            # Scope check to the same folder (namespace)
            query = bg_db.query(Document).filter(
                Document.doc_hash_id == doc_hash_id,
                Document.user_id == user_id,
            )

            if folder_id:
                query = query.filter(Document.folder_id == folder_id)
            else:
                query = query.filter(Document.folder_id == None)

            existing_doc = query.first()

            if existing_doc and existing_doc.id != document.id:
                logger.warning(
                    f"Duplicate document detected. Hash {doc_hash_id} already exists in document {existing_doc.id} (Folder: {folder_id})."
                )
                document.status = "failed"
                document.error_message = (
                    f"This file has the same content as '{existing_doc.filename}' in this folder."
                )
                document.processed_at = datetime.now()
                bg_db.commit()
                return

            document.status = "completed"
            document.processed_at = datetime.now()
            document.doc_hash_id = doc_hash_id
            document.processing_meta = json.dumps(timings)
            document.extracted_text = content  # Save extracted text directly in DB
            bg_db.commit()

        logger.info(
            f"🎉 Document {filename} processed and saved successfully. Total time: {timings.get('total', 0):.2f}s"
        )
    except asyncio.CancelledError:
        if bg_db is not None:
            try:
                bg_db.rollback()
            except Exception:
                pass
        logger.warning(f"Background processing task for {filename} was cancelled.")
        # Mark as failed via a fresh short-lived session — bg_db may be in a
        # bad state or never opened (cancelled before slot acquired).
        try:
            with SessionLocal() as s:
                document = s.query(Document).filter(Document.id == db_document_id).first()
                if document and document.status == "processing":
                    document.status = "failed"
                    document.error_message = (
                        "Processamento cancelado (reinício do servidor). "
                        "Clique em reprocessar para tentar novamente."
                    )
                    s.commit()
        except Exception as cancel_db_err:
            logger.error(f"Failed to mark cancelled doc as failed: {cancel_db_err}")
        raise
    except Exception as e:
        if bg_db is not None:
            try:
                bg_db.rollback()
            except Exception:
                pass
        logger.error(f"Error processing document {filename}: {e}", exc_info=True)
        # Update document status on error using a fresh short-lived session
        try:
            with SessionLocal() as s:
                document = s.query(Document).filter(Document.id == db_document_id).first()
                if document:
                    document.status = "failed"
                    document.error_message = str(e)
                    timings["_failed_at"] = round(time.time() - t0_total, 1)
                    document.processing_meta = json.dumps(timings)
                    s.commit()
        except Exception as db_e:
            logger.error(f"Error updating document status to failed: {db_e}")
    finally:
        if slot_acquired:
            release_processing_slot(user_id)
        if bg_db is not None:
            try:
                bg_db.close()
            except Exception as close_err:
                logger.warning(f"Error closing bg_db: {close_err}")


@router.post(
    "/upload",
    response_model=DocumentResponse,
    summary="Upload a file",
    description="Upload a file to insert its content into the RAG system.",
)
async def upload_file(
    file: UploadFile = File(...),
    folder_id: int = Form(None),
    embedding_provider: str = Form(None),
    embedding_model: str = Form(None),
    extraction_engine: str = Form(None),
    allow_pymupdf_fallback: bool = Form(False),
    entity_types: str = Form(None),
    llm_model: str = Form(None),
    llm_provider: str = Form(None),
    max_file_size_mb: int | None = Form(None),
    max_pages_limit: int | None = Form(None),
    fact_triples_enabled: str | None = Form(None),
    rag_enabled: str | None = Form(None),
    pathrag_enabled: str | None = Form(None),
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_active_user),
):
    # Backpressure: hold here when too many uploads are in-flight, so we don't
    # spawn N bg tasks (each one opening a DB connection) and saturate the pool.
    await _upload_semaphore.acquire()
    try:
        if folder_id is not None:
            folder = (
                db.query(Folder)
                .filter(Folder.id == folder_id, Folder.user_id == current_user.id)
                .first()
            )
            if not folder:
                raise HTTPException(status_code=403, detail="Folder not found or unauthorized")

        # Validate file type
        filename = file.filename
        file_extension = os.path.splitext(filename)[1].lower()

        # Map file extensions to content types
        content_type_map = {
            ".pdf": "application/pdf",
            ".docx": "application/vnd.openxmlformats-officedocument.wordprocessingml.document",
            ".md": "text/markdown",
            ".txt": "text/plain",
            ".html": "text/html",
            ".htm": "text/html",
            ".rtf": "application/rtf",
            ".odt": "application/vnd.oasis.opendocument.text",
            ".pptx": "application/vnd.openxmlformats-officedocument.presentationml.presentation",
            ".xlsx": "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
            ".epub": "application/epub+zip",
        }

        content_type = content_type_map.get(file_extension, file.content_type)

        # Check for duplicates (same filename and size for this user)
        # If folder_id is provided, check within that folder? Or globally for user?
        # Let's check globally for now to avoid confusion, or maybe per folder is better?
        # Standard filesystem allows same name in different folders.
        # Let's check per folder if folder_id is present, else root.

        query = db.query(Document).filter(
            Document.user_id == current_user.id, Document.filename == filename
        )

        if folder_id:
            query = query.filter(Document.folder_id == folder_id)
        else:
            query = query.filter(Document.folder_id == None)

        existing_doc = query.first()

        if existing_doc:
            # Check file size
            file.file.seek(0, 2)
            incoming_size = file.file.tell()
            file.file.seek(0)

            if existing_doc.file_size == incoming_size:
                # If the existing doc failed, auto-replace it instead of blocking
                if existing_doc.status == "failed":
                    logger.info(
                        f"Auto-replacing failed document '{filename}' (id={existing_doc.id})"
                    )
                    # Lightweight delete: failed docs have no RAG data, just remove file + DB record
                    try:
                        if existing_doc.file_path and os.path.exists(existing_doc.file_path):
                            os.remove(existing_doc.file_path)
                    except Exception:
                        pass
                    db.delete(existing_doc)
                    db.flush()  # flush instead of commit to keep session alive
                else:
                    raise HTTPException(
                        status_code=400,
                        detail=f"Document '{filename}' with same size already exists in this location.",
                    )

        # Create file path
        timestamp = datetime.now().strftime("%Y%m%d%H%M%S")
        file_path = os.path.join(UPLOAD_DIR, f"{current_user.id}_{timestamp}_{filename}")

        # Save file
        with open(file_path, "wb") as buffer:
            shutil.copyfileobj(file.file, buffer)

        # Get file size
        file_size = os.path.getsize(file_path)

        # Check limits
        status = "processing"
        error_message = None
        if max_file_size_mb is not None and file_size > max_file_size_mb * 1024 * 1024:
            status = "warning"
            error_message = f"Processing skipped. The file is {file_size / (1024 * 1024):.1f} MiB and the limit is {max_file_size_mb} MiB."

        # Create document record
        db_document = Document(
            user_id=current_user.id,
            folder_id=folder_id,
            filename=filename,
            content_type=content_type,
            file_path=file_path,
            file_size=file_size,
            status=status,
            error_message=error_message,
        )
        db.add(db_document)
        db.commit()
        db.refresh(db_document)

        # Extract text and process with PathRAG in background
        # Eagerly capture user ID — current_user gets detached after request session closes
        user_id = current_user.id

        if max_pages_limit is None:
            try:
                user_settings = (
                    db.query(UserSettings).filter(UserSettings.user_id == user_id).first()
                )
                if (
                    user_settings
                    and hasattr(user_settings, "olmocr_max_pages")
                    and user_settings.olmocr_max_pages
                ):
                    max_pages_limit = user_settings.olmocr_max_pages
            except Exception as e:
                logger.warning(f"Failed to fetch user settings for max_pages_limit fallback: {e}")

        if status == "warning":
            logger.info(f"Skipping background processing for {filename} due to size limit.")
            return db_document

        # Start processing task
        task = asyncio.create_task(
            background_process_document(
                db_document.id,
                user_id,
                filename,
                file_path,
                folder_id,
                extraction_engine,
                allow_pymupdf_fallback,
                entity_types,
                embedding_model,
                embedding_provider,
                llm_model,
                llm_provider,
                max_pages_limit=max_pages_limit,
                fact_triples_enabled=fact_triples_enabled,
                rag_enabled=(rag_enabled or "").lower() not in ("false", "0"),
                pathrag_enabled=(pathrag_enabled or "").lower() not in ("false", "0"),
            )
        )

        # Add task to a global set to prevent garbage collection
        if not hasattr(upload_file, "tasks"):
            background_process_document.tasks = set()
        background_process_document.tasks.add(task)
        task.add_done_callback(lambda t: background_process_document.tasks.remove(t))

        # Track task for cancellation
        processing_tasks[db_document.id] = task
        task.add_done_callback(lambda t: processing_tasks.pop(db_document.id, None))

        logger.info("Document upload completed.")
        return db_document
    except Exception as e:
        raise HTTPException(status_code=500, detail=str(e))
    finally:
        _upload_semaphore.release()


@router.post("/{document_id}/reprocess")
async def reprocess_document(
    document_id: int,
    max_pages_limit: int | None = None,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_active_user),
):
    document = (
        db.query(Document)
        .filter(Document.id == document_id, Document.user_id == current_user.id)
        .first()
    )
    if not document:
        raise HTTPException(status_code=404, detail="Document not found")

    if not document.file_path or not os.path.exists(document.file_path):
        raise HTTPException(
            status_code=400, detail="Original file not found on disk. Cannot reprocess."
        )

    # Reset status
    document.status = "processing"
    # clear errors so it looks fresh, but DO NOT clear processing_meta to preserve page_map!
    document.error_message = None
    db.commit()

    # Cancel any currently running background task for this document to prevent evidence ingestion collisions
    existing_task = processing_tasks.get(document.id)
    if existing_task and not existing_task.done():
        logger.info(
            f"Cancelling pending background ingestion task for document {document.id} due to reprocessing."
        )
        existing_task.cancel()
        processing_tasks.pop(document.id, None)

    # Read original ingestion flags from processing_meta so reprocess repeats the same choices
    _prev_meta = {}
    if document.processing_meta:
        try:
            _prev_meta = json.loads(document.processing_meta)
        except Exception:
            pass
    _rag_enabled = _prev_meta.get("rag_enabled", True)
    _pathrag_enabled = _prev_meta.get("pathrag_enabled", True)

    # Run the background task
    task = asyncio.create_task(
        background_process_document(
            db_document_id=document.id,
            user_id=current_user.id,
            filename=document.filename,
            file_path=document.file_path,
            folder_id=document.folder_id,
            max_pages_limit=max_pages_limit,
            is_reprocessing=True,
            extraction_engine=None,
            allow_pymupdf_fallback=False,
            entity_types=None,
            embedding_model=None,
            embedding_provider=None,
            llm_model=None,
            llm_provider=None,
            fact_triples_enabled=None,
            rag_enabled=_rag_enabled,
            pathrag_enabled=_pathrag_enabled,
        )
    )

    if not hasattr(background_process_document, "tasks"):
        background_process_document.tasks = set()
    background_process_document.tasks.add(task)
    task.add_done_callback(lambda t: background_process_document.tasks.remove(t))

    processing_tasks[document.id] = task
    task.add_done_callback(lambda t: processing_tasks.pop(document.id, None))

    return {"status": "success", "message": "Document re-processing started."}


@router.get("/", response_model=DocumentList)
async def get_documents(
    folder_id: int = None,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_active_user),
):
    query = db.query(Document).filter(Document.user_id == current_user.id)

    if folder_id is not None:
        query = query.filter(Document.folder_id == folder_id)
    else:
        # If no folder_id is provided, should we return ALL documents or just ROOT documents?
        # The frontend sends null for root.
        # Let's assume if folder_id is explicitly passed as None (or missing), we return ROOT documents.
        # BUT, the frontend might want ALL documents if it doesn't pass anything?
        # Looking at DocumentsPage.js:
        # const folderId = currentFolder ? currentFolder.id : null;
        # const response = await documentAPI.getDocuments(folderId);
        # So it sends null for root.
        # However, FastAPI treats missing query param as None.
        # If we want to support "All Documents" view, we might need a flag.
        # But for now, the user expectation "root" means "no folder".
        query = query.filter(Document.folder_id == None)

    documents = query.all()

    # Auto-detect orphaned "processing" documents in the listing
    import time as _time

    needs_commit = False
    for doc in documents:
        if doc.status != "processing":
            continue
        has_active_task = doc.id in processing_tasks and not processing_tasks[doc.id].done()
        if has_active_task:
            continue
        # No active task — check if stale
        is_stale = False
        try:
            if doc.processing_meta:
                meta = json.loads(doc.processing_meta)
                stage_started = meta.get("_stage_started_at")
                if stage_started and (_time.time() - stage_started) > 600:
                    is_stale = True
            elif doc.uploaded_at:
                age = (datetime.now(UTC) - doc.uploaded_at.replace(tzinfo=UTC)).total_seconds()
                if age > 600:
                    is_stale = True
        except Exception:
            is_stale = True

        if is_stale:
            logger.warning(
                f"Detected orphaned processing document {doc.id} "
                f"({doc.filename}) in listing. Marking as failed."
            )
            doc.status = "failed"
            doc.error_message = (
                "Processamento interrompido (reinício do servidor ou timeout). "
                "Clique em reprocessar para tentar novamente."
            )
            needs_commit = True

    if needs_commit:
        db.commit()

    return {"documents": documents}


@router.post("/search")
async def search_documents(
    body: dict,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_active_user),
):
    """
    Full-text search across all document content for the current user.
    Uses extracted_text when available, otherwise searches rag_documents chunks.
    Accepts: { query, case_sensitive?, whole_word?, regex?, folder_id?, document_ids? }
    Returns matched lines grouped by document.
    """
    query_str = (body.get("query") or "").strip()
    if not query_str or len(query_str) < 2:
        return {"results": []}

    case_sensitive = body.get("case_sensitive", False)
    whole_word = body.get("whole_word", False)
    use_regex = body.get("regex", False)
    folder_id = body.get("folder_id")
    if folder_id == "":
        folder_id = None
    elif folder_id is not None:
        try:
            folder_id = int(folder_id)
        except ValueError:
            folder_id = None

    document_ids = body.get("document_ids")

    MAX_DOCS = 50
    MAX_MATCHES_PER_DOC = 200

    import re as re_module

    # Build regex pattern
    if use_regex:
        try:
            flags = 0 if case_sensitive else re_module.IGNORECASE
            pattern = re_module.compile(query_str, flags)
        except re_module.error:
            return {"results": [], "error": "Invalid regex pattern"}
    else:
        escaped = re_module.escape(query_str)
        pattern_str = rf"\b{escaped}\b" if whole_word else escaped
        flags = 0 if case_sensitive else re_module.IGNORECASE
        pattern = re_module.compile(pattern_str, flags)

    # Get all completed documents for this user
    doc_query = db.query(Document).filter(
        Document.user_id == current_user.id,
        Document.status == "completed",
    )
    if folder_id is not None:
        doc_query = doc_query.filter(Document.folder_id == folder_id)
    if document_ids:
        doc_query = doc_query.filter(Document.id.in_(document_ids))

    documents = doc_query.limit(MAX_DOCS).all()
    if not documents:
        return {"results": []}

    # Separate docs with and without extracted_text
    docs_with_text = {d.id: d for d in documents if d.extracted_text}
    docs_without_text_ids = [d.id for d in documents if not d.extracted_text]

    # For docs without extracted_text, fetch content from rag_documents chunks
    chunks_by_doc: dict[int, str] = {}
    if docs_without_text_ids:
        try:
            chunk_rows = db.execute(
                text("""
                    SELECT parent_doc_id, content
                    FROM rag_documents
                    WHERE parent_doc_id = ANY(:doc_ids)
                    ORDER BY parent_doc_id, created_at
                """),
                {"doc_ids": docs_without_text_ids},
            ).fetchall()
            for parent_id, content in chunk_rows:
                if parent_id is not None and content:
                    if parent_id not in chunks_by_doc:
                        chunks_by_doc[parent_id] = content
                    else:
                        chunks_by_doc[parent_id] += "\n" + content
        except Exception as e:
            logger.warning(f"Failed to fetch rag_documents chunks: {e}")

    # Search helper
    def search_text(text_content: str) -> list:
        lines = text_content.split("\n")
        matches = []
        for line_num, line in enumerate(lines, start=1):
            for m in pattern.finditer(line):
                matches.append(
                    {
                        "line_number": line_num,
                        "line_content": line.strip(),
                        "match_start": m.start(),
                        "match_end": m.end(),
                    }
                )
                if len(matches) >= MAX_MATCHES_PER_DOC:
                    return matches
            if len(matches) >= MAX_MATCHES_PER_DOC:
                break
        return matches

    results = []
    for doc in documents:
        # Get text content from extracted_text or rag_documents chunks
        content = doc.extracted_text or chunks_by_doc.get(doc.id, "")
        if not content:
            continue

        matches = search_text(content)
        if matches:
            results.append(
                {
                    "document_id": doc.id,
                    "filename": doc.filename,
                    "match_count": len(matches),
                    "matches": matches,
                }
            )

    return {"results": results}


@router.get("/citation-content")
async def get_citation_content(
    filename: str,
    page: int,
    folder_id: int | None = None,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_active_user),
):
    """
    Retrieve the content of a specific page from a document in the RAG store.
    Used for displaying citation content when local context is missing.
    """
    logger.info(
        f"DEBUG: get_citation_content called with filename='{filename}', page={page}, folder_id={folder_id}"
    )
    # Find the document by filename for this user to determine its TRUE namespace
    doc = (
        db.query(Document)
        .filter(Document.filename == filename, Document.user_id == current_user.id)
        .first()
    )

    if doc:
        target_folder = doc.folder_id
        logger.info(f"DEBUG: Found document in DB. Using true folder: {target_folder}")
    else:
        target_folder = folder_id
        logger.info(
            f"DEBUG: Document not found in DB. Falling back to requested folder: {target_folder}"
        )

    # Secure namespace matching the new rag_manager format
    namespace = (
        f"user_{current_user.id}_folder_{target_folder}"
        if target_folder
        else f"user_{current_user.id}_root"
    )

    # Query rag_documents table directly using raw SQL for flexibility with JSONB
    # We look for a chunk where meta->'filename' matches and meta->'page_number' contains the page
    # Note: page_number in meta can be a single int or a list of ints.

    # Try exact match first (if page_number is just an int)

    # DEBUG: Check what files exist in this namespace
    debug_query = text(
        "SELECT meta->>'filename' as fname, meta->>'source_filename' as sname FROM rag_documents WHERE namespace = :namespace LIMIT 5"
    )
    try:
        debug_res = db.execute(debug_query, {"namespace": namespace}).fetchall()
        logger.info(f"DEBUG: Sample docs in namespace {namespace}: {debug_res}")
    except Exception as e:
        logger.error(f"DEBUG: Error checking sample docs: {e}")

    # Fallback to checking source_filename as well
    chunks_query = text("""
        SELECT content, meta, parent_doc_id
        FROM rag_documents 
        WHERE namespace = :namespace 
        AND (meta->>'filename' = :filename OR meta->>'source_filename' = :filename)
    """)

    chunks = db.execute(chunks_query, {"namespace": namespace, "filename": filename}).fetchall()

    logger.info(
        f"DEBUG: Found {len(chunks)} chunks for filename '{filename}' in namespace '{namespace}'"
    )

    for content, meta, parent_doc_id in chunks:
        if not meta:
            continue

        # Parse meta if it's a string (though SQLAlchemy should return dict for JSONB)
        if isinstance(meta, str):
            try:
                meta = json.loads(meta)
            except:
                pass

        # Check if this chunk matches the page
        # Usually meta has 'page_number'
        chunk_pages = meta.get("page_number")

        found = False
        if isinstance(chunk_pages, list):
            if page in chunk_pages or str(page) in [str(p) for p in chunk_pages]:
                found = True
        elif str(chunk_pages) == str(page):  # Compare as strings to be safe
            found = True

        if found:
            # Try to resolve document_id: prefer parent_doc_id, then meta 'document_id', then meta 'id'
            doc_id = parent_doc_id or meta.get("document_id") or meta.get("id")

            if not doc_id:
                try:
                    # Fallback lookup in SQL DB if still missing
                    doc_obj = (
                        db.query(Document)
                        .filter(
                            Document.filename == filename,
                            Document.folder_id == folder_id,
                            Document.user_id == current_user.id,
                        )
                        .first()
                    )
                    if doc_obj:
                        doc_id = doc_obj.id
                        logger.info(f"DEBUG: Resolved missing document_id for {filename}: {doc_id}")
                except Exception as e:
                    logger.error(f"DEBUG: Failed to lookup document_id: {e}")

            # INJECT LINE MARKERS if start_line is present (Mirroring Chat Logic)
            start_line = meta.get("start_line")
            content = content

            if start_line is not None:
                try:
                    import re as _re

                    current_line_num = int(start_line)
                    content_lines = content.split("\n")
                    numbered_content = []

                    in_context_block = False
                    # First pass: count non-empty lines in leading overlap
                    pre_ctx_lines_count = 0
                    for line in content_lines:
                        if _re.search(r"<!-- Context from Page \d+ -->", line):
                            in_context_block = True
                            continue
                        if "<!-- End Context -->" in line:
                            in_context_block = False
                            continue
                        if not in_context_block:
                            break
                        if in_context_block and line.strip():
                            pre_ctx_lines_count += 1

                    pre_line_num = max(1, current_line_num - pre_ctx_lines_count)
                    in_context_block = False
                    is_pre_context = True

                    for line in content_lines:
                        ctx_page_match = _re.search(r"<!-- Context from Page (\d+) -->", line)
                        if ctx_page_match:
                            in_context_block = True
                            numbered_content.append(f"<!-- Page {ctx_page_match.group(1)} -->")
                            continue
                        if "<!-- End Context -->" in line:
                            in_context_block = False
                            continue

                        if in_context_block:
                            if line.strip():
                                if is_pre_context:
                                    numbered_content.append(f"[L{pre_line_num}] {line}")
                                    pre_line_num += 1
                                else:
                                    numbered_content.append(f"[L{current_line_num}] {line}")
                                    current_line_num += 1
                            else:
                                numbered_content.append(line)
                        else:
                            is_pre_context = False
                            numbered_content.append(f"[L{current_line_num}] {line}")
                            current_line_num += 1

                    content = "\n".join(numbered_content)
                except (ValueError, TypeError):
                    pass

            logger.info(f"DEBUG: Found content for page {page} with doc_id {doc_id}")
            return {
                "content": content,
                "filename": filename,
                "page_number": page,
                "document_id": doc_id,
            }

    logger.warning(
        f"DEBUG: Content not found for {filename} page {page}. Checked {len(chunks)} chunks."
    )

    raise HTTPException(status_code=404, detail="Content not found for this citation")


@router.get("/{document_id}", response_model=DocumentResponse)
async def get_document(
    document_id: int,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_active_user),
):
    document = (
        db.query(Document)
        .filter(Document.id == document_id, Document.user_id == current_user.id)
        .first()
    )
    if document is None:
        raise HTTPException(status_code=404, detail="Document not found")
    return document


@router.get("/{document_id}/status", response_model=DocumentResponse)
async def get_document_status(
    document_id: int,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_active_user),
):
    # Check if document exists and belongs to user
    document = (
        db.query(Document)
        .filter(Document.id == document_id, Document.user_id == current_user.id)
        .first()
    )
    if document is None:
        raise HTTPException(status_code=404, detail="Document not found")

    # Detect orphaned "processing" documents:
    # If status is "processing" but no active asyncio task exists for it,
    # the background task was lost (server restart, crash, etc.)
    if document.status == "processing":
        has_active_task = (
            document.id in processing_tasks and not processing_tasks[document.id].done()
        )
        if not has_active_task:
            # Check if stale (processing_meta has _stage_started_at > 10 min ago)
            is_stale = False
            try:
                if document.processing_meta:
                    import time

                    meta = json.loads(document.processing_meta)
                    stage_started = meta.get("_stage_started_at")
                    if stage_started and (time.time() - stage_started) > 600:
                        is_stale = True
                else:
                    # No meta at all and no task — definitely orphaned
                    # Check uploaded_at: if uploaded > 10 min ago, it's stale
                    if document.uploaded_at:
                        age = (
                            datetime.now(UTC) - document.uploaded_at.replace(tzinfo=UTC)
                        ).total_seconds()
                        if age > 600:
                            is_stale = True
            except Exception:
                is_stale = True

            if is_stale:
                logger.warning(
                    f"Detected orphaned processing document {document.id} "
                    f"({document.filename}). Marking as failed."
                )
                document.status = "failed"
                document.error_message = (
                    "Processamento interrompido (reinício do servidor ou timeout). "
                    "Clique em reprocessar para tentar novamente."
                )
                db.commit()
                db.refresh(document)

    # Return the document with its current status
    return document


@router.get("/lookup/{doc_hash_id}", response_model=DocumentResponse)
async def lookup_document_by_hash(
    doc_hash_id: str,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_active_user),
):
    """Lookup a document by its hash ID (used by Knowledge Graph)"""
    document = (
        db.query(Document)
        .filter(Document.doc_hash_id == doc_hash_id, Document.user_id == current_user.id)
        .first()
    )
    if document is None:
        raise HTTPException(status_code=404, detail="Document not found")
    return document


async def _delete_single_document(document: Document, db: Session, current_user: User):
    """Helper function to delete a single document from RAG, filesystem, and DB."""

    # Cancel any running background task for this document
    if document.id in processing_tasks:
        logger.info(f"Cancelling background processing task for document {document.id}")
        task = processing_tasks[document.id]
        if not task.done():
            task.cancel()
        processing_tasks.pop(document.id, None)

    try:
        # Cancel any active background ingestion tasks instantly to prevent ForeignKeyViolation
        # due to the ON DELETE CASCADE wiping out rag_documents while extraction runs.
        task = processing_tasks.get(document.id)
        if task and not task.done():
            logger.info(
                f"Cancelling active background ingestion task for document {document.id} due to deletion."
            )
            task.cancel()
            processing_tasks.pop(document.id, None)

        # Determine namespace from document.folder_id
        namespace = str(document.folder_id) if document.folder_id else None
        user_rag = get_user_rag_instance(db, current_user.id, namespace=namespace)

        # 1. Primary Strategy: Delete via Persistent Parent ID
        # This triggers the database ON DELETE CASCADE, wiping all RAG data cleanly.
        if document.id:
            logger.info(f"Deleting document using Persistent Parent ID: {document.id}")
            # This call executes: DELETE FROM rag_documents WHERE parent_doc_id = ...
            await user_rag.adelete_document_by_parent_id(str(document.id))

        # 2. Legacy Fallback (Hash ID)
        # We attempt this ALWAYS if available, even after parent_id delete,
        # to catch any chunks that might have missed the parent_id update/linkage.
        if document.doc_hash_id:
            logger.info(f"Deleting document using stored hash ID: {document.doc_hash_id}")
            await user_rag.adelete_document_by_id(document.doc_hash_id)

        elif os.path.exists(document.file_path) and document.status == "completed":
            # 3. Last Resort: Re-extraction
            # Only do this if the document was fully completed but somehow lacks a hash ID.
            # Processing or failed documents shouldn't trigger an expensive re-extraction.
            logger.info(
                "Stored hash ID not found for completed document, falling back to re-extraction..."
            )
            try:
                # Create a temporary UploadFile-like object
                class TempUploadFile:
                    def __init__(self, file_path, content_type):
                        self.filename = os.path.basename(file_path)
                        self.file = open(file_path, "rb")
                        self.content_type = content_type

                    async def seek(self, pos):
                        self.file.seek(pos)

                    async def read(self):
                        return self.file.read()

                temp_file = TempUploadFile(document.file_path, document.content_type)
                content, _, _, _, _, _ = await extract_text_from_file(temp_file)
                temp_file.file.close()

                if content:
                    await user_rag.adelete_document(content)
                else:
                    logger.warning(
                        f"Extracted content is empty for {document.filename}, skipping RAG deletion."
                    )
            except Exception as e:
                logger.error(f"Error extracting text for deletion: {e}")
                logger.warning(
                    "Proceeding with file/DB deletion despite RAG deletion failure due to extraction error."
                )
        elif not document.doc_hash_id:
            logger.info(
                f"Document status is '{document.status}' and no hash ID stored, skipping re-extraction and proceeding to delete."
            )
        else:
            logger.warning(
                f"File {document.file_path} not found and no hash ID stored, skipping RAG deletion."
            )

    except Exception as e:
        logger.error(f"Error deleting document from RAG: {e}")
        # We continue to ensure DB consistency, but log the error

    # 2. Remove file from filesystem
    try:
        if os.path.exists(document.file_path):
            os.remove(document.file_path)
    except Exception as e:
        logger.error(f"Error deleting file {document.file_path}: {e}")

    # 3. Remove from database
    db.delete(document)
    db.commit()


@router.delete("/all")
async def delete_all_documents(
    folder_id: int = None,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_active_user),
):
    query = db.query(Document).filter(Document.user_id == current_user.id)

    # Filter by folder_id (if None, it filters for Root)
    query = query.filter(Document.folder_id == folder_id)

    documents = query.all()

    if not documents:
        return {"message": "No documents to delete"}

    count = len(documents)
    logger.info(f"Deleting all {count} documents for user {current_user.id}")

    # Safely delete each document without dropping shared namespaces across users
    for document in documents:
        await _delete_single_document(document, db, current_user)

    return {"message": f"Successfully deleted {count} documents"}


@router.delete("/{document_id}")
async def delete_document(
    document_id: int,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_active_user),
):
    document = (
        db.query(Document)
        .filter(Document.id == document_id, Document.user_id == current_user.id)
        .first()
    )
    if not document:
        raise HTTPException(status_code=404, detail="Document not found")

    await _delete_single_document(document, db, current_user)

    return {"message": "Document deleted successfully"}


@router.get("/{document_id}/content")
async def get_document_content(
    document_id: int,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_active_user),
):
    """Serve the raw file content (PDF, etc.)"""
    logger.info(f"📄 Fetching content for document {document_id} for user {current_user.username}")

    document = (
        db.query(Document)
        .filter(Document.id == document_id, Document.user_id == current_user.id)
        .first()
    )
    if not document:
        raise HTTPException(status_code=404, detail="Document not found")

    if not os.path.exists(document.file_path):
        raise HTTPException(status_code=404, detail="File not found on server")

    from fastapi.responses import FileResponse

    return FileResponse(
        document.file_path, filename=document.filename, media_type=document.content_type
    )


@router.get("/{document_id}/extracted")
async def get_document_extracted_text(
    document_id: int,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_active_user),
):
    """Serve the extracted text (Markdown) from the RAG storage"""
    document = (
        db.query(Document)
        .filter(Document.id == document_id, Document.user_id == current_user.id)
        .first()
    )
    if not document:
        raise HTTPException(status_code=404, detail="Document not found")

    # 0. Check persisted extracted_text directly in DB (Fastest and most reliable)
    if getattr(document, "extracted_text", None):
        logger.info(f"Using persisted extracted_text for doc {document_id}")
        return {"content": document.extracted_text}

    try:
        # 1. Try to fetch from RAG storage first (fastest and most accurate representation of what's indexed)
        if document.doc_hash_id:
            logger.info(
                f"Fetching extracted text for doc {document_id} using hash {document.doc_hash_id}"
            )
            namespace = str(document.folder_id) if document.folder_id else None
            user_rag = get_user_rag_instance(db, current_user.id, namespace=namespace)
            # full_docs storage uses doc_hash_id as key
            doc_data = await user_rag.full_docs.get_by_id(document.doc_hash_id)
            if doc_data and "content" in doc_data:
                logger.info(f"Found content in RAG storage for doc {document_id}")

                content = doc_data["content"]
                page_map = doc_data.get("page_map")

                # Persist to DB for instant future lookups (backfill)
                if not document.extracted_text:
                    try:
                        document.extracted_text = content
                        db.commit()
                        logger.info(f"Backfilled extracted_text to DB for doc {document_id}")
                    except Exception as e:
                        logger.error(f"Failed to backfill extracted text: {e}")
                        db.rollback()

                if page_map:
                    try:
                        # Reconstruct content with page markers for frontend sync
                        reconstructed_content = ""
                        # Ensure page_map is sorted by page number
                        sorted_map = sorted(page_map, key=lambda x: x[2])

                        for start, end, page_num in sorted_map:
                            page_text = content[start:end]
                            # Count newlines in content[:start] to find the original line number of this page's start
                            original_line = content.count("\n", 0, start) + 1
                            # Ensure clean separation, and inject the original line number marker
                            reconstructed_content += (
                                f"\n\n<!-- Page {page_num} -->\n[L:{original_line}] {page_text}"
                            )

                        return {"content": reconstructed_content.strip()}
                    except Exception as e:
                        logger.error(f"Error reconstructing content with page map: {e}")
                        # Fallback to raw content if reconstruction fails
                        return {"content": content}

                return {"content": content}
            else:
                logger.warning(f"Content not found in RAG storage for hash {document.doc_hash_id}")
        else:
            logger.warning(f"No doc_hash_id found for document {document_id}")

    except Exception as e:
        logger.warning(f"Failed to fetch from RAG storage: {e}")

    # 2. Fallback: Check in-memory cache first (avoids repeated OCR)
    if document_id in _extracted_text_cache:
        logger.info(f"Using in-memory cache for doc {document_id} extracted text")
        return {"content": _extracted_text_cache[document_id]}

    # 3. Re-extract from file (if storage fails or not found)
    logger.info(f"Falling back to re-extraction for doc {document_id}")
    if os.path.exists(document.file_path):
        try:
            # Fetch user settings for extraction preference
            from pathyderm.db.orm import UserSettings

            user_settings = (
                db.query(UserSettings).filter(UserSettings.user_id == current_user.id).first()
            )
            extraction_engine = user_settings.extraction_engine if user_settings else "docling"
            deepinfra_api_key = user_settings.deepinfra_api_key if user_settings else None
            zai_api_key = user_settings.zai_api_key if user_settings else None

            # Create a temporary UploadFile-like object
            class TempUploadFile:
                def __init__(self, file_path):
                    self.filename = os.path.basename(file_path)
                    self.file = open(file_path, "rb")

                async def seek(self, pos):
                    self.file.seek(pos)

                async def read(self):
                    return self.file.read()

            temp_file = TempUploadFile(document.file_path)
            content, _, _, _, _, _ = await extract_text_from_file(
                temp_file,
                extraction_engine=extraction_engine,
                deepinfra_api_key=deepinfra_api_key,
                zai_api_key=zai_api_key,
            )
            temp_file.file.close()

            # Cache the result to avoid repeated OCR on tab switches
            if content:
                if len(_extracted_text_cache) >= _EXTRACTED_CACHE_MAX:
                    _extracted_text_cache.pop(next(iter(_extracted_text_cache)))
                _extracted_text_cache[document_id] = content

                # Persist to DB so we never need to re-extract again
                try:
                    document.extracted_text = content
                    db.commit()
                    logger.info(f"Persisted re-extracted text to DB for doc {document_id}")
                except Exception as e:
                    logger.error(f"Failed to persist extracted text to DB: {e}")
                    db.rollback()

            return {"content": content}
        except Exception as e:
            logger.error(f"Error re-extracting text: {e}")
            raise HTTPException(status_code=500, detail=f"Error extracting text: {e!s}")

    raise HTTPException(status_code=404, detail="Extracted content not found")
