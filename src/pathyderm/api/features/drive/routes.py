import os

from fastapi import APIRouter, Depends, HTTPException, Query
from google.auth.transport.requests import Request as GoogleRequest
from google.oauth2.credentials import Credentials
from googleapiclient.discovery import build
from googleapiclient.errors import HttpError
from pydantic import BaseModel
from sqlalchemy.orm import Session

from pathyderm.api.auth.jwt_handler import get_current_active_user
from pathyderm.db.orm import Folder, User, UserSettings, get_db

router = APIRouter(prefix="/drive", tags=["Google Drive"])


def get_google_credentials(settings: UserSettings):
    if not settings or not settings.google_access_token:
        raise HTTPException(status_code=401, detail="Google account not linked.")

    client_id = os.getenv("GOOGLE_CLIENT_ID")
    client_secret = os.getenv("GOOGLE_CLIENT_SECRET")

    creds = Credentials(
        token=settings.google_access_token,
        refresh_token=settings.google_refresh_token,
        token_uri="https://oauth2.googleapis.com/token",
        client_id=client_id,
        client_secret=client_secret,
        expiry=settings.google_token_expiry,
    )

    # Force refresh if expired or about to expire in next 5 minutes
    if (creds.expired or not creds.valid) and creds.refresh_token:
        try:
            creds.refresh(GoogleRequest())
        except Exception as e:
            raise HTTPException(
                status_code=401,
                detail=f"Google session expired. Please log in again. ({e!s})",
            ) from e

    return creds


@router.get("/list")
async def list_drive_files(
    folder_id: str | None = None,
    current_user: User = Depends(get_current_active_user),
    db: Session = Depends(get_db),
):
    """
    Lists files and folders from the user's Google Drive.
    If folder_id is provided, lists contents of that folder. Otherwise, lists root.
    """
    settings = db.query(UserSettings).filter(UserSettings.user_id == current_user.id).first()
    creds = get_google_credentials(settings)

    # Save back the refreshed token if it was refreshed
    if creds.token != settings.google_access_token:
        settings.google_access_token = creds.token
        settings.google_token_expiry = creds.expiry
        db.commit()

    try:
        service = build("drive", "v3", credentials=creds)

        query = f"'{folder_id or 'root'}' in parents and trashed = false"

        results = (
            service.files()
            .list(
                q=query,
                pageSize=100,
                fields="nextPageToken, files(id, name, mimeType, modifiedTime, iconLink, webViewLink)",
                orderBy="folder, name",
            )
            .execute()
        )

        items = results.get("files", [])
        return {"files": items}

    except HttpError as error:
        raise HTTPException(status_code=400, detail=f"Google Drive API error: {error}") from error


@router.post("/import")
async def import_drive_files(
    file_ids: list[str],
    folder_id: str | None = Query(
        None, description="PathRAG folder ID to place imported documents"
    ),
    current_user: User = Depends(get_current_active_user),
    db: Session = Depends(get_db),
):
    """
    Downloads files from Google Drive and inserts them into PathRAG.
    """
    settings = db.query(UserSettings).filter(UserSettings.user_id == current_user.id).first()
    creds = get_google_credentials(settings)

    validated_folder_id = None
    if folder_id is not None:
        try:
            validated_folder_id = int(folder_id)
        except ValueError as exc:
            raise HTTPException(status_code=400, detail="Invalid folder_id") from exc

        folder = (
            db.query(Folder)
            .filter(Folder.id == validated_folder_id, Folder.user_id == current_user.id)
            .first()
        )
        if not folder:
            raise HTTPException(status_code=403, detail="Folder not found or unauthorized")

    if creds.token != settings.google_access_token:
        settings.google_access_token = creds.token
        settings.google_token_expiry = creds.expiry
        db.commit()

    try:
        service = build("drive", "v3", credentials=creds)

        imported = []
        errors = []

        import io
        import json
        import os
        import time
        from datetime import datetime

        from pathyderm.api.features.rag_manager import get_user_rag_instance
        from pathyderm.api.services.files.extractor import extract_text_from_file
        from pathyderm.db.orm import Document as DBDocument
        from pathyderm.lib.utils import compute_content_hash

        UPLOAD_DIR = os.getenv("UPLOAD_DIR", "data/uploads")
        os.makedirs(UPLOAD_DIR, exist_ok=True)

        for file_id in file_ids:
            try:
                # Get file metadata
                file_meta = service.files().get(fileId=file_id, fields="name, mimeType").execute()
                name = file_meta.get("name", "Document")
                mime_type = file_meta.get("mimeType", "")

                # Check if it's a google doc (which cannot be downloaded directly via get_media)
                if mime_type.startswith("application/vnd.google-apps"):
                    # Export Google Docs as PDF
                    request = service.files().export_media(
                        fileId=file_id, mimeType="application/pdf"
                    )
                    name = name + ".pdf"
                    mime_type = "application/pdf"
                else:
                    # Download normal file
                    request = service.files().get_media(fileId=file_id)

                file_content_bytes = request.execute()

                # Create secure local file path
                timestamp = datetime.now().strftime("%Y%m%d%H%M%S")
                safe_name = "".join(
                    c for c in name if c.isalnum() or c in (" ", ".", "-", "_")
                ).strip()
                file_location = os.path.join(
                    UPLOAD_DIR, f"{current_user.id}_{timestamp}_{safe_name}"
                )

                with open(file_location, "wb") as buffer:
                    buffer.write(file_content_bytes)

                # Create async-compatible Temp file wrapper pointing to local file
                class TempUploadBytes:
                    def __init__(self, filename, content_bytes):
                        self.filename = filename
                        self.file = io.BytesIO(content_bytes)

                    async def seek(self, pos):
                        self.file.seek(pos)

                    async def read(self):
                        return self.file.read()

                temp_file = TempUploadBytes(name, file_content_bytes)

                # Measure timings for metadata
                t0 = time.time()

                # Extract Text
                (
                    text_content,
                    page_map,
                    extraction_method,
                    api_image_count,
                    _cached_image_count,
                    page_count_extracted,
                ) = await extract_text_from_file(temp_file)

                t1 = time.time()

                if not text_content or len(text_content.strip()) == 0:
                    errors.append({"name": name, "error": "Extracted content is empty."})
                    continue

                # Store in DB
                db_doc = DBDocument(
                    filename=name,
                    content_type=mime_type,
                    file_size=len(file_content_bytes),
                    file_path=file_location,
                    folder_id=validated_folder_id,
                    user_id=current_user.id,
                    status="processing",
                )
                db.add(db_doc)
                db.commit()
                db.refresh(db_doc)

                doc_hash_id = compute_content_hash(text_content, prefix="doc-")

                # Get correct user RAG instance
                user_rag = get_user_rag_instance(
                    db,
                    current_user.id,
                    namespace=str(validated_folder_id) if validated_folder_id else None,
                )

                # Insert into RAG logic
                try:
                    t2 = time.time()
                    await user_rag.ainsert(
                        text_content,
                        doc_metadata={
                            "filename": name,
                            "document_id": db_doc.id,
                            "page_map": page_map,
                        },
                    )
                    t3 = time.time()

                    db_doc.status = "completed"
                    db_doc.processed_at = datetime.now()
                    db_doc.doc_hash_id = doc_hash_id
                    db_doc.processing_meta = json.dumps(
                        {
                            "total": t3 - t0,
                            "extraction": t1 - t0,
                            "llm_extraction": 0,  # Placeholder
                            "vectorization": t3 - t2,
                            "extraction_method": extraction_method,
                            "api_image_count": api_image_count,
                            "page_count": page_count_extracted,
                        }
                    )
                except Exception as rag_e:
                    db_doc.status = "failed"
                    db_doc.error_message = f"RAG insertion failed: {rag_e!s}"
                    errors.append({"name": name, "error": db_doc.error_message})

                db.commit()

                if db_doc.status == "completed":
                    imported.append(name)

            except Exception as e:
                errors.append({"id": file_id, "error": str(e)})

        return {"imported": imported, "errors": errors}

    except HttpError as error:
        raise HTTPException(status_code=400, detail=f"Google Drive API error: {error}") from error


@router.get("/folders")
async def list_drive_folders(
    current_user: User = Depends(get_current_active_user), db: Session = Depends(get_db)
):
    """
    Lists all folders from the user's Google Drive.
    """
    settings = db.query(UserSettings).filter(UserSettings.user_id == current_user.id).first()
    creds = get_google_credentials(settings)

    if creds.token != settings.google_access_token:
        settings.google_access_token = creds.token
        settings.google_token_expiry = creds.expiry
        db.commit()

    try:
        service = build("drive", "v3", credentials=creds)

        query = "mimeType='application/vnd.google-apps.folder' and trashed=false"

        results = (
            service.files()
            .list(
                q=query,
                pageSize=1000,
                fields="nextPageToken, files(id, name, modifiedTime, webViewLink)",
                orderBy="name",
            )
            .execute()
        )

        folders = results.get("files", [])
        return {"folders": folders}

    except HttpError as error:
        raise HTTPException(status_code=400, detail=f"Google Drive API error: {error}") from error


class CreateFolderRequest(BaseModel):
    name: str
    parent_id: str | None = None


@router.post("/folders")
async def create_drive_folder(
    request: CreateFolderRequest,
    current_user: User = Depends(get_current_active_user),
    db: Session = Depends(get_db),
):
    """
    Creates a new folder in the user's Google Drive.
    """
    settings = db.query(UserSettings).filter(UserSettings.user_id == current_user.id).first()
    creds = get_google_credentials(settings)

    if creds.token != settings.google_access_token:
        settings.google_access_token = creds.token
        settings.google_token_expiry = creds.expiry
        db.commit()

    try:
        service = build("drive", "v3", credentials=creds)

        file_metadata = {
            "name": request.name,
            "mimeType": "application/vnd.google-apps.folder",
        }

        if request.parent_id:
            file_metadata["parents"] = [request.parent_id]

        folder = (
            service.files().create(body=file_metadata, fields="id, name, webViewLink").execute()
        )

        return {"folder": folder}

    except HttpError as error:
        raise HTTPException(status_code=400, detail=f"Google Drive API error: {error}") from error
