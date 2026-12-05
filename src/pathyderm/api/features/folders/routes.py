import logging
from datetime import datetime

from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from pathyderm.api.auth.jwt_handler import get_current_user
from pathyderm.api.features.rag_manager import get_user_rag_instance
from pathyderm.db.orm import (
    Document,
    Folder,
    PromptGroup,
    PromptVariable,
    Thread,
    User,
    UserSettings,
    get_db,
)

router = APIRouter()
logger = logging.getLogger("PathRAG")


class FolderCreate(BaseModel):
    name: str
    # Optional: override of the global fact-triples setting at the time of creation.
    # None = inherits from user_settings.advanced_config; True/False = explicit override.
    fact_triples_enabled: bool | None = None


class FolderUpdate(BaseModel):
    """Fields updateable via PATCH /folders/{id}. All optional — only
    updates what comes in payload (partial update).
    """

    name: str | None = None
    fact_triples_enabled: bool | None = None


class FolderResponse(BaseModel):
    id: int
    name: str
    created_at: datetime
    document_count: int
    embedding_provider: str | None = None
    embedding_model: str | None = None
    fact_triples_enabled: bool | None = None

    class Config:
        orm_mode = True


@router.post("/", response_model=FolderResponse)
def create_folder(
    folder: FolderCreate,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    user_id = current_user.id
    matching_folders = db.query(Folder).filter_by(user_id=user_id, name=folder.name)
    db_folder = matching_folders.first()
    if db_folder is None:
        settings = db.query(UserSettings).filter_by(user_id=user_id).first()
        # Leave unset embedding fields NULL so they inherit the current settings.
        db_folder = Folder(
            name=folder.name,
            user_id=user_id,
            embedding_provider=(settings.embedding_provider or None) if settings else None,
            embedding_model=(settings.embedding_model or None) if settings else None,
            fact_triples_enabled=folder.fact_triples_enabled,
        )
        db.add(db_folder)
        try:
            db.commit()
        except IntegrityError:
            db.rollback()
            db_folder = matching_folders.first()
            if db_folder is None:
                raise

    doc_count = db.query(Document).filter_by(folder_id=db_folder.id, user_id=user_id).count()
    return FolderResponse(
        id=db_folder.id,
        name=db_folder.name,
        created_at=db_folder.created_at,
        document_count=doc_count,
        embedding_provider=db_folder.embedding_provider,
        embedding_model=db_folder.embedding_model,
        fact_triples_enabled=db_folder.fact_triples_enabled,
    )


@router.patch("/{folder_id}", response_model=FolderResponse)
def update_folder(
    folder_id: int,
    update: FolderUpdate,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    """Partial folder update. Used for fact_triples_enabled toggle.

    Note on fact_triples_enabled:
      - None = inherits from user_settings.advanced_config (system default)
      - True = extract triples during ingestion in this folder (cost +30-50%)
      - False = never extract triples in this folder, even if the user enabled it globally
    """
    folder = (
        db.query(Folder).filter(Folder.id == folder_id, Folder.user_id == current_user.id).first()
    )
    if not folder:
        raise HTTPException(status_code=404, detail="Folder not found")

    # Partial update — only apply fields that came non-None on payload
    if update.name is not None:
        folder.name = update.name
    # Note: fact_triples_enabled=None has meaning ("inherit"), so we only
    # update if the payload has the key (model_fields_set of pydantic v2).
    if "fact_triples_enabled" in update.model_fields_set:
        folder.fact_triples_enabled = update.fact_triples_enabled

    db.commit()
    db.refresh(folder)

    doc_count = (
        db.query(Document)
        .filter(Document.folder_id == folder.id, Document.user_id == current_user.id)
        .count()
    )
    return FolderResponse(
        id=folder.id,
        name=folder.name,
        created_at=folder.created_at,
        document_count=doc_count,
        embedding_provider=folder.embedding_provider,
        embedding_model=folder.embedding_model,
        fact_triples_enabled=folder.fact_triples_enabled,
    )


class FolderList(BaseModel):
    folders: list[FolderResponse]


@router.get("/", response_model=FolderList)
def list_folders(current_user: User = Depends(get_current_user), db: Session = Depends(get_db)):
    folders = (
        db.query(Folder)
        .filter(Folder.user_id == current_user.id)
        .order_by(Folder.created_at.desc())
        .all()
    )
    response_data = []
    for f in folders:
        doc_count = (
            db.query(Document)
            .filter(Document.folder_id == f.id, Document.user_id == current_user.id)
            .count()
        )
        response_data.append(
            FolderResponse(
                id=f.id,
                name=f.name,
                created_at=f.created_at,
                document_count=doc_count,
                embedding_provider=f.embedding_provider,
                embedding_model=f.embedding_model,
                fact_triples_enabled=f.fact_triples_enabled,
            )
        )
    return FolderList(folders=response_data)


@router.delete("/{folder_id}")
async def delete_folder(
    folder_id: int,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    folder = (
        db.query(Folder).filter(Folder.id == folder_id, Folder.user_id == current_user.id).first()
    )
    if not folder:
        raise HTTPException(status_code=404, detail="Folder not found")

    # 1. Delete RAG data for this namespace
    # The namespace is the folder_id string
    namespace = str(folder_id)

    # We need to get the RAG instance for this user/namespace
    # Since we are deleting the whole namespace, we can just use the storage directly if possible,
    # or use a method on PathRAG to drop the namespace.
    # Currently PathRAG doesn't have a 'drop_namespace' method exposed easily,
    # but we can use the deletion logic we just implemented/verified.

    # However, iterating over all docs and deleting them one by one might be slow but safe.
    # A better way is to use the storage's ability to clear a namespace if available,
    # or just rely on the fact that we are deleting the folder and documents from SQL,
    # and we need to clean up the Graph/Vector stores.

    # Let's use the rag_manager to get an instance and delete all docs.
    # Create PathRAG instance for this namespace
    rag = get_user_rag_instance(db, current_user.id, namespace=namespace)

    logger.info(f"Deleting entire namespace {namespace} from RAG...")

    # 1.1 Wipe rag_documents (Triggers CASCADE to chunk_embeddings, evidence, etc.)
    if rag.full_docs:
        await rag.full_docs.drop()
        logger.info(f"Dropped rag_documents for namespace {namespace}")

    # 1.2 Perform Orphan Cleanup for Graph (Since evidence is gone, nodes are orphans)
    if rag.chunk_entity_relation_graph:
        logger.info("Performing orphan node/edge cleanup...")
        if hasattr(rag.chunk_entity_relation_graph, "delete_orphan_edges"):
            await rag.chunk_entity_relation_graph.delete_orphan_edges()
        if hasattr(rag.chunk_entity_relation_graph, "delete_orphan_nodes"):
            await rag.chunk_entity_relation_graph.delete_orphan_nodes()

    # 1.3 Embedding cleanup is now automatic via FK CASCADE on edge_embeddings → graph_edges.
    # delete_orphan_edges() above deletes from graph_edges, which cascades to edge_embeddings.
    # node_embeddings also cascade via FK to graph_nodes.

    # 1.4 [Architecture 2] Defensive Cleanup rag_fact_triples.
    # The primary warranty comes from FK CASCADE (namespace, doc_id) → rag_documents.
    # The `full_docs.drop()` above already fires the shell automatically — but
    # we keep this call as defense-in-depth (no-op in 99.99% of cases).
    try:
        from pathyderm.ingestion.fact_triples import delete_fact_triples_by_namespace

        ft_namespace = (
            getattr(rag, "kb_namespace", "") or f"user_{current_user.id}_folder_{folder_id}"
        )
        await delete_fact_triples_by_namespace(ft_namespace)
    except Exception as _ft_err:
        logger.warning(f"[FactTriples] folder cleanup failed (non-fatal): {_ft_err}")

    # 2. Delete Threads in this folder
    # Threads have a ForeignKey to folders.id, but cascade might not be set up or we want explicit deletion.
    # The error log showed: foreign key constraint "threads_folder_id_fkey"
    threads = (
        db.query(Thread)
        .filter(Thread.folder_id == folder_id, Thread.user_id == current_user.id)
        .all()
    )
    logger.debug(f"DEBUG: Found {len(threads)} threads in folder {folder_id} to delete.")
    for thread in threads:
        # We explicitly delete the thread.
        # Since 'chats' relationship has cascade="all, delete-orphan", SQLAlchemy should delete associated chats.
        db.delete(thread)

    # Force flush to ensure threads are deleted before we try to delete the folder
    db.flush()

    # 3. Unlink PromptGroups and PromptVariables
    # They refer to folder_id as context. We should just set it to None.
    prompt_groups = (
        db.query(PromptGroup)
        .filter(PromptGroup.folder_id == folder_id, PromptGroup.user_id == current_user.id)
        .all()
    )
    for pg in prompt_groups:
        pg.folder_id = None

    prompt_variables = (
        db.query(PromptVariable)
        .filter(
            PromptVariable.folder_id == folder_id,
            PromptVariable.user_id == current_user.id,
        )
        .all()
    )
    for pv in prompt_variables:
        pv.folder_id = None

    # 3.5 Unlink TokenLogs to avoid IntegrityError
    from pathyderm.db.orm import TokenLog

    token_logs = db.query(TokenLog).filter(TokenLog.folder_id == folder_id).all()
    for t_log in token_logs:
        t_log.folder_id = None

    # 3.6 Delete physical files for documents in this folder
    import os

    docs = db.query(Document).filter(Document.folder_id == folder_id).all()
    for doc in docs:
        if doc.file_path and os.path.exists(doc.file_path):
            try:
                os.remove(doc.file_path)
            except Exception as e:
                logger.error(f"Error removing physical file {doc.file_path}: {e}")

    db.flush()

    # 4. Delete folder from DB
    db.delete(folder)
    db.commit()

    return {"message": "Folder deleted"}
