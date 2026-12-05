import base64
import io
import logging
from uuid import UUID

from fastapi import APIRouter, Depends, HTTPException, Request, status
from googleapiclient.discovery import build
from googleapiclient.http import MediaIoBaseUpload
from sqlalchemy import desc, true
from sqlalchemy.orm import Session

from pathyderm.api.auth.jwt_handler import get_current_user
from pathyderm.api.features.drive.routes import get_google_credentials
from pathyderm.api.features.rag_manager import get_user_rag_instance
from pathyderm.db.orm import Form, FormResponse, User, UserSettings, get_db
from pathyderm.lib.base import QueryParam

from . import schemas

logger = logging.getLogger(__name__)
router = APIRouter(prefix="/forms", tags=["Forms"])

# --- Form Endpoints ---


@router.post("/", response_model=schemas.FormResponse, status_code=status.HTTP_201_CREATED)
async def create_form(
    form: schemas.FormCreate,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    db_form = Form(
        user_id=current_user.id,
        folder_id=form.folder_id,
        name=form.name,
        description=form.description,
        logo_url=form.logo_url,
        theme_color=form.theme_color,
        is_public=form.is_public,
        is_active=form.is_active,
        schema=form.schema_def,
        settings=form.settings,
    )
    db.add(db_form)
    db.commit()
    db.refresh(db_form)
    return db_form


@router.get("/", response_model=list[schemas.FormResponse])
async def list_forms(
    folder_id: int | None = None,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    query = db.query(Form).filter(Form.user_id == current_user.id)
    if folder_id is not None:
        query = query.filter(Form.folder_id == folder_id)
    return query.order_by(desc(Form.created_at)).all()


@router.get("/public", response_model=list[schemas.FormResponse])
async def list_public_forms(db: Session = Depends(get_db)):
    """Endpoint for listing all active and public forms."""
    forms = (
        db.query(Form)
        .filter(Form.is_active == true(), Form.is_public == true())
        .order_by(desc(Form.created_at))
        .all()
    )
    return forms


@router.get("/public/{form_id}", response_model=schemas.FormResponse)
async def get_public_form(form_id: UUID, db: Session = Depends(get_db)):
    """Endpoint for rendering forms without authentication."""
    db_form = db.query(Form).filter(Form.id == form_id).first()
    if not db_form:
        raise HTTPException(status_code=404, detail="Form not found")
    if not db_form.is_public:
        raise HTTPException(status_code=403, detail="Form is private")
    if not db_form.is_active:
        raise HTTPException(status_code=403, detail="Form is no longer accepting responses")
    return db_form


@router.get("/public/{form_id}/responses", response_model=list[schemas.FormResponseModel])
async def list_public_form_responses(
    form_id: UUID,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    """Endpoint for listing form responses publicly."""
    db_form = db.query(Form).filter(Form.id == form_id).first()
    if not db_form:
        raise HTTPException(status_code=404, detail="Form not found")

    if db_form.user_id != current_user.id:
        raise HTTPException(status_code=403, detail="Not authorized")

    if not db_form.is_active:
        raise HTTPException(status_code=403, detail="Form is no longer active")

    if not db_form.is_public:
        raise HTTPException(status_code=403, detail="Form responses are private")

    responses = (
        db.query(FormResponse)
        .filter(FormResponse.form_id == form_id)
        .order_by(desc(FormResponse.created_at))
        .all()
    )
    return responses


@router.get("/{form_id}", response_model=schemas.FormResponse)
async def get_form(
    form_id: UUID,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    db_form = db.query(Form).filter(Form.id == form_id).first()
    if not db_form:
        raise HTTPException(status_code=404, detail="Form not found")

    # Anyone can view public forms. If not public, must be the owner.
    if not db_form.is_public and db_form.user_id != current_user.id:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Not authorized to access this form",
        )

    return db_form


@router.put("/{form_id}", response_model=schemas.FormResponse)
async def update_form(
    form_id: UUID,
    form_update: schemas.FormUpdate,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    db_form = db.query(Form).filter(Form.id == form_id, Form.user_id == current_user.id).first()
    if not db_form:
        raise HTTPException(status_code=404, detail="Form not found")

    update_data = form_update.model_dump(exclude_unset=True, by_alias=True)
    for key, value in update_data.items():
        setattr(db_form, key, value)

    db.commit()
    db.refresh(db_form)
    return db_form


@router.delete("/{form_id}", status_code=status.HTTP_204_NO_CONTENT)
async def delete_form(
    form_id: UUID,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    db_form = db.query(Form).filter(Form.id == form_id, Form.user_id == current_user.id).first()
    if not db_form:
        raise HTTPException(status_code=404, detail="Form not found")

    db.delete(db_form)
    db.commit()
    return None


@router.post("/generate-schema", response_model=dict)
async def generate_form_schema(
    request: schemas.GenerateFormSchemaRequest,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    """Generate a JSON schema array for a form using PathRAG"""
    try:
        if not request.instructions or not request.instructions.strip():
            raise HTTPException(status_code=400, detail="Instructions cannot be empty")

        llm_override = {}
        if request.provider:
            llm_override["provider"] = request.provider
        if request.model:
            llm_override["model"] = request.model
        if request.agentMode:
            llm_override["agent_mode"] = request.agentMode

        logger.info(f"Getting RAG instance for user {current_user.id} (Form Schema Generation)")
        rag = get_user_rag_instance(db, current_user.id, llm_override=llm_override)

        final_prompt = f"User instruction:\n{request.instructions}"

        logger.info(f"Querying PathRAG for form schema generation: {final_prompt[:100]}...")

        response_text, _context_data, _retrieval_info = await rag.aquery(
            final_prompt,
            param=QueryParam(
                mode="hybrid",
                max_token_for_text_unit=4000,
                max_token_for_global_context=4000,
                max_token_for_local_context=4000,
                history_messages=[],
                system_prompt=request.system_prompt,
                top_k=0,  # No context needed, purely generation
            ),
        )

        if not response_text:
            logger.warning("PathRAG returned empty response for form schema generation")
            return {"schema": "[]"}

        # Extract JSON if it's wrapped in markdown code blocks
        import re

        json_match = re.search(r"```(?:json)?\s*(.*?)```", response_text, re.DOTALL | re.IGNORECASE)
        if json_match:
            response_text = json_match.group(1)

        # Fallback: find outermost array brackets
        start_idx = response_text.find("[")
        end_idx = response_text.rfind("]")
        if start_idx != -1 and end_idx != -1 and end_idx >= start_idx:
            response_text = response_text[start_idx : end_idx + 1]

        logger.info(f"Form schema generation successful, length: {len(response_text)}")
        return {"schema": response_text.strip()}

    except Exception as e:
        logger.error(f"Error generating form schema: {e}", exc_info=True)
        raise HTTPException(status_code=500, detail=f"Error generating schema: {e!s}") from e


# --- Form Response Endpoints ---


@router.post(
    "/{form_id}/responses",
    response_model=schemas.FormResponseModel,
    status_code=status.HTTP_201_CREATED,
)
async def submit_response(
    form_id: UUID,
    response: schemas.FormResponseCreate,
    request: Request,
    db: Session = Depends(get_db),
):
    """Can be submitted anonymously if the form is public, or requires auth if we enforced it (but keeping it open for now, controlled by form visiblity)."""
    db_form = db.query(Form).filter(Form.id == form_id).first()
    if not db_form:
        raise HTTPException(status_code=404, detail="Form not found")

    if not db_form.is_public:
        raise HTTPException(status_code=403, detail="Form is private")

    if not db_form.is_active:
        raise HTTPException(status_code=403, detail="Form is no longer accepting responses")

    # Capture IP from request if not provided
    client_ip = response.responder_ip or request.client.host if request.client else None
    user_agent = response.responder_user_agent or request.headers.get("user-agent")

    # Security: do not trigger owner-scoped Drive uploads from anonymous/public submissions.
    # Keep submitted payload as-is.

    db_response = FormResponse(
        form_id=form_id,
        responder_ip=client_ip,
        responder_user_agent=user_agent,
        responder_name=response.responder_name,
        data=response.data,
        completion_time_seconds=response.completion_time_seconds,
        status=response.status,
    )
    db.add(db_response)
    db.commit()
    db.refresh(db_response)
    return db_response


async def _handle_drive_uploads(
    db: Session, db_form: Form, data: dict, responder_name: str | None = None
):
    """Refactored helper to upload base64 files to Google Drive if configured in the form schema."""
    form_schema = db_form.schema or []
    files_to_upload = []

    for field in form_schema:
        if field.get("type") == "file" and field.get("driveFolderId"):
            var_name = field.get("name")
            if data.get(var_name):
                b64_data = data[var_name]
                if isinstance(b64_data, str) and b64_data.startswith("data:"):
                    files_to_upload.append((var_name, field["driveFolderId"], b64_data))

    if files_to_upload:
        try:
            settings = (
                db.query(UserSettings).filter(UserSettings.user_id == db_form.user_id).first()
            )
            if settings and settings.google_access_token:
                creds = get_google_credentials(settings)
                if creds.token != settings.google_access_token:
                    settings.google_access_token = creds.token
                    settings.google_token_expiry = creds.expiry
                    db.commit()

                service = build("drive", "v3", credentials=creds)

                for var_name, folder_id, b64_data in files_to_upload:
                    try:
                        header, encoded = b64_data.split(",", 1)
                        mime_type = header.split(";")[0].split(":")[1]

                        file_ext = ""
                        if mime_type == "application/pdf":
                            file_ext = ".pdf"
                        elif mime_type in ["image/jpeg", "image/jpg"]:
                            file_ext = ".jpg"
                        elif mime_type == "image/png":
                            file_ext = ".png"
                        elif mime_type == "text/plain":
                            file_ext = ".txt"
                        elif (
                            mime_type
                            == "application/vnd.openxmlformats-officedocument.wordprocessingml.document"
                        ):
                            file_ext = ".docx"

                        decoded_data = base64.b64decode(encoded)
                        file_obj = io.BytesIO(decoded_data)

                        resp_name = responder_name or "Anonymous"
                        filename = f"Form_{db_form.name}_{resp_name}{file_ext}"

                        file_metadata = {"name": filename, "parents": [folder_id]}
                        media = MediaIoBaseUpload(file_obj, mimetype=mime_type, resumable=True)

                        uploaded_file = (
                            service.files()
                            .create(
                                body=file_metadata,
                                media_body=media,
                                fields="id, webViewLink",
                            )
                            .execute()
                        )

                        # Replace the base64 string with the link
                        data[var_name] = uploaded_file.get("webViewLink") or uploaded_file.get("id")
                    except Exception as e:
                        logger.error(f"Failed to upload file to drive for form {db_form.id}: {e!s}")
            else:
                logger.warning(f"Google Drive token missing for form owner {db_form.user_id}")
        except Exception as e:
            logger.error(f"Drive upload process failed: {e!s}")


@router.post(
    "/{form_id}/responses/owner",
    response_model=schemas.FormResponseModel,
    status_code=status.HTTP_201_CREATED,
)
async def create_response_as_owner(
    form_id: UUID,
    response: schemas.FormResponseCreate,
    request: Request,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    """Authenticated endpoint for form owner to create responses, bypassing is_public/is_active checks."""
    db_form = db.query(Form).filter(Form.id == form_id, Form.user_id == current_user.id).first()
    if not db_form:
        raise HTTPException(status_code=404, detail="Form not found or not authorized")

    client_ip = response.responder_ip or request.client.host if request.client else None
    user_agent = response.responder_user_agent or request.headers.get("user-agent")

    db_response = FormResponse(
        form_id=form_id,
        responder_ip=client_ip,
        responder_user_agent=user_agent,
        responder_name=response.responder_name or "Prompt Design",
        data=response.data,
        completion_time_seconds=response.completion_time_seconds,
        status=response.status or "partial",
    )
    db.add(db_response)
    db.commit()
    db.refresh(db_response)
    return db_response


@router.put("/responses/{response_id}", response_model=schemas.FormResponseModel)
async def update_public_response(
    response_id: UUID,
    response_update: schemas.FormResponseUpdate,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    """Allows updating a response directly using its ID (used for immediate edits right after submission)."""
    db_response = (
        db.query(FormResponse)
        .join(Form)
        .filter(FormResponse.id == response_id, Form.user_id == current_user.id)
        .first()
    )
    if not db_response:
        raise HTTPException(status_code=404, detail="Response not found or unauthorized")

    if response_update.data is not None:
        db_form = db.query(Form).filter(Form.id == db_response.form_id).first()
        if db_form:
            await _handle_drive_uploads(
                db, db_form, response_update.data, db_response.responder_name
            )
        db_response.data = response_update.data
        from sqlalchemy.orm.attributes import flag_modified

        flag_modified(db_response, "data")
    if response_update.status is not None:
        db_response.status = response_update.status

    db.commit()
    db.refresh(db_response)
    return db_response


@router.get("/responses/all", response_model=list[schemas.FormResponseModel])
async def list_all_form_responses(
    db: Session = Depends(get_db), current_user: User = Depends(get_current_user)
):
    # User can fetch all their form responses across all forms
    responses = (
        db.query(FormResponse)
        .join(Form)
        .filter(Form.user_id == current_user.id)
        .order_by(desc(FormResponse.created_at))
        .all()
    )
    return responses


@router.get("/{form_id}/responses", response_model=list[schemas.FormResponseModel])
async def list_form_responses(
    form_id: UUID,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    # Only owner can view responses
    db_form = db.query(Form).filter(Form.id == form_id, Form.user_id == current_user.id).first()
    if not db_form:
        raise HTTPException(status_code=404, detail="Form not found or you don't have permission")

    responses = (
        db.query(FormResponse)
        .filter(FormResponse.form_id == form_id)
        .order_by(desc(FormResponse.created_at))
        .all()
    )
    return responses


@router.get("/{form_id}/responses/metadata", response_model=list[schemas.FormResponseListItem])
async def list_form_responses_metadata(
    form_id: UUID,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    # Lightweight list used by prompt-design dropdowns (without response payload)
    db_form = db.query(Form).filter(Form.id == form_id, Form.user_id == current_user.id).first()
    if not db_form:
        raise HTTPException(status_code=404, detail="Form not found or you don't have permission")

    rows = (
        db.query(
            FormResponse.id,
            FormResponse.form_id,
            FormResponse.created_at,
            FormResponse.updated_at,
            FormResponse.responder_name,
            FormResponse.status,
        )
        .filter(FormResponse.form_id == form_id)
        .order_by(desc(FormResponse.created_at))
        .all()
    )

    return [
        schemas.FormResponseListItem(
            id=row.id,
            form_id=row.form_id,
            created_at=row.created_at,
            updated_at=row.updated_at,
            responder_name=row.responder_name,
            status=row.status,
        )
        for row in rows
    ]


@router.get("/responses/{response_id}", response_model=schemas.FormResponseModel)
async def get_response(
    response_id: UUID,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    # Need to verify if the user owns the form that this response belongs to
    db_response = (
        db.query(FormResponse)
        .join(Form)
        .filter(FormResponse.id == response_id, Form.user_id == current_user.id)
        .first()
    )

    if not db_response:
        raise HTTPException(
            status_code=404, detail="Response not found or you don't have permission"
        )

    return db_response


@router.delete("/responses/{response_id}", status_code=status.HTTP_204_NO_CONTENT)
async def delete_response(
    response_id: UUID,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    db_response = (
        db.query(FormResponse)
        .join(Form)
        .filter(FormResponse.id == response_id, Form.user_id == current_user.id)
        .first()
    )

    if not db_response:
        raise HTTPException(
            status_code=404, detail="Response not found or you don't have permission"
        )

    db.delete(db_response)
    db.commit()
    return None
