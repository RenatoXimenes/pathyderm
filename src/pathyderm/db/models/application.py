import datetime
import uuid

from pgvector.sqlalchemy import Vector
from sqlalchemy import (
    Boolean,
    Column,
    DateTime,
    Float,
    ForeignKey,
    ForeignKeyConstraint,
    Index,
    Integer,
    String,
    Text,
    UniqueConstraint,
)
from sqlalchemy.dialects.postgresql import JSONB, UUID
from sqlalchemy.orm import relationship

from pathyderm.db.base import Base


# Define User model
class User(Base):
    __tablename__ = "users"

    id = Column(Integer, primary_key=True, index=True)
    username = Column(String, unique=True, index=True)
    email = Column(String, unique=True, index=True)
    hashed_password = Column(String)
    created_at = Column(DateTime, default=datetime.datetime.utcnow)
    theme = Column(String, nullable=True, default="blue")
    is_admin = Column(Boolean, default=False)

    # Relationships
    threads = relationship("Thread", back_populates="user")
    chats = relationship("Chat", back_populates="user")
    documents = relationship("Document", back_populates="user")
    settings = relationship("UserSettings", back_populates="user", uselist=False)


# Define Thread model
class Thread(Base):
    __tablename__ = "threads"

    id = Column(Integer, primary_key=True, index=True)
    uuid = Column(String, unique=True, index=True)
    user_id = Column(Integer, ForeignKey("users.id"))
    title = Column(String, nullable=True)
    created_at = Column(DateTime, default=datetime.datetime.utcnow)
    updated_at = Column(
        DateTime, default=datetime.datetime.utcnow, onupdate=datetime.datetime.utcnow
    )
    is_deleted = Column(Boolean, default=False)
    folder_id = Column(Integer, ForeignKey("folders.id"), nullable=True)

    # Relationships
    user = relationship("User", back_populates="threads")
    chats = relationship("Chat", back_populates="thread", cascade="all, delete-orphan")


# Define Chat model
class Chat(Base):
    __tablename__ = "chats"

    id = Column(Integer, primary_key=True, index=True)
    user_id = Column(Integer, ForeignKey("users.id"))
    thread_id = Column(Integer, ForeignKey("threads.id"))
    role = Column(String)  # 'user' or 'system'
    message = Column(Text)
    context = Column(Text, nullable=True)  # JSON string of text units
    created_at = Column(DateTime, default=datetime.datetime.utcnow)

    # Relationships
    user = relationship("User", back_populates="chats")
    thread = relationship("Thread", back_populates="chats")


# Define AgentTrace model for SOTA auditing
class AgentTrace(Base):
    __tablename__ = "agent_traces"

    id = Column(Integer, primary_key=True, index=True)
    thread_uuid = Column(
        String, index=True, nullable=False
    )  # Connect to Thread.uuid for cross-chat traceability
    user_id = Column(
        Integer, ForeignKey("users.id"), nullable=True
    )  # Optional, for simplified running
    model = Column(String, nullable=True)  # Main orchestrator model used
    input_question = Column(Text, nullable=True)
    final_answer = Column(Text, nullable=True)
    execution_trace = Column(
        JSONB, nullable=False, default=list
    )  # Structured array of all steps, tools, outputs and reasoning
    total_duration_ms = Column(Integer, nullable=True)  # Total response time in milliseconds
    llm_commit_id = Column(String, nullable=True)  # ID of last AI commit in L-Git repository
    created_at = Column(DateTime, default=datetime.datetime.utcnow, index=True)

    user = relationship("User")


def prune_agent_traces(
    db, user_id: int = None, thread_uuid: str = None, keep_last_n_threads: int = 100
):
    """
    Keeps only the tracks (AgentTrace) connected to the last N (100) conversations (Threads) created by the user.
    The excess tracks will be permanently deleted from the database to save space.
    """
    try:
        from sqlalchemy import desc, select

        # If you don't have user_id, find out from the own thread
        if not user_id and thread_uuid:
            res = db.execute(select(Thread.user_id).where(Thread.uuid == thread_uuid)).fetchone()
            if res and res[0] is not None:
                user_id = res[0]

        if not user_id:
            import logging

            logging.warning(
                "[PruneAgentTraces] Não foi possível inferir o user_id. Pruning abortado para preservar integridade global."
            )
            return

        # Find the UUIDs of the last N threads of this user
        stmt = (
            select(Thread.uuid)
            .where(Thread.user_id == user_id)
            .order_by(desc(Thread.created_at))
            .limit(keep_last_n_threads)
        )
        recent_thread_uuids = [row[0] for row in db.execute(stmt).fetchall()]

        # Remove the user’s agent traces for threads outside this recent set.
        if recent_thread_uuids:
            # We also update new traces setting user_id directly over them just in case
            db.execute(
                AgentTrace.__table__.update()
                .where(AgentTrace.user_id.is_(None), AgentTrace.thread_uuid == thread_uuid)
                .values(user_id=user_id)
            )

            db.query(AgentTrace).filter(
                AgentTrace.user_id == user_id, AgentTrace.thread_uuid.notin_(recent_thread_uuids)
            ).delete(synchronize_session=False)
            db.commit()
    except Exception as e:
        db.rollback()
        import logging

        logging.error(f"[PruneAgentTraces] Falha ao executar o garbage collector: {e}")


# Define TestRun model for QA Accuracy evaluations
class TestRun(Base):
    __tablename__ = "test_runs"

    id = Column(Integer, primary_key=True, index=True)
    user_id = Column(Integer, ForeignKey("users.id"))
    llm_commit_id = Column(String, nullable=True)
    agent_model = Column(String)
    test_llm_model = Column(String)
    total_questions = Column(Integer, default=0)
    correct_answers = Column(Integer, default=0)
    accuracy = Column(Float, default=0.0)
    created_at = Column(DateTime, default=datetime.datetime.utcnow)

    # Relationships
    user = relationship("User")
    evaluations = relationship("TestEvaluation", back_populates="run", cascade="all, delete-orphan")


# Define TestEvaluation model for QA questions
class TestEvaluation(Base):
    __tablename__ = "test_evaluations"

    id = Column(Integer, primary_key=True, index=True)
    run_id = Column(Integer, ForeignKey("test_runs.id"))
    agent_trace_id = Column(Integer, ForeignKey("agent_traces.id"), nullable=True)
    question = Column(Text)
    expected_answer = Column(Text)
    generated_answer = Column(Text)
    is_correct = Column(Boolean)
    professor_feedback = Column(Text)
    # Phase 1 of the modular plane: trace per step (rerank, generate, etc).
    # Structure: list of {module, input_count, output_count, top_chunks, params, latency_ms}
    # It allows you to answer "why this question failed" without redoing the run.
    module_trace_json = Column(JSONB, nullable=True, default=list)
    # Model effectively solved (may differ from default_chat_model
    # When you start using custom/local route, you're critical of playing runs.
    resolved_model = Column(String(255), nullable=True)
    created_at = Column(DateTime, default=datetime.datetime.utcnow)

    # Relationships
    run = relationship("TestRun", back_populates="evaluations")
    agent_trace = relationship("AgentTrace")


# Define Document model
class Document(Base):
    __tablename__ = "documents"

    id = Column(Integer, primary_key=True, index=True)
    user_id = Column(Integer, ForeignKey("users.id"))
    filename = Column(String)
    content_type = Column(String)
    file_path = Column(String)
    file_size = Column(Integer)
    uploaded_at = Column(DateTime, default=datetime.datetime.utcnow)
    status = Column(String, nullable=True)
    processed_at = Column(DateTime, nullable=True)
    error_message = Column(Text, nullable=True)
    doc_hash_id = Column(String, nullable=True)
    folder_id = Column(Integer, ForeignKey("folders.id"), nullable=True)
    processing_meta = Column(
        Text, nullable=True
    )  # JSON string for storing processing metadata (timings, etc.)
    content_preview = Column(Text, nullable=True)  # Text preview for quick display
    page_count = Column(Integer, default=0)  # Number of pages in the document
    extraction_method = Column(String, nullable=True)  # 'docling' or 'olmocr'
    extracted_text = Column(
        Text, nullable=True
    )  # Persisted extracted text (Markdown) to avoid re-extraction on view

    # Relationships
    user = relationship("User", back_populates="documents")
    folder = relationship("Folder", back_populates="documents")

    # Define Folder model

    __table_args__ = (
        Index("idx_documents_uploaded_at", "uploaded_at"),
        Index("idx_documents_user_id", "user_id"),
    )


class Folder(Base):
    __tablename__ = "folders"
    __table_args__ = (UniqueConstraint("user_id", "name", name="uq_folders_user_id_name"),)

    id = Column(Integer, primary_key=True, index=True)
    user_id = Column(Integer, ForeignKey("users.id"))
    name = Column(String)
    embedding_provider = Column(String, nullable=True)
    embedding_model = Column(String, nullable=True)
    # Optional fact-triples extraction override for this folder.
    # None = inherits user config (advanced_config.fact_triples_enabled).
    # True/False = explicit override (admin calls for a specific folder
    # who benefits from de factoids, turns it off to narrators).
    fact_triples_enabled = Column(Boolean, nullable=True)
    created_at = Column(DateTime, default=datetime.datetime.utcnow)

    # Relationships
    user = relationship("User", back_populates="folders")
    documents = relationship("Document", back_populates="folder", cascade="all, delete-orphan")


# Update User model to include folders relationship
User.folders = relationship("Folder", back_populates="user")


# Define UserSettings model
class UserSettings(Base):
    __tablename__ = "user_settings"

    id = Column(Integer, primary_key=True, index=True)
    user_id = Column(Integer, ForeignKey("users.id"), unique=True, index=True)
    provider = Column(String, nullable=True)  # 'openai', 'deepseek', 'gemini'
    embedding_provider = Column(String, nullable=True)  # 'openai', 'deepseek', 'gemini'
    openai_api_key = Column(Text, nullable=True)
    deepinfra_api_key = Column(Text, nullable=True)
    extraction_engine = Column(String, nullable=True, default="docling")  # 'docling' or 'olmocr'
    olmocr_safety_enabled = Column(Boolean, default=True)
    olmocr_max_pages = Column(Integer, default=10)
    entity_types = Column(Text, nullable=True)  # Comma-separated list of entity types
    extraction_instructions = Column(Text, nullable=True)  # Custom instructions for extraction
    exclude_headers_footers = Column(Boolean, default=False)  # New setting
    include_id_in_lines = Column(Boolean, default=False)  # Include IDs in lines
    deepseek_api_key = Column(Text, nullable=True)
    gemini_api_key = Column(Text, nullable=True)
    openrouter_api_key = Column(Text, nullable=True)
    custom_api_key = Column(Text, nullable=True)
    jina_api_key = Column(Text, nullable=True)
    stt_model = Column(String, nullable=True)
    dedup_llm_enabled = Column(Boolean, default=False)
    dedup_llm_model = Column(String, nullable=True)
    custom_api_base_url = Column(String, nullable=True)
    custom_api_model = Column(String, nullable=True)
    mimo_api_key = Column(Text, nullable=True)
    mimo_model = Column(String, nullable=True)
    moonshot_api_key = Column(Text, nullable=True)
    anthropic_api_key = Column(Text, nullable=True)
    zai_api_key = Column(Text, nullable=True)
    mistral_api_key = Column(Text, nullable=True)
    cohere_api_key = Column(Text, nullable=True)
    xai_api_key = Column(Text, nullable=True)
    perplexity_api_key = Column(Text, nullable=True)
    groq_api_key = Column(Text, nullable=True)
    sambanova_api_key = Column(Text, nullable=True)
    together_api_key = Column(Text, nullable=True)
    fireworks_api_key = Column(Text, nullable=True)
    siliconflow_api_key = Column(Text, nullable=True)
    huggingface_api_key = Column(Text, nullable=True)
    aws_access_key = Column(Text, nullable=True)
    aws_secret_key = Column(Text, nullable=True)
    aws_region = Column(Text, nullable=True)
    azure_api_key = Column(Text, nullable=True)
    azure_endpoint = Column(Text, nullable=True)
    ollama_base_url = Column(Text, nullable=True)
    model = Column(String, nullable=True)
    embedding_model = Column(String, nullable=True)
    chunk_token_size = Column(Integer, nullable=True, default=600)
    chunk_overlap_token_size = Column(Integer, nullable=True, default=80)
    max_token_for_text_unit = Column(Integer, nullable=True, default=4000)
    max_concurrent_docs = Column(Integer, nullable=True, default=5)
    concurrent_requests = Column(Integer, nullable=True, default=16)
    concurrent_requests_llm = Column(Integer, nullable=True, default=8)
    concurrent_requests_embedding = Column(Integer, nullable=True, default=24)
    concurrent_requests_rerank = Column(Integer, nullable=True, default=4)
    app_script_webhook_url = Column(Text, nullable=True)  # New setting
    google_docs_folder_id = Column(String, nullable=True)  # Persisted folder ID

    google_access_token = Column(Text, nullable=True)
    google_refresh_token = Column(Text, nullable=True)
    google_token_expiry = Column(DateTime, nullable=True)
    gemini_oauth_token = Column(Text, nullable=True)
    gemini_refresh_token = Column(Text, nullable=True)
    gemini_token_expiry = Column(DateTime, nullable=True)
    openai_access_token = Column(Text, nullable=True)
    openai_refresh_token = Column(Text, nullable=True)
    openai_token_expiry = Column(DateTime, nullable=True)
    openai_account_id = Column(String, nullable=True)
    allowed_models = Column(Text, nullable=True)  # JSON list of allowed model IDs
    custom_openrouter_models = Column(
        Text, nullable=True
    )  # JSON list of {id, name} for user-added OpenRouter models
    models_pricing = Column(
        Text, nullable=True
    )  # JSON object mapping model name to pricing { "model": {"input": 0.15, "output": 0.60} }

    # Chat Defaults
    default_chat_model = Column(String, default="default")
    secondary_chat_model = Column(String, nullable=True)
    default_chat_tokens = Column(Integer, default=4000)
    default_chat_chunks = Column(Integer, default=20)

    # Prompt Defaults
    default_prompt_model = Column(String, default="default")
    secondary_prompt_model = Column(String, nullable=True)
    default_prompt_chunks = Column(Integer, default=20)

    # Keyword Extraction Model (fast model for intent extraction - Layer 3: Single shot)
    keyword_extraction_model = Column(String, nullable=True)  # e.g. 'openai:gpt-4o-mini'

    # Worker Agent Model (Iterative model for body sub-agents - Layer 2)
    worker_agent_model = Column(String, nullable=True)  # e.g. 'gemini-2.0-flash'

    # Agent max iterations: 0 = auto (model decides when to stop), >0 = fixed limit
    agent_max_iterations = Column(Integer, nullable=True, default=0)

    # Reasoning toggle per role: injects reasoning={enabled:true} via extra_body for OpenRouter/compatible
    enable_reasoning_main = Column(Boolean, default=False)  # Agente Principal (Orquestrador)
    enable_reasoning_worker = Column(Boolean, default=False)  # Sub-Agente Investigador
    enable_reasoning_keyword = Column(Boolean, default=False)  # Keyword Extractor

    # Test Evaluator Model (Professora)
    test_llm_model = Column(String, nullable=True)

    # Show/hide reasoning output (only for main model - controls include_reasoning param)
    show_reasoning_main = Column(Boolean, default=True)

    # Advanced Configuration JSONB (Tools toggles, throttling, limits, etc.)
    advanced_config = Column(JSONB, nullable=True, default=dict)

    created_at = Column(DateTime, default=datetime.datetime.utcnow)
    updated_at = Column(
        DateTime, default=datetime.datetime.utcnow, onupdate=datetime.datetime.utcnow
    )

    # Relationships
    user = relationship("User", back_populates="settings")


# Define SystemPrompt model
class SystemPrompt(Base):
    __tablename__ = "system_prompts"

    id = Column(Integer, primary_key=True, index=True)
    user_id = Column(Integer, ForeignKey("users.id"), index=True)
    name = Column(String, index=True)  # e.g. AGENT_MAIN, WORKER_EXTRACTOR
    category = Column(String)  # e.g. Orchestrator, Worker, Rules
    content = Column(Text)  # The overridden prompt string

    created_at = Column(DateTime, default=datetime.datetime.utcnow)
    updated_at = Column(
        DateTime, default=datetime.datetime.utcnow, onupdate=datetime.datetime.utcnow
    )

    user = relationship("User")


# Define FactTriple model — SOTA factoid retrieval layer (Arquitetura 2)
#
# Atomic triples (subject, predicate, object) extracted during ingestion
# when fact_triples_enabled=True. Indexed by embedding of
# "subject predicate" for direct semantic retrieval. Used by
# pathrag_search to enrich factoroid responses before traditional flow.
#
# Opt-in (default off). Adds ~30-50% cost of tokens in ingestion;
# in query-time reduces LLM calls and increases accuracy in factoids.
class FactTriple(Base):
    __tablename__ = "rag_fact_triples"

    id = Column(Integer, primary_key=True, index=True)
    namespace = Column(String, index=True)  # user_{uid}_folder_{fid}
    subject = Column(Text)
    # Normalized subject (NFKD + lowercase + no accents) for fast-path
    # by LIKE/=. Kept purposely denormalized to avoid CPU on query-time.
    subject_norm = Column(Text, index=True, nullable=True)
    predicate = Column(Text)
    object = Column(Text)
    # Chunk ID where the triple was extracted (for citation + audit)
    source_id = Column(String, index=True)
    # Legible document name (for IU)
    doc_id = Column(String, nullable=False, index=True)
    # Confidence of extractor (0-1, default 1.0)
    confidence = Column(Float, nullable=True, default=1.0)
    # Extra metadata (page, line_range, etc.)
    meta = Column(JSONB, nullable=True, default=dict)
    # Name of the model of embedding used (unambiguation searches when user swaps model).
    # It follows the same pattern as chunk_embeddings / node_embeddings.
    model_name = Column(Text, nullable=True)
    # Vector without fixed dim — pgvector accepts dynamic dimension since 0.5.0,
    # same strategy as other system embeddings.
    embedding = Column(Vector, nullable=True)
    created_at = Column(DateTime, default=datetime.datetime.utcnow)

    __table_args__ = (
        ForeignKeyConstraint(
            ["namespace", "doc_id"],
            ["rag_documents.namespace", "rag_documents.id"],
            name="fk_rag_fact_triples_doc",
            ondelete="CASCADE",
        ),
        Index("idx_rag_fact_triples_subject_norm", "subject_norm"),
        Index("idx_rag_fact_triples_namespace", "namespace"),
    )


# Define ImageCache model for global deduplication
class ImageCache(Base):
    __tablename__ = "image_cache"

    id = Column(Integer, primary_key=True, index=True)
    image_hash = Column(String, unique=True, index=True)  # MD5 or pHash
    text_content = Column(Text)  # Extracted text (Markdown)
    image_data = Column(Text, nullable=True)  # Base64 image data for cache
    created_at = Column(DateTime, default=datetime.datetime.utcnow)


# Define DocumentTemplate model
class DocumentTemplate(Base):
    __tablename__ = "document_templates"

    id = Column(Integer, primary_key=True, index=True)
    user_id = Column(Integer, ForeignKey("users.id"))
    name = Column(String)
    template_id = Column(String)  # Google Doc ID or URL
    created_at = Column(DateTime, default=datetime.datetime.utcnow)

    # Relationships
    user = relationship("User", back_populates="document_templates")


# Define PromptGroup model
class PromptGroup(Base):
    __tablename__ = "prompt_groups"

    id = Column(Integer, primary_key=True, index=True)
    user_id = Column(Integer, ForeignKey("users.id"))
    name = Column(String)
    description = Column(String, nullable=True)
    template_id = Column(
        Integer, ForeignKey("document_templates.id"), nullable=True
    )  # Selected template for this group
    folder_id = Column(Integer, ForeignKey("folders.id"), nullable=True)  # Context folder for RAG
    output_filename = Column(String, nullable=True)  # Default output filename
    output_folder_id = Column(String, nullable=True)  # Default output folder ID (Google Drive)
    system_prompt = Column(Text, nullable=True)  # Default system prompt for this group
    auto_extract_arrays = Column(Boolean, default=False)  # Auto-extract arrays into sub-variables
    created_at = Column(DateTime, default=datetime.datetime.utcnow)
    updated_at = Column(
        DateTime, default=datetime.datetime.utcnow, onupdate=datetime.datetime.utcnow
    )

    # Relationships
    user = relationship("User", back_populates="prompt_groups")
    variables = relationship("PromptVariable", back_populates="group", cascade="all, delete-orphan")
    template = relationship("DocumentTemplate")


# Define PromptVariable model
class PromptVariable(Base):
    __tablename__ = "prompt_variables"

    id = Column(Integer, primary_key=True, index=True)
    user_id = Column(Integer, ForeignKey("users.id"))
    group_id = Column(Integer, ForeignKey("prompt_groups.id"), nullable=True)  # Link to group
    name = Column(String)
    prompt = Column(Text, nullable=True)
    retrieval_query = Column(Text, nullable=True)
    value = Column(Text, nullable=True)
    context = Column(Text, nullable=True)  # JSON string of text units
    context_data = Column(Text, nullable=True)  # JSON string of full context data
    folder_id = Column(Integer, ForeignKey("folders.id"), nullable=True)
    provider = Column(String, nullable=True)
    model = Column(String, nullable=True)
    chunk_count = Column(Integer, default=20)
    position = Column(Float, default=0)
    extracted_from = Column(String, nullable=True)  # doc or form
    created_at = Column(DateTime, default=datetime.datetime.utcnow)
    updated_at = Column(
        DateTime, default=datetime.datetime.utcnow, onupdate=datetime.datetime.utcnow
    )

    # Relationships
    user = relationship("User", back_populates="prompt_variables")
    group = relationship("PromptGroup", back_populates="variables")
    group = relationship("PromptGroup", back_populates="variables")
    folder = relationship("Folder")
    chunks = relationship(
        "PromptVariableChunk", back_populates="variable", cascade="all, delete-orphan"
    )


# Define PromptVariableChunk model
class PromptVariableChunk(Base):
    __tablename__ = "prompt_variable_chunks"

    id = Column(Integer, primary_key=True, index=True)
    prompt_variable_id = Column(Integer, ForeignKey("prompt_variables.id"))
    chunk_id = Column(String)  # References rag_documents.id or chunk_embeddings.chunk_id

    # Relationships
    variable = relationship("PromptVariable", back_populates="chunks")


# Define Form model
class Form(Base):
    __tablename__ = "forms"

    id = Column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4, index=True)
    user_id = Column(Integer, ForeignKey("users.id"))
    folder_id = Column(Integer, ForeignKey("folders.id", ondelete="SET NULL"), nullable=True)
    name = Column(String(255), nullable=False)
    description = Column(Text, nullable=True)
    logo_url = Column(String(1024), nullable=True)
    theme_color = Column(String(50), default="#3B82F6")
    is_public = Column(Boolean, default=False)
    is_active = Column(Boolean, default=True)
    schema = Column(JSONB, nullable=False, default=list)
    settings = Column(JSONB, default=dict)
    created_at = Column(DateTime, default=datetime.datetime.utcnow)
    updated_at = Column(
        DateTime, default=datetime.datetime.utcnow, onupdate=datetime.datetime.utcnow
    )

    # Relationships
    user = relationship("User", back_populates="forms")
    folder = relationship("Folder")
    responses = relationship("FormResponse", back_populates="form", cascade="all, delete-orphan")


# Define FormResponse model
class FormResponse(Base):
    __tablename__ = "form_responses"

    id = Column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4, index=True)
    form_id = Column(UUID(as_uuid=True), ForeignKey("forms.id", ondelete="CASCADE"))
    responder_ip = Column(String(45), nullable=True)
    responder_user_agent = Column(Text, nullable=True)
    responder_name = Column(String(255), nullable=True)
    data = Column(JSONB, nullable=False, default=dict)
    completion_time_seconds = Column(Integer, nullable=True)
    status = Column(String(50), default="submitted")
    created_at = Column(DateTime, default=datetime.datetime.utcnow)
    updated_at = Column(
        DateTime, default=datetime.datetime.utcnow, onupdate=datetime.datetime.utcnow
    )

    # Relationships
    form = relationship("Form", back_populates="responses")


# Define TokenLog model for auditing
class TokenLog(Base):
    __tablename__ = "token_logs"

    id = Column(Integer, primary_key=True, index=True)
    user_id = Column(Integer, ForeignKey("users.id"), nullable=True)
    folder_id = Column(Integer, ForeignKey("folders.id"), nullable=True, index=True)
    thread_uuid = Column(String, nullable=True, index=True)
    model = Column(String, nullable=False)
    action = Column(String, default="extraction")  # extraction, chat, etc.
    prompt_tokens = Column(Integer, default=0)
    completion_tokens = Column(Integer, default=0)
    reasoning_tokens = Column(Integer, default=0)
    total_tokens = Column(Integer, default=0)
    cost_usd = Column(Float, default=0.0)
    created_at = Column(DateTime, default=datetime.datetime.utcnow)

    # Relationships
    user = relationship("User")
    folder = relationship("Folder")


# Update User model to include prompt_variables relationship
User.prompt_variables = relationship(
    "PromptVariable", back_populates="user", cascade="all, delete-orphan"
)
User.prompt_groups = relationship(
    "PromptGroup", back_populates="user", cascade="all, delete-orphan"
)
User.document_templates = relationship(
    "DocumentTemplate", back_populates="user", cascade="all, delete-orphan"
)
User.forms = relationship("Form", back_populates="user", cascade="all, delete-orphan")
