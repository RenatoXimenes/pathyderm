from typing import Any

from pydantic import BaseModel, Field


class AgentTurnState(BaseModel):
    """
    State Machine (TurnState) for the PathRAG Genetic Orchestrator.
    Replaces the 557 sparse global variables of the monolithic loop.

    Infrastructure Obligation: The fields `scratchpad`, `discovered_facts` and
    `valid_document_ids` must comply with this nomenclature for compatibility
    direct to the `agent_sessions` table in PostgreSQL (SessionPersistence).
    """

    # Session IDs
    thread_uuid: str
    namespace: str
    model_name: str

    # Controle de Fluxo
    current_iteration: int = 0
    max_iterations: int = 5
    is_finished: bool = False

    # Contextual Memory (DB ORM Compatibility)
    # Should maintain the exact structure required by SessionMemory / PostgreSQL
    scratchpad: dict[str, Any] = Field(
        default_factory=lambda: {
            "current_state": "Inicializando agente RAG.",
            "discovered_facts": [],
            "files_read": {},
            "errors_corrections": [],
            "valid_document_ids": [],
        }
    )

    # Historical Chat Memory (OpenAI API / LiteLLM format)
    history_messages: list[dict[str, Any]] = Field(default_factory=list)

    # Auditable Log and Tracking
    trace_items: list[dict[str, Any]] = Field(default_factory=list)
    facts_to_save: list[str] = Field(default_factory=list)

    # Cost Telemetry and Performance
    total_tokens_prompt: int = 0
    total_tokens_completion: int = 0

    # Configuration Injected
    global_config: dict[str, Any] = Field(default_factory=dict)

    class Config:
        arbitrary_types_allowed = True

    @property
    def discovered_facts(self) -> list[str]:
        return self.scratchpad.get("discovered_facts", [])

    @property
    def valid_document_ids(self) -> list[str]:
        return self.scratchpad.get("valid_document_ids", [])
