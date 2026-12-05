from datetime import datetime
from typing import Any
from uuid import UUID

from pydantic import AliasChoices, BaseModel, ConfigDict, Field


# Shared schemas
class FormBase(BaseModel):
    name: str = Field(..., title="Form Name", max_length=255)
    description: str | None = None
    logo_url: str | None = Field(None, title="Optional Logo URL", max_length=1024)
    theme_color: str | None = Field("#3B82F6", max_length=50)
    is_public: bool | None = False
    is_active: bool | None = True
    schema_def: list[dict[str, Any]] = Field(
        default_factory=list,
        validation_alias=AliasChoices("schema", "schema_def"),
        serialization_alias="schema",
    )
    settings: dict[str, Any] | None = Field(default_factory=dict)
    folder_id: int | None = None


class FormCreate(FormBase):
    pass


class FormUpdate(BaseModel):
    name: str | None = Field(None, max_length=255)
    description: str | None = None
    logo_url: str | None = Field(None, max_length=1024)
    theme_color: str | None = Field(None, max_length=50)
    is_public: bool | None = None
    is_active: bool | None = None
    schema_def: list[dict[str, Any]] | None = Field(
        None,
        validation_alias=AliasChoices("schema", "schema_def"),
        serialization_alias="schema",
    )
    settings: dict[str, Any] | None = None
    folder_id: int | None = None


class FormResponse(FormBase):
    id: UUID
    user_id: int
    created_at: datetime
    updated_at: datetime

    model_config = ConfigDict(from_attributes=True, populate_by_name=True)


# Form Response Schemas
class FormResponseBase(BaseModel):
    responder_ip: str | None = Field(None, max_length=45)
    responder_user_agent: str | None = None
    responder_name: str | None = Field(None, max_length=255)
    data: dict[str, Any] = Field(default_factory=dict)
    completion_time_seconds: int | None = None
    status: str | None = Field("submitted", max_length=50)


class FormResponseCreate(FormResponseBase):
    pass


class FormResponseUpdate(BaseModel):
    data: dict[str, Any] | None = None
    status: str | None = Field(None, max_length=50)


class FormResponseModel(FormResponseBase):
    id: UUID
    form_id: UUID
    created_at: datetime
    updated_at: datetime

    model_config = ConfigDict(from_attributes=True, populate_by_name=True)


class FormResponseListItem(BaseModel):
    id: UUID
    form_id: UUID
    created_at: datetime
    updated_at: datetime
    responder_name: str | None = None
    status: str | None = None

    model_config = ConfigDict(from_attributes=True, populate_by_name=True)


class GenerateFormSchemaRequest(BaseModel):
    instructions: str
    system_prompt: str
    provider: str | None = None
    model: str | None = None
    agentMode: bool | None = False
