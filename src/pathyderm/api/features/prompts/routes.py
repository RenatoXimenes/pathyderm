import json
import logging
import os
import re

import httpx
from fastapi import APIRouter, Depends, HTTPException
from fastapi.responses import StreamingResponse
from google.oauth2.credentials import Credentials
from googleapiclient.discovery import build
from sqlalchemy.orm import Session

from pathyderm.api.auth.jwt_handler import get_current_active_user
from pathyderm.api.features.rag_manager import get_user_rag_instance
from pathyderm.db.orm import (
    DocumentTemplate,
    Folder,
    Form,
    FormResponse,
    PromptGroup,
    PromptVariable,
    PromptVariableChunk,
    User,
    UserSettings,
    get_db,
)
from pathyderm.kg.postgres.models import RagDocument
from pathyderm.lib.base import QueryParam

from .schemas import (
    DocumentGenerationRequest,
    DocumentTemplateCreate,
    DocumentTemplateResponse,
    ImportVariablesRequest,
    PromptGroupCreate,
    PromptGroupResponse,
    PromptGroupUpdate,
    PromptVariableCreate,
    PromptVariableGenerateRequest,
    PromptVariableResponse,
    PromptVariableUpdate,
)

logger = logging.getLogger(__name__)

router = APIRouter(
    prefix="/prompts", tags=["Prompts"], dependencies=[Depends(get_current_active_user)]
)


# --- Groups ---
@router.get("/groups", response_model=list[PromptGroupResponse])
async def get_groups(
    db: Session = Depends(get_db), current_user: User = Depends(get_current_active_user)
):
    groups = db.query(PromptGroup).filter(PromptGroup.user_id == current_user.id).all()
    return groups


@router.post("/groups", response_model=PromptGroupResponse)
async def create_group(
    group: PromptGroupCreate,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_active_user),
):
    if group.folder_id is not None:
        folder = (
            db.query(Folder)
            .filter(Folder.id == group.folder_id, Folder.user_id == current_user.id)
            .first()
        )
        if not folder:
            raise HTTPException(status_code=403, detail="Folder not found or unauthorized")

    db_group = PromptGroup(
        user_id=current_user.id,
        name=group.name,
        description=group.description,
        template_id=group.template_id,
        folder_id=group.folder_id,
        output_filename=group.output_filename,
        output_folder_id=group.output_folder_id,
        system_prompt=group.system_prompt,
        auto_extract_arrays=group.auto_extract_arrays,
    )
    db.add(db_group)
    db.commit()
    db.refresh(db_group)
    return db_group


@router.put("/groups/{group_id}", response_model=PromptGroupResponse)
async def update_group(
    group_id: int,
    group: PromptGroupUpdate,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_active_user),
):
    db_group = (
        db.query(PromptGroup)
        .filter(PromptGroup.id == group_id, PromptGroup.user_id == current_user.id)
        .first()
    )
    if not db_group:
        raise HTTPException(status_code=404, detail="Group not found")

    update_data = group.model_dump(exclude_unset=True)

    if "folder_id" in update_data and update_data["folder_id"] is not None:
        folder = (
            db.query(Folder)
            .filter(
                Folder.id == update_data["folder_id"],
                Folder.user_id == current_user.id,
            )
            .first()
        )
        if not folder:
            raise HTTPException(status_code=403, detail="Folder not found or unauthorized")

    for key, value in update_data.items():
        setattr(db_group, key, value)

    db.commit()
    db.refresh(db_group)
    return db_group


@router.delete("/groups/{group_id}")
async def delete_group(
    group_id: int,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_active_user),
):
    db_group = (
        db.query(PromptGroup)
        .filter(PromptGroup.id == group_id, PromptGroup.user_id == current_user.id)
        .first()
    )
    if not db_group:
        raise HTTPException(status_code=404, detail="Group not found")
    db.delete(db_group)
    db.commit()
    return {"success": True}


# --- Templates ---
@router.get("/templates", response_model=list[DocumentTemplateResponse])
async def get_templates(
    db: Session = Depends(get_db), current_user: User = Depends(get_current_active_user)
):
    return db.query(DocumentTemplate).filter(DocumentTemplate.user_id == current_user.id).all()


@router.post("/templates", response_model=DocumentTemplateResponse)
async def create_template(
    template: DocumentTemplateCreate,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_active_user),
):
    db_template = DocumentTemplate(
        user_id=current_user.id, name=template.name, template_id=template.template_id
    )
    db.add(db_template)
    db.commit()
    db.refresh(db_template)
    return db_template


@router.delete("/templates/{template_id}")
async def delete_template(
    template_id: int,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_active_user),
):
    db_template = (
        db.query(DocumentTemplate)
        .filter(
            DocumentTemplate.id == template_id,
            DocumentTemplate.user_id == current_user.id,
        )
        .first()
    )
    if not db_template:
        raise HTTPException(status_code=404, detail="Template not found")
    db.delete(db_template)
    db.commit()
    return {"success": True}


# --- Variables ---
@router.get("/variables", response_model=list[PromptVariableResponse])
async def get_variables(
    group_id: int | None = None,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_active_user),
):
    """Get all prompt variables for the current user, optionally filtered by group"""
    query = db.query(PromptVariable).filter(PromptVariable.user_id == current_user.id)
    if group_id:
        query = query.filter(PromptVariable.group_id == group_id)

    variables = query.order_by(PromptVariable.position.asc(), PromptVariable.created_at.asc()).all()

    # Populate context and chunk_ids for each variable
    # Populate context and chunk_ids for each variable
    for var in variables:
        var.chunk_ids = [chunk.chunk_id for chunk in var.chunks]
        if var.chunk_ids:
            # Fetch context from rag_documents
            folder_id = var.folder_id or (var.group.folder_id if var.group else None)
            if folder_id is not None:
                folder = (
                    db.query(Folder)
                    .filter(Folder.id == folder_id, Folder.user_id == current_user.id)
                    .first()
                )
                namespace = f"user_{current_user.id}_folder_{folder_id}" if folder else None
            else:
                namespace = f"user_{current_user.id}_root"

            # If context_data is already saved (legacy or forced), use it.
            # Otherwise, reconstruct it from chunks.
            if var.context_data:
                # If we have the full data saved, use it (it might contain generation-specific scores)
                pass
            else:
                if namespace:
                    chunks = (
                        db.query(RagDocument)
                        .filter(
                            RagDocument.namespace == namespace,
                            RagDocument.id.in_(var.chunk_ids),
                        )
                        .all()
                    )

                    # Reconstruct context_data list from RagDocuments
                    reconstructed_data = []
                    context_parts = []

                    # Create a map for sorting if needed, though chunk_ids order in DB isn't guaranteed
                    # To respect original order we would need an index in PromptVariableChunk

                    for c in chunks:
                        context_parts.append(c.content)
                        # Build the object expected by frontend (id, text, metadata, etc)
                        chunk_obj = {
                            "id": c.id,
                            "text": c.content,
                            "metadata": c.meta,  # Contains page_number, filename, start_line, end_line
                            "doc_hash_id": c.id,
                            "document_id": c.parent_doc_id,
                        }
                        reconstructed_data.append(chunk_obj)

                    from pathyderm.db.orm import SystemPrompt as _SystemPrompt
                    from pathyderm.lib.prompts import get_prompt

                    _custom = (
                        db.query(_SystemPrompt)
                        .filter(_SystemPrompt.user_id == current_user.id)
                        .all()
                    )
                    _gc = {"system_prompts": {p.name: p.content for p in _custom}}

                    context_str = get_prompt("rag_context_template", _gc).format(
                        hl_entities_context="",
                        hl_relations_context="",
                        ll_entities_context="",
                        ll_relations_context="",
                        sources_block="\n\n".join(context_parts),
                    )

                    var.context = context_str
                    var.context_data = json.dumps(reconstructed_data)
                    logger.debug(f"[DEBUG] Context data length: {len(var.context_data)}")
                else:
                    var.context = ""
        else:
            var.context = var.prompt
            pass

    return variables


@router.post("/variables", response_model=PromptVariableResponse)
async def create_variable(
    variable: PromptVariableCreate,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_active_user),
):
    """Create a new prompt variable"""
    if variable.group_id is not None:
        group = (
            db.query(PromptGroup)
            .filter(
                PromptGroup.id == variable.group_id,
                PromptGroup.user_id == current_user.id,
            )
            .first()
        )
        if not group:
            raise HTTPException(status_code=403, detail="Group not found or unauthorized")

    if variable.folder_id is not None:
        folder = (
            db.query(Folder)
            .filter(Folder.id == variable.folder_id, Folder.user_id == current_user.id)
            .first()
        )
        if not folder:
            raise HTTPException(status_code=403, detail="Folder not found or unauthorized")

    from sqlalchemy import func

    # Use position from client if explicitly provided; otherwise calculate top position
    if variable.position is not None and variable.position != 0:
        new_position = variable.position
    else:
        min_position = (
            db.query(func.min(PromptVariable.position))
            .filter(
                PromptVariable.group_id == variable.group_id,
                PromptVariable.user_id == current_user.id,
            )
            .scalar()
        )
        new_position = (min_position - 1.0) if min_position is not None else 0.0

    db_variable = PromptVariable(
        user_id=current_user.id,
        name=variable.name,
        prompt=variable.prompt,
        retrieval_query=variable.retrieval_query,
        value=variable.value,
        folder_id=variable.folder_id,
        provider=variable.provider,
        model=variable.model,
        group_id=variable.group_id,
        chunk_count=variable.chunk_count,
        position=new_position,
        extracted_from=variable.extracted_from,
    )
    db.add(db_variable)
    db.commit()
    db.refresh(db_variable)
    return db_variable


@router.put("/variables/{variable_id}", response_model=PromptVariableResponse)
async def update_variable(
    variable_id: int,
    variable: PromptVariableUpdate,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_active_user),
):
    """Update a prompt variable"""
    db_variable = (
        db.query(PromptVariable)
        .filter(PromptVariable.id == variable_id, PromptVariable.user_id == current_user.id)
        .first()
    )

    if not db_variable:
        raise HTTPException(status_code=404, detail="Variable not found")

    update_data = variable.model_dump(exclude_unset=True)

    if "chunk_ids" in update_data:
        chunk_ids = update_data.pop("chunk_ids")
        if chunk_ids is not None:
            # Update chunks
            # First, remove existing chunks
            db.query(PromptVariableChunk).filter(
                PromptVariableChunk.prompt_variable_id == variable_id
            ).delete()

            # Add new chunks
            for chunk_id in chunk_ids:
                db_chunk = PromptVariableChunk(prompt_variable_id=variable_id, chunk_id=chunk_id)
                db.add(db_chunk)

    if "group_id" in update_data and update_data["group_id"] is not None:
        group = (
            db.query(PromptGroup)
            .filter(
                PromptGroup.id == update_data["group_id"],
                PromptGroup.user_id == current_user.id,
            )
            .first()
        )
        if not group:
            raise HTTPException(status_code=403, detail="Group not found or unauthorized")

    if "folder_id" in update_data and update_data["folder_id"] is not None:
        folder = (
            db.query(Folder)
            .filter(
                Folder.id == update_data["folder_id"],
                Folder.user_id == current_user.id,
            )
            .first()
        )
        if not folder:
            raise HTTPException(status_code=403, detail="Folder not found or unauthorized")

    for key, value in update_data.items():
        setattr(db_variable, key, value)

    db.commit()
    db.refresh(db_variable)
    return db_variable


@router.delete("/variables/{variable_id}")
async def delete_variable(
    variable_id: int,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_active_user),
):
    """Delete a prompt variable"""
    db_variable = (
        db.query(PromptVariable)
        .filter(PromptVariable.id == variable_id, PromptVariable.user_id == current_user.id)
        .first()
    )

    if not db_variable:
        raise HTTPException(status_code=404, detail="Variable not found")

    db.delete(db_variable)
    db.commit()
    return {"success": True}


@router.post("/generate", response_model=dict)
async def generate_prompt_value(
    request: PromptVariableGenerateRequest,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_active_user),
):
    """Generate a value for a prompt using PathRAG"""
    try:
        if not request.prompt or not request.prompt.strip():
            raise HTTPException(status_code=400, detail="Prompt cannot be empty")

        # Get user settings for defaults
        user_settings = (
            db.query(UserSettings).filter(UserSettings.user_id == current_user.id).first()
        )
        max_tokens = (
            request.max_token_for_text_unit
            or (
                user_settings.max_token_for_text_unit
                if user_settings and user_settings.max_token_for_text_unit
                else None
            )
            or 4000
        )
        max_tokens = max(max_tokens, 2000)

        # Prepare overrides
        llm_override = {}
        if request.provider:
            llm_override["provider"] = request.provider
        if request.model:
            llm_override["model"] = request.model
        if request.agentMode:
            llm_override["agent_mode"] = request.agentMode

        # Determine namespace from folder_id
        namespace = str(request.folder_id) if request.folder_id else "root"

        logger.info(f"Getting RAG instance for user {current_user.id} (Prompt Generation)")
        rag = get_user_rag_instance(
            db, current_user.id, llm_override=llm_override, namespace=namespace
        )

        # Variable substitution (From other prompt variables)
        final_prompt = request.prompt
        final_retrieval_query = request.retrieval_query if request.retrieval_query else final_prompt

        if request.variables:
            for var in request.variables:
                name = var.get("name")
                value = var.get("value")
                if name and value:
                    # Replace {{name}} with value, handling potential spaces like {{ name }}
                    pattern = r"\{\{\s*" + re.escape(name) + r"\s*\}\}"
                    final_prompt = re.sub(pattern, value, final_prompt)
                    final_retrieval_query = re.sub(pattern, value, final_retrieval_query)

        # Form Response Variable substitution
        if request.form_response_id:
            logger.info(f"Fetching form response {request.form_response_id} to inject variables")
            form_res = (
                db.query(FormResponse)
                .join(Form)
                .filter(
                    FormResponse.id == request.form_response_id,
                    Form.user_id == current_user.id,
                )
                .first()
            )
            if form_res and form_res.data:
                for name, value in form_res.data.items():
                    if value is not None:
                        # Convert arrays/objects to strings for simple injection if needed
                        str_val = (
                            json.dumps(value, ensure_ascii=False)
                            if isinstance(value, (dict, list))
                            else str(value)
                        )
                        pattern = r"\{\{\s*" + re.escape(name) + r"\s*\}\}"
                        final_prompt = re.sub(pattern, str_val, final_prompt)
                        final_retrieval_query = re.sub(pattern, str_val, final_retrieval_query)

        # Check for unresolved variables
        unresolved = re.findall(r"\{\{\s*([a-zA-Z0-9_\.-]+)\s*\}\}", final_prompt)
        if unresolved:
            raise HTTPException(
                status_code=400,
                detail=f"Unresolved variables in prompt: {', '.join(unresolved)}",
            )

        logger.info(f"Querying PathRAG for prompt generation: {final_retrieval_query[:100]}...")

        response_text, context_data, retrieval_info = await rag.aquery(
            final_prompt,
            param=QueryParam(
                mode="hybrid",
                max_token_for_text_unit=max_tokens,
                max_token_for_global_context=max_tokens,
                max_token_for_local_context=max_tokens,
                history_messages=[],  # No history for single prompt generation
                system_prompt=request.system_prompt,
                top_k=request.chunk_count or 60,
                document_ids=request.document_ids,
            ),
            retrieval_query=final_retrieval_query,
        )

        if not response_text:
            logger.warning("PathRAG returned empty response for prompt generation")
            return {"value": ""}

        logger.info(f"Prompt generation successful, length: {len(response_text)}")
        return {
            "value": response_text,
            "context_data": context_data,
            "meta": {
                "system_prompt": retrieval_info.get("system_prompt")
                if retrieval_info
                else request.system_prompt,
                "user_query": final_prompt,
                "history_messages": [],
                "context": retrieval_info.get("context") if retrieval_info else None,
            },
        }

    except Exception as e:
        logger.error(f"Error generating prompt value: {e}", exc_info=True)
        raise HTTPException(status_code=500, detail=f"Error generating value: {e!s}") from e


@router.post("/generate/stream")
async def generate_prompt_value_stream(
    request: PromptVariableGenerateRequest,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_active_user),
):
    """Stream prompt generation as NDJSON events (thinking/tokens/context/meta)."""
    if not request.prompt or not request.prompt.strip():
        raise HTTPException(status_code=400, detail="Prompt cannot be empty")

    user_settings = db.query(UserSettings).filter(UserSettings.user_id == current_user.id).first()
    max_tokens = (
        request.max_token_for_text_unit
        or (
            user_settings.max_token_for_text_unit
            if user_settings and user_settings.max_token_for_text_unit
            else None
        )
        or 4000
    )
    max_tokens = max(max_tokens, 2000)

    llm_override = {}
    if request.provider:
        llm_override["provider"] = request.provider
    if request.model:
        llm_override["model"] = request.model
    if request.agentMode:
        llm_override["agent_mode"] = request.agentMode

    namespace = str(request.folder_id) if request.folder_id else "root"
    rag = get_user_rag_instance(db, current_user.id, llm_override=llm_override, namespace=namespace)

    # Variable substitution (From other prompt variables)
    final_prompt = request.prompt
    final_retrieval_query = request.retrieval_query if request.retrieval_query else final_prompt

    if request.variables:
        for var in request.variables:
            name = var.get("name")
            value = var.get("value")
            if name and value:
                pattern = r"\{\{\s*" + re.escape(name) + r"\s*\}\}"
                final_prompt = re.sub(pattern, value, final_prompt)
                final_retrieval_query = re.sub(pattern, value, final_retrieval_query)

    # Form Response Variable substitution
    if request.form_response_id:
        logger.info(
            f"Fetching form response {request.form_response_id} to inject variables (stream)"
        )
        form_res = (
            db.query(FormResponse)
            .join(Form)
            .filter(
                FormResponse.id == request.form_response_id,
                Form.user_id == current_user.id,
            )
            .first()
        )
        if form_res and form_res.data:
            for name, value in form_res.data.items():
                if value is not None:
                    str_val = (
                        json.dumps(value, ensure_ascii=False)
                        if isinstance(value, (dict, list))
                        else str(value)
                    )
                    pattern = r"\{\{\s*" + re.escape(name) + r"\s*\}\}"
                    final_prompt = re.sub(pattern, str_val, final_prompt)
                    final_retrieval_query = re.sub(pattern, str_val, final_retrieval_query)

    unresolved = re.findall(r"\{\{\s*([a-zA-Z0-9_\.-]+)\s*\}\}", final_prompt)
    if unresolved:
        raise HTTPException(
            status_code=400,
            detail=f"Unresolved variables in prompt: {', '.join(unresolved)}",
        )

    async def event_generator():
        try:
            from pathyderm.streaming.stream import kg_query_stream

            global_config = {
                "llm_model_func": rag.llm_model_func,
                "llm_model_max_token_size": rag.llm_model_max_token_size,
                "tiktoken_model_name": rag.tiktoken_model_name,
                "entity_summary_to_max_tokens": rag.entity_summary_to_max_tokens,
                "addon_params": rag.addon_params,
                "llm_model_kwargs": rag.llm_model_kwargs,
                "llm_model_name": rag.llm_model_name,
                "worker_agent_model": user_settings.worker_agent_model if user_settings else None,
                "secondary_prompt_model": user_settings.secondary_prompt_model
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
                    "moonshot": getattr(user_settings, "moonshot_api_key", None),
                    "anthropic": getattr(user_settings, "anthropic_api_key", None),
                }
                if user_settings
                else {},
            }

            stream = kg_query_stream(
                final_prompt,
                knowledge_graph_inst=rag.chunk_entity_relation_graph,
                entities_vdb=rag.entities_vdb,
                relationships_vdb=rag.relationships_vdb,
                text_chunks_db=rag.text_chunks,
                query_param=QueryParam(
                    mode="hybrid",
                    max_token_for_text_unit=max_tokens,
                    max_token_for_global_context=max_tokens,
                    max_token_for_local_context=max_tokens,
                    history_messages=[],
                    system_prompt=request.system_prompt,
                    top_k=request.chunk_count or 60,
                    document_ids=request.document_ids,
                ),
                global_config=global_config,
                hashing_kv=rag.llm_response_cache,
                full_docs_db=rag.full_docs,
                chunks_vdb=rag.chunks_vdb,
                retrieval_query=final_retrieval_query,
            )

            async for event in stream:
                yield event

            yield json.dumps({"type": "done"}) + "\n"
        except Exception as e:
            logger.error(f"Error streaming prompt generation: {e}", exc_info=True)
            yield json.dumps({"type": "error", "content": str(e)}) + "\n"

    return StreamingResponse(event_generator(), media_type="application/x-ndjson")


def get_google_credentials(user_settings: UserSettings):
    if not user_settings or not user_settings.google_access_token:
        raise HTTPException(
            status_code=401,
            detail="Connect your Google Drive account in Settings > Integrations.",
        )

    client_id = os.getenv("GOOGLE_CLIENT_ID")
    client_secret = os.getenv("GOOGLE_CLIENT_SECRET")

    if not client_id or not client_secret:
        raise HTTPException(
            status_code=500,
            detail="GOOGLE_CLIENT_ID or GOOGLE_CLIENT_SECRET not configured on the server.",
        )

    return Credentials(
        token=user_settings.google_access_token,
        refresh_token=user_settings.google_refresh_token,
        token_uri="https://oauth2.googleapis.com/token",
        client_id=client_id,
        client_secret=client_secret,
        scopes=["https://www.googleapis.com/auth/drive"],
    )


@router.post("/generate-document", response_model=dict)
async def generate_document(
    request: DocumentGenerationRequest,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_active_user),
):
    """Generate document using Google Drive and Docs API directly."""
    try:
        user_settings = (
            db.query(UserSettings).filter(UserSettings.user_id == current_user.id).first()
        )

        creds = get_google_credentials(user_settings)
        drive_service = build("drive", "v3", credentials=creds)
        docs_service = build("docs", "v1", credentials=creds)

        # 1. Copy template file to destination folder
        file_metadata = {
            "name": request.fileName,
        }
        if request.folderId:
            file_metadata["parents"] = [request.folderId]

        logger.info(f"Copying template {request.templateId} to folder {request.folderId}")
        copied_file = (
            drive_service.files()
            .copy(fileId=request.templateId, body=file_metadata, fields="id, name")
            .execute()
        )

        new_doc_id = copied_file.get("id")

        # Get destination folder name (optional for return if possible)
        folder_name = "Root"
        if request.folderId:
            try:
                folder = drive_service.files().get(fileId=request.folderId, fields="name").execute()
                folder_name = folder.get("name")
            except Exception as e:
                logger.warning(f"Could not get folder name: {e}")

        # Download the document only once to map all variables and conditions
        logger.info(f"Analyzing text of document {new_doc_id}")
        doc = docs_service.documents().get(documentId=new_doc_id).execute()

        text_pieces = []

        def extract_text_and_indices(element):
            if "paragraph" in element:
                for p_elem in element["paragraph"].get("elements", []):
                    if "textRun" in p_elem:
                        text_pieces.append(
                            (p_elem["textRun"].get("content", ""), p_elem.get("startIndex"))
                        )
            elif "table" in element:
                for row in element["table"].get("tableRows", []):
                    for cell in row.get("tableCells", []):
                        for cell_elem in cell.get("content", []):
                            extract_text_and_indices(cell_elem)
            elif "tableOfContents" in element:
                for content_elem in element["tableOfContents"].get("content", []):
                    extract_text_and_indices(content_elem)

        for elem in doc.get("body", {}).get("content", []):
            extract_text_and_indices(elem)

        full_text = ""
        index_map = []
        for content, start_idx in text_pieces:
            if start_idx is None:
                continue
            for i, char in enumerate(content):
                full_text += char
                index_map.append(start_idx + i)

        normalized_text = full_text.replace("\x0b", "\n") if full_text else ""

        # 2. Replace variables in the new document based on existing actual text
        if request.data and normalized_text:
            requests = []

            # Map all tags of type {{ ... }} that actually exist in the text
            existing_tags = set()
            for match in re.finditer(r"\{\{\s*(.*?)\s*\}\}", normalized_text):
                # Preserve the matched text exactly as it appears in the document (e.g., "{{  minha_var }}")
                full_match_text = match.group(0)
                var_name = match.group(1).strip()
                existing_tags.add((var_name, full_match_text))

            req_data = request.data
            for key, value in req_data.items():
                if key in ["templateId", "folderId", "fileName", "action"]:
                    continue

                # If the key does not exist in the document we ignore it (extreme optimization)
                # Google Docs case-insensitive is maintained as we validate with .lower()
                key_lower = key.lower()
                matched_variations = [
                    tag_text for v_name, tag_text in existing_tags if v_name.lower() == key_lower
                ]

                # To avoid problems of invisible characters that regex did not catch,
                # we add the exact tag if you haven't found any variation.
                if not matched_variations:
                    matched_variations = ["{{" + key + "}}"]

                # Dedup
                matched_variations = list(set(matched_variations))

                for var_text in matched_variations:
                    requests.append(
                        {
                            "replaceAllText": {
                                "containsText": {
                                    "text": var_text,
                                    "matchCase": False,
                                },
                                "replaceText": str(value) if value is not None else "",
                            }
                        }
                    )

            if requests:
                logger.info(
                    f"Replacing variables in document {new_doc_id} using {len(requests)} target strings"
                )
                docs_service.documents().batchUpdate(
                    documentId=new_doc_id, body={"requests": requests}
                ).execute()

        # 3. Process Conditional Logic [[IF:VAR]] ... [[/IF:VAR]]
        logger.info(f"Processing conditional logic in document {new_doc_id}")

        # IMPORTANT: We need to download the document AGAIN here because the replaceAllText
        # above changed document size and original character indexes
        # They're no longer valid for deletion of ranges.
        doc = docs_service.documents().get(documentId=new_doc_id).execute()

        text_pieces = []

        def extract_text_and_indices2(element):
            if "paragraph" in element:
                for p_elem in element["paragraph"].get("elements", []):
                    if "textRun" in p_elem:
                        text_pieces.append(
                            (p_elem["textRun"].get("content", ""), p_elem.get("startIndex"))
                        )
            elif "table" in element:
                for row in element["table"].get("tableRows", []):
                    for cell in row.get("tableCells", []):
                        for cell_elem in cell.get("content", []):
                            extract_text_and_indices2(cell_elem)
            elif "tableOfContents" in element:
                for content_elem in element["tableOfContents"].get("content", []):
                    extract_text_and_indices2(content_elem)

        for elem in doc.get("body", {}).get("content", []):
            extract_text_and_indices2(elem)

        full_text = ""
        index_map = []
        for content, start_idx in text_pieces:
            if start_idx is None:
                continue
            for i, char in enumerate(content):
                full_text += char
                index_map.append(start_idx + i)

        if full_text:
            # Replace tin characters as \x0b (vertical tab) with temporary empty space for Regex
            normalized_text = full_text.replace("\x0b", "\n")

            start_tags = {}
            for match in re.finditer(r"\[\[IF:\s*(.*?)\s*\]\]", normalized_text, re.IGNORECASE):
                var_name = match.group(1).strip()
                doc_start_idx = index_map[match.start()]
                doc_end_idx = index_map[match.end() - 1] + 1
                if var_name not in start_tags:
                    start_tags[var_name] = []
                start_tags[var_name].append({"start": doc_start_idx, "end": doc_end_idx})

            end_tags = {}
            for match in re.finditer(r"\[\[\/IF:\s*(.*?)\s*\]\]", normalized_text, re.IGNORECASE):
                var_name = match.group(1).strip()
                doc_start_idx = index_map[match.start()]
                doc_end_idx = index_map[match.end() - 1] + 1
                if var_name not in end_tags:
                    end_tags[var_name] = []
                end_tags[var_name].append({"start": doc_start_idx, "end": doc_end_idx})

            ranges_to_delete = []
            req_data = request.data or {}

            for var_name, starts in start_tags.items():
                ends = end_tags.get(var_name, [])
                for i, start_tag in enumerate(starts):
                    if i < len(ends):
                        end_tag = ends[i]
                        raw_val = req_data.get(var_name)

                        is_truthy = True
                        if (
                            raw_val is None
                            or (
                                isinstance(raw_val, str)
                                and raw_val.strip().lower() in ["", "false", "0", "null", "none"]
                            )
                            or (isinstance(raw_val, (list, dict)) and len(raw_val) == 0)
                            or (isinstance(raw_val, bool) and not raw_val)
                            or (isinstance(raw_val, (int, float)) and raw_val == 0)
                        ):
                            is_truthy = False

                        if not is_truthy:
                            ranges_to_delete.append((start_tag["start"], end_tag["end"]))
                        else:
                            ranges_to_delete.append((start_tag["start"], start_tag["end"]))
                            ranges_to_delete.append((end_tag["start"], end_tag["end"]))

            if ranges_to_delete:
                ranges_to_delete.sort(key=lambda x: x[0])
                merged_ranges = []
                for r in ranges_to_delete:
                    if not merged_ranges:
                        merged_ranges.append(list(r))
                    else:
                        last = merged_ranges[-1]
                        if r[0] <= last[1]:
                            last[1] = max(last[1], r[1])
                        else:
                            merged_ranges.append(list(r))

                merged_ranges.sort(key=lambda x: x[0], reverse=True)
                delete_requests = [
                    {"deleteContentRange": {"range": {"startIndex": r[0], "endIndex": r[1]}}}
                    for r in merged_ranges
                ]

                logger.info(
                    f"Applying {len(delete_requests)} delete requests for conditional blocks"
                )
                docs_service.documents().batchUpdate(
                    documentId=new_doc_id, body={"requests": delete_requests}
                ).execute()

        doc_url = f"https://docs.google.com/document/d/{new_doc_id}/edit"

        return {
            "status": "success",
            "message": "Document created successfully",
            "docId": new_doc_id,
            "docUrl": doc_url,
            "folderName": folder_name,
        }

    except HTTPException as he:
        raise he
    except Exception as e:
        logger.error(f"Error generating document via API: {e}", exc_info=True)
        raise HTTPException(status_code=500, detail=f"Error generating document: {e!s}") from e


@router.get("/template-variables/{template_id}", response_model=dict)
async def get_template_variables(
    template_id: str,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_active_user),
):
    """Read-only: return variable names found in a Google Doc template without creating anything."""
    try:
        user_settings = (
            db.query(UserSettings).filter(UserSettings.user_id == current_user.id).first()
        )

        clean_id = template_id
        id_match = re.search(r"/d/([a-zA-Z0-9-_]+)", clean_id)
        if id_match:
            clean_id = id_match.group(1)

        creds = get_google_credentials(user_settings)
        drive_service = build("drive", "v3", credentials=creds)

        file_info = drive_service.files().get(fileId=clean_id, fields="mimeType").execute()
        mime_type = file_info.get("mimeType", "")

        if "application/vnd.google-apps.document" in mime_type:
            drive_req = drive_service.files().export_media(fileId=clean_id, mimeType="text/plain")
        else:
            drive_req = drive_service.files().get_media(fileId=clean_id)

        import io

        from googleapiclient.http import MediaIoBaseDownload

        fh = io.BytesIO()
        downloader = MediaIoBaseDownload(fh, drive_req)
        done = False
        while done is False:
            _status, done = downloader.next_chunk()

        doc_text = fh.getvalue().decode("utf-8", errors="ignore")
        doc_text = re.sub(r"[\u200b\u200c\u200d\uFEFF]", "", doc_text)
        doc_text = doc_text.replace("\x0b", "\n")

        pattern = re.compile(r"\{\{\s*(.*?)\s*\}\}|\[\[IF:\s*(.*?)\s*\]\]", re.IGNORECASE)
        seen = set()
        variables = []
        for match in pattern.finditer(doc_text):
            var_name = (match.group(1) or match.group(2) or "").strip()
            if var_name and var_name not in seen:
                variables.append(var_name)
                seen.add(var_name)

        return {"variables": variables}

    except HTTPException as he:
        raise he
    except Exception as e:
        logger.error(f"Error reading template variables: {e}", exc_info=True)
        raise HTTPException(status_code=500, detail=f"Error reading template: {e!s}") from e


@router.post("/import-variables", response_model=dict)
async def import_variables(
    request: ImportVariablesRequest,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_active_user),
):
    """Import variables from a Google Doc template using Google Drive API."""
    try:
        user_settings = (
            db.query(UserSettings).filter(UserSettings.user_id == current_user.id).first()
        )

        variables = []

        template_id = request.templateId
        id_match = re.search(r"/d/([a-zA-Z0-9-_]+)", template_id)
        if id_match:
            template_id = id_match.group(1)

        try:
            creds = get_google_credentials(user_settings)
            drive_service = build("drive", "v3", credentials=creds)

            # First we check mimeType to know how to download
            file_info = drive_service.files().get(fileId=template_id, fields="mimeType").execute()
            mime_type = file_info.get("mimeType", "")

            logger.info(
                f"Fetching Google Doc directly via API: {template_id}, mimeType: {mime_type}"
            )

            if "application/vnd.google-apps.document" in mime_type:
                # It's a native Google Docs, we use export
                drive_req = drive_service.files().export_media(
                    fileId=template_id, mimeType="text/plain"
                )
            else:
                # It is a upload (.docx, .txt, etc.)
                drive_req = drive_service.files().get_media(fileId=template_id)

            import io

            from googleapiclient.http import MediaIoBaseDownload

            fh = io.BytesIO()
            downloader = MediaIoBaseDownload(fh, drive_req)
            done = False
            while done is False:
                _status, done = downloader.next_chunk()

            doc_text = fh.getvalue().decode("utf-8", errors="ignore")

        except HTTPException as he:
            # Fallback for public docs if no auth
            if getattr(he, "status_code", None) == 401:
                export_url = f"https://docs.google.com/document/d/{template_id}/export?format=txt"
                logger.info(f"No auth configured. Try fallback public doc fetch: {export_url}")
                async with httpx.AsyncClient(follow_redirects=True) as client:
                    resp = await client.get(export_url, timeout=30.0)
                if resp.status_code != 200:
                    raise HTTPException(
                        status_code=400,
                        detail="Could not access the document. Check that your Google Drive account is connected.",
                    ) from he
                doc_text = resp.text
            else:
                raise
        except Exception as e:
            logger.error(f"Error accessing Drive API: {e}")
            raise HTTPException(
                status_code=500, detail=f"Error accessing the Google document: {e!s}"
            ) from e

        # Remove zero-width characters and invisible formatting that Google Docs might inject
        doc_text = re.sub(r"[\u200b\u200c\u200d\uFEFF]", "", doc_text)
        # Replace vertical tabs with newlines (Google Docs uses these for soft returns)
        doc_text = doc_text.replace("\x0b", "\n")

        # Extract variables using a single regex to preserve document order
        # Matches either {{var_name}} or [[IF:var_name]]
        pattern = re.compile(r"\{\{\s*(.*?)\s*\}\}|\[\[IF:\s*(.*?)\s*\]\]", re.IGNORECASE)
        found = []
        for match in pattern.finditer(doc_text):
            # match.group(1) is for {{var}}, match.group(2) is for [[IF:var]]
            var_name = match.group(1) or match.group(2)
            if var_name:
                found.append(var_name)
        # Deduplicate while preserving order and ignoring whitespaces
        seen = set()
        for raw_var in found:
            var = raw_var.strip()
            if var and var not in seen:
                variables.append(var)
                seen.add(var)

        logger.info(f"Extracted {len(variables)} variables from Google Doc: {variables}")

        # Get default settings
        default_model = (
            user_settings.default_chat_model
            if user_settings
            and user_settings.default_chat_model
            and user_settings.default_chat_model != "default"
            else (user_settings.model if user_settings and user_settings.model else None)
        )
        if not default_model:
            raise HTTPException(status_code=400, detail="Select a language model in Settings.")
        default_chunks = (
            user_settings.default_chat_chunks
            if user_settings and user_settings.default_chat_chunks
            else 20
        )

        # Get existing variables for this group to avoid duplicates
        existing_vars = (
            db.query(PromptVariable)
            .filter(
                PromptVariable.group_id == request.groupId,
                PromptVariable.user_id == current_user.id,
            )
            .all()
        )
        existing_names = {v.name for v in existing_vars}

        # Parse provider:model format from default_model
        default_provider = "openai"
        if ":" in default_model:
            default_provider, default_model = default_model.split(":", 1)
        else:
            if default_model.startswith("deepseek"):
                default_provider = "deepseek"
            elif default_model.startswith("gemini"):
                default_provider = "gemini"
            elif default_model.startswith("claude"):
                default_provider = "openrouter"
            elif default_model.startswith("gpt") or default_model.startswith("o1"):
                default_provider = "openai"

        from sqlalchemy import func

        min_position = (
            db.query(func.min(PromptVariable.position))
            .filter(
                PromptVariable.group_id == request.groupId,
                PromptVariable.user_id == current_user.id,
            )
            .scalar()
        )

        # Calculate start position to preserve order among imported ones but place them all at the top
        vars_to_add = [v for v in variables if v not in existing_names]
        merged_vars = [v for v in variables if v in existing_names]

        current_pos = (min_position - len(vars_to_add)) if min_position is not None else 0.0

        created_count = 0
        for var_name in variables:
            if var_name not in existing_names:
                new_var = PromptVariable(
                    user_id=current_user.id,
                    group_id=request.groupId,
                    name=var_name,
                    prompt="",  # Empty prompt initially
                    model=default_model,
                    provider=default_provider,
                    chunk_count=default_chunks,
                    position=current_pos,
                    extracted_from="doc",
                )
                db.add(new_var)
                created_count += 1
                current_pos += 1.0

        if created_count > 0:
            db.commit()

        return {
            "success": True,
            "message": f"Imported {created_count} new variables",
            "total_found": len(variables),
            "imported_count": created_count,
            "variables": variables,
            "new_variables": vars_to_add,
            "merged_variables": merged_vars,
        }

    except HTTPException as he:
        raise he
    except Exception as e:
        logger.error(f"Error importing variables: {e}", exc_info=True)
        raise HTTPException(status_code=500, detail=f"Error importing variables: {e!s}") from e
