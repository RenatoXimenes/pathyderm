from datetime import datetime

from pydantic import BaseModel


class DocumentBase(BaseModel):
    filename: str
    content_type: str


class DocumentCreate(DocumentBase):
    file_size: int
    file_path: str


class DocumentResponse(DocumentBase):
    id: int
    user_id: int
    file_size: int
    uploaded_at: datetime
    status: str | None = None
    processed_at: datetime | None = None
    error_message: str | None = None
    processing_meta: str | None = None

    model_config = {"from_attributes": True}


class DocumentList(BaseModel):
    documents: list[DocumentResponse]

    model_config = {"from_attributes": True}


class UploadStatus(BaseModel):
    filename: str
    content_type: str
    progress: float  # 0-100 percentage
    status: str  # "processing", "completed", "failed"
    message: str | None = None
    document_id: int | None = None
