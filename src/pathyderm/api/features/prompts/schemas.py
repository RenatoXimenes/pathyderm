from datetime import datetime

from pydantic import BaseModel


class PromptVariableBase(BaseModel):
    name: str
    prompt: str | None = None
    retrieval_query: str | None = None
    value: str | None = None
    folder_id: int | None = None
    provider: str | None = None
    model: str | None = None
    group_id: int | None = None
    chunk_count: int | None = 20
    context_tokens: int | None = None
    position: float | None = 0
    extracted_from: str | None = None


class PromptVariableCreate(PromptVariableBase):
    pass


class PromptVariableUpdate(BaseModel):
    name: str | None = None
    prompt: str | None = None
    retrieval_query: str | None = None
    value: str | None = None
    context_data: str | None = None
    folder_id: int | None = None
    provider: str | None = None
    model: str | None = None
    group_id: int | None = None
    chunk_ids: list[str] | None = None
    chunk_count: int | None = None
    context_tokens: int | None = None
    position: float | None = None
    extracted_from: str | None = None


class PromptVariableResponse(PromptVariableBase):
    id: int
    user_id: int
    created_at: datetime
    updated_at: datetime
    context: str | None = None
    context_data: str | None = None
    chunk_ids: list[str] | None = None

    model_config = {"from_attributes": True}


class DocumentTemplateBase(BaseModel):
    name: str
    template_id: str


class DocumentTemplateCreate(DocumentTemplateBase):
    pass


class DocumentTemplateResponse(DocumentTemplateBase):
    id: int
    user_id: int
    created_at: datetime

    model_config = {"from_attributes": True}


class PromptGroupBase(BaseModel):
    name: str
    description: str | None = None
    template_id: int | None = None
    folder_id: int | None = None
    output_filename: str | None = None
    output_folder_id: str | None = None
    system_prompt: str | None = None
    auto_extract_arrays: bool | None = False


class PromptGroupCreate(PromptGroupBase):
    pass


class PromptGroupUpdate(BaseModel):
    name: str | None = None
    description: str | None = None
    template_id: int | None = None
    folder_id: int | None = None
    output_filename: str | None = None
    output_folder_id: str | None = None
    system_prompt: str | None = None
    auto_extract_arrays: bool | None = None


class PromptGroupResponse(PromptGroupBase):
    id: int
    user_id: int
    created_at: datetime
    updated_at: datetime
    template: DocumentTemplateResponse | None = None

    model_config = {"from_attributes": True}


class PromptVariableGenerateRequest(BaseModel):
    prompt: str
    folder_id: int | None = None
    provider: str | None = None
    model: str | None = None
    chunk_count: int | None = None
    max_token_for_text_unit: int | None = None
    system_prompt: str | None = None
    variables: list[dict] | None = None
    agentMode: bool | None = False
    form_response_id: str | None = None
    document_ids: list[str] | None = None
    retrieval_query: str | None = None


class DocumentGenerationRequest(BaseModel):
    templateId: str
    fileName: str
    folderId: str | None = None
    data: dict


class ImportVariablesRequest(BaseModel):
    templateId: str
    groupId: int
