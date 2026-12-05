import asyncio
import json
import os
import sys
from datetime import datetime
from functools import partial

from dotenv import load_dotenv

ROOT_DIR = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.append(ROOT_DIR)

from pathyderm.common.utils import compute_content_hash

from pathyderm.api.features.documents.routes import extract_text_from_file
from pathyderm.db.orm import Document, SessionLocal, User, UserSettings
from pathyderm.llm import openai_complete_if_cache, openai_embedding
from pathyderm.pipelines.pathrag import PathRAG

DEFAULT_INPUT_DIR = os.path.join(ROOT_DIR, "arquivos_exemplo")


class TempUploadFile:
    def __init__(self, file_path: str):
        self.filename = os.path.basename(file_path)
        self.file = open(file_path, "rb")


def _get_user_id(session, user_id: int | None, username: str | None) -> int:
    if user_id is not None:
        return user_id
    if username:
        user = session.query(User).filter(User.username == username).first()
        if not user:
            raise RuntimeError(f"User not found: {username}")
        return user.id
    users = session.query(User).order_by(User.id.asc()).all()
    if not users:
        raise RuntimeError("No users found in database. Create a user first.")
    if len(users) > 1:
        raise RuntimeError("Multiple users found. Set USER_ID or USERNAME.")
    return users[0].id


def _get_extraction_engine(session, user_id: int) -> str:
    settings = session.query(UserSettings).filter(UserSettings.user_id == user_id).first()
    if settings and settings.extraction_engine:
        return settings.extraction_engine
    return "docling"


def _init_rag(namespace: str) -> PathRAG:
    llm_func = partial(openai_complete_if_cache, model="gpt-4o-mini")
    embedding_func = partial(openai_embedding, model="text-embedding-3-small")
    return PathRAG(
        llm_model_func=llm_func,
        llm_model_name="gpt-4o-mini",
        embedding_func=embedding_func,
        kb_namespace=namespace,
        kv_storage="PostgresKVStorage",
        vector_storage="PostgresVectorDBStorage",
        graph_storage="PostgresGraphStorage",
    )


async def _ingest_file(
    rag: PathRAG,
    session,
    user_id: int,
    folder_id: int | None,
    file_path: str,
    extraction_engine: str,
):
    filename = os.path.basename(file_path)
    file_size = os.path.getsize(file_path)
    document = Document(
        user_id=user_id,
        folder_id=folder_id,
        filename=filename,
        content_type="application/pdf",
        file_path=file_path,
        file_size=file_size,
        status="processing",
    )
    session.add(document)
    session.commit()
    session.refresh(document)

    timings = {}
    t0_total = datetime.now()
    t0_extract = datetime.now()

    upload_file = TempUploadFile(file_path)
    try:
        (
            content,
            page_map,
            method,
            api_image_count,
            cached_image_count,
            page_count_extracted,
        ) = await extract_text_from_file(
            upload_file,
            extraction_engine=extraction_engine,
            deepinfra_api_key=None,
            olmocr_safety_enabled=True,
            olmocr_max_pages=10,
            exclude_headers_footers=False,
        )
    finally:
        upload_file.file.close()

    if not content or not content.strip():
        document.status = "failed"
        document.error_message = "Extraction failed: Document content is empty."
        session.commit()
        return

    timings["extraction"] = (datetime.now() - t0_extract).total_seconds()
    timings["extraction_method"] = method
    timings["image_count"] = api_image_count + cached_image_count
    timings["api_image_count"] = api_image_count
    timings["cached_image_count"] = cached_image_count
    timings["page_count"] = page_count_extracted

    await rag.ainsert(
        content,
        doc_metadata={
            "filename": filename,
            "document_id": document.id,
            "page_map": page_map,
        },
        timings=timings,
    )

    document.status = "completed"
    document.processed_at = datetime.now()
    document.doc_hash_id = compute_content_hash(content, prefix="doc-")
    timings["total"] = (datetime.now() - t0_total).total_seconds()
    document.processing_meta = json.dumps(timings)
    session.commit()


async def run():
    load_dotenv()
    namespace = os.getenv("NAMESPACE", "18")
    input_dir = os.getenv("INPUT_DIR", DEFAULT_INPUT_DIR)
    user_id_env = os.getenv("USER_ID")
    username = os.getenv("USERNAME")
    folder_id = int(namespace) if namespace and namespace.isdigit() else None

    if not os.path.isdir(input_dir):
        raise RuntimeError(f"Input dir not found: {input_dir}")

    pdfs = [
        os.path.join(input_dir, f)
        for f in sorted(os.listdir(input_dir))
        if f.lower().endswith(".pdf")
    ]
    if not pdfs:
        raise RuntimeError(f"No PDFs found in {input_dir}")

    session = SessionLocal()
    try:
        user_id = _get_user_id(session, int(user_id_env) if user_id_env else None, username)
        extraction_engine = _get_extraction_engine(session, user_id)
        rag = _init_rag(namespace)

        for pdf_path in pdfs:
            await _ingest_file(rag, session, user_id, folder_id, pdf_path, extraction_engine)
    finally:
        session.close()


if __name__ == "__main__":
    asyncio.run(run())
