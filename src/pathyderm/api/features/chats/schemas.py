from datetime import datetime

from pydantic import BaseModel


# Thread schemas
class ThreadBase(BaseModel):
    title: str | None = None


class ThreadCreate(ThreadBase):
    folder_id: int | None = None


class ThreadResponse(ThreadBase):
    id: int
    uuid: str
    user_id: int
    title: str | None = None
    folder_id: int | None = None
    created_at: datetime
    updated_at: datetime

    model_config = {"from_attributes": True}


class ThreadList(BaseModel):
    threads: list[ThreadResponse]

    model_config = {"from_attributes": True}


# Chat schemas
class ChatBase(BaseModel):
    message: str
    role: str = "user"


class ChatCreate(ChatBase):
    thread_id: int | None = None
    thread_uuid: str | None = None
    llm_provider: str | None = None
    model: str | None = None
    max_tokens: int | None = None
    history_limit: int | None = 5
    folder_id: int | None = None
    top_k: int | None = None  # when None, falls in user_settings.default_chat_chunks
    max_token_for_text_unit: int | None = None
    agent_mode: bool = False
    vcd_mode: bool = False
    long_context: bool = False
    graph_mode: bool = (
        True  # True=PathRAG (hybrid graph+vector+BM25), False=pure RAG (naive vector+BM25)
    )
    document_ids: list[str] | None = None


class ChatResponse(ChatBase):
    id: int
    user_id: int
    thread_id: int
    context: str | None = None
    created_at: datetime

    model_config = {"from_attributes": True}


class ChatList(BaseModel):
    chats: list[ChatResponse]

    model_config = {"from_attributes": True}


class ThreadWithChats(ThreadResponse):
    chats: list[ChatResponse] = []

    model_config = {"from_attributes": True}


# Auto-Memory schemas
class NamespaceMemoryView(BaseModel):
    namespace: str
    facts: list[str]
    valid_ids: list[str]
    id_to_filename: dict | None = None


class NamespaceMemoryUpdate(BaseModel):
    facts: list[str]
    valid_ids: list[str]


# Agent Trace Schemas
from typing import Any


class AgentTraceStep(BaseModel):
    id: str
    type: (
        str  # 'reasoning', 'tool_call', 'tool_output', 'final_answer', 'llm_call', 'token', 'meta'
    )
    tool_name: str | None = None
    inputs: dict[str, Any] | None = None
    output: str | None = None
    thoughts: str | None = None
    meta: dict[str, Any] | None = None
    duration_ms: int | None = None
    tokens_prompt: int | None = None
    tokens_completion: int | None = None
    status: str | None = None


class AgentTraceLog(BaseModel):
    thread_uuid: str
    model: str
    input_question: str
    steps: list[AgentTraceStep] = []
    final_answer: str = ""
    total_duration_ms: int | None = None


class AgentTraceResponse(BaseModel):
    id: int
    thread_uuid: str
    user_id: int | None = None
    model: str | None = None
    input_question: str | None = None
    final_answer: str | None = None
    execution_trace: list[dict[str, Any]] = []
    total_duration_ms: int | None = None
    created_at: datetime

    model_config = {"from_attributes": True}
