"""initial schema

Revision ID: pathyderm_initial
Revises:
Create Date: 2026-12-04 20:28:44.221756+00:00

"""

from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa
from pgvector.sqlalchemy import Vector
from sqlalchemy.dialects import postgresql

# revision identifiers, used by Alembic.
revision: str = "pathyderm_initial"
down_revision: Union[str, Sequence[str], None] = None
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.execute("CREATE EXTENSION IF NOT EXISTS vector")
    op.execute("CREATE EXTENSION IF NOT EXISTS pg_trgm")
    op.create_table(
        "agent_instructions",
        sa.Column("id", sa.Integer(), nullable=False),
        sa.Column("scope", sa.Text(), nullable=False),
        sa.Column("namespace", sa.Text(), nullable=True),
        sa.Column("folder_id", sa.Text(), nullable=True),
        sa.Column("content", sa.Text(), nullable=False),
        sa.Column("priority", sa.Integer(), server_default=sa.text("0"), nullable=True),
        sa.Column("active", sa.Boolean(), server_default=sa.text("true"), nullable=True),
        sa.Column(
            "created_at", sa.DateTime(timezone=True), server_default=sa.text("now()"), nullable=True
        ),
        sa.CheckConstraint(
            "scope IN ('global', 'workspace', 'folder')", name="agent_instructions_scope_check"
        ),
        sa.PrimaryKeyConstraint("id"),
    )
    op.create_index("idx_agent_instructions_active", "agent_instructions", ["active"], unique=False)
    op.create_index(
        "idx_agent_instructions_scope", "agent_instructions", ["scope", "namespace"], unique=False
    )
    op.create_table(
        "agent_namespace_memory",
        sa.Column("id", sa.Integer(), nullable=False),
        sa.Column("namespace", sa.String(length=255), nullable=False),
        sa.Column(
            "facts",
            postgresql.JSONB(astext_type=sa.Text()),
            server_default=sa.text("'[]'::jsonb"),
            nullable=True,
        ),
        sa.Column(
            "valid_ids",
            postgresql.JSONB(astext_type=sa.Text()),
            server_default=sa.text("'[]'::jsonb"),
            nullable=True,
        ),
        sa.Column("created_at", sa.DateTime(), server_default=sa.text("now()"), nullable=True),
        sa.Column("updated_at", sa.DateTime(), server_default=sa.text("now()"), nullable=True),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint("namespace"),
    )
    op.create_index(
        "idx_agent_ns_memory_namespace", "agent_namespace_memory", ["namespace"], unique=False
    )
    op.create_table(
        "agent_sessions",
        sa.Column("id", sa.Integer(), nullable=False),
        sa.Column("thread_uuid", sa.Text(), nullable=False),
        sa.Column("namespace", sa.Text(), nullable=False),
        sa.Column("query_original", sa.Text(), nullable=True),
        sa.Column(
            "scratchpad",
            postgresql.JSONB(astext_type=sa.Text()),
            server_default=sa.text("'{}'::jsonb"),
            nullable=True,
        ),
        sa.Column(
            "discovered_facts",
            postgresql.JSONB(astext_type=sa.Text()),
            server_default=sa.text("'[]'::jsonb"),
            nullable=True,
        ),
        sa.Column(
            "valid_document_ids",
            postgresql.JSONB(astext_type=sa.Text()),
            server_default=sa.text("'[]'::jsonb"),
            nullable=True,
        ),
        sa.Column(
            "messages_compact",
            postgresql.JSONB(astext_type=sa.Text()),
            server_default=sa.text("'[]'::jsonb"),
            nullable=True,
        ),
        sa.Column("iteration_count", sa.Integer(), server_default=sa.text("0"), nullable=True),
        sa.Column("status", sa.Text(), server_default="active", nullable=True),
        sa.Column(
            "created_at", sa.DateTime(timezone=True), server_default=sa.text("now()"), nullable=True
        ),
        sa.Column(
            "updated_at", sa.DateTime(timezone=True), server_default=sa.text("now()"), nullable=True
        ),
        sa.PrimaryKeyConstraint("id"),
    )
    op.create_index("idx_agent_sessions_status", "agent_sessions", ["status"], unique=False)
    op.create_index("idx_agent_sessions_thread", "agent_sessions", ["thread_uuid"], unique=False)
    op.create_table(
        "graph_nodes",
        sa.Column("namespace", sa.Text(), nullable=False),
        sa.Column("node_id", sa.Text(), nullable=False),
        sa.Column("data", postgresql.JSONB(astext_type=sa.Text()), nullable=True),
        sa.Column("source", sa.Text(), nullable=True),
        sa.Column("chunk_ids", postgresql.JSONB(astext_type=sa.Text()), nullable=True),
        sa.PrimaryKeyConstraint("namespace", "node_id"),
    )
    op.create_index(
        "gin_graph_nodes_data", "graph_nodes", ["data"], unique=False, postgresql_using="gin"
    )
    op.create_table(
        "image_cache",
        sa.Column("id", sa.Integer(), nullable=False),
        sa.Column("image_hash", sa.String(), nullable=True),
        sa.Column("text_content", sa.Text(), nullable=True),
        sa.Column("image_data", sa.Text(), nullable=True),
        sa.Column("created_at", sa.DateTime(), nullable=True),
        sa.PrimaryKeyConstraint("id"),
    )
    op.create_index(op.f("ix_image_cache_id"), "image_cache", ["id"], unique=False)
    op.create_index(op.f("ix_image_cache_image_hash"), "image_cache", ["image_hash"], unique=True)
    op.create_table(
        "llm_audit_events",
        sa.Column("id", sa.UUID(), nullable=False),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.Column("role", sa.String(length=64), nullable=False),
        sa.Column("setting_used", sa.String(length=128), nullable=False),
        sa.Column("provider", sa.String(length=64), nullable=False),
        sa.Column("model", sa.String(length=128), nullable=False),
        sa.Column("prompt_hash", sa.String(length=64), nullable=False),
        sa.Column("input_tokens", sa.Integer(), nullable=True),
        sa.Column("output_tokens", sa.Integer(), nullable=True),
        sa.Column("latency_ms", sa.Integer(), nullable=False),
        sa.Column("cost_usd", sa.Numeric(precision=10, scale=6), nullable=True),
        sa.Column("trace_id", sa.String(length=64), nullable=False),
        sa.Column("parent_trace_id", sa.String(length=64), nullable=True),
        sa.Column("status", sa.String(length=16), nullable=False),
        sa.Column("error_type", sa.String(length=128), nullable=True),
        sa.Column("error_message", sa.String(length=500), nullable=True),
        sa.Column(
            "extra_metadata", sa.JSON(), server_default=sa.text("'{}'::json"), nullable=False
        ),
        sa.PrimaryKeyConstraint("id"),
    )
    op.create_index(
        "ix_llm_audit_created_at_desc",
        "llm_audit_events",
        [sa.literal_column("created_at DESC")],
        unique=False,
    )
    op.create_index(op.f("ix_llm_audit_events_model"), "llm_audit_events", ["model"], unique=False)
    op.create_index(
        op.f("ix_llm_audit_events_parent_trace_id"),
        "llm_audit_events",
        ["parent_trace_id"],
        unique=False,
    )
    op.create_index(
        op.f("ix_llm_audit_events_prompt_hash"), "llm_audit_events", ["prompt_hash"], unique=False
    )
    op.create_index(
        op.f("ix_llm_audit_events_provider"), "llm_audit_events", ["provider"], unique=False
    )
    op.create_index(op.f("ix_llm_audit_events_role"), "llm_audit_events", ["role"], unique=False)
    op.create_index(
        op.f("ix_llm_audit_events_status"), "llm_audit_events", ["status"], unique=False
    )
    op.create_index(
        op.f("ix_llm_audit_events_trace_id"), "llm_audit_events", ["trace_id"], unique=False
    )
    op.create_index(
        "ix_llm_audit_provider_model_status",
        "llm_audit_events",
        ["provider", "model", "status"],
        unique=False,
    )
    op.create_index(
        "ix_llm_audit_trace_parent",
        "llm_audit_events",
        ["trace_id", "parent_trace_id"],
        unique=False,
    )
    op.create_table(
        "users",
        sa.Column("id", sa.Integer(), nullable=False),
        sa.Column("username", sa.String(), nullable=True),
        sa.Column("email", sa.String(), nullable=True),
        sa.Column("hashed_password", sa.String(), nullable=True),
        sa.Column("created_at", sa.DateTime(), nullable=True),
        sa.Column("theme", sa.String(), nullable=True),
        sa.Column("is_admin", sa.Boolean(), nullable=True),
        sa.PrimaryKeyConstraint("id"),
    )
    op.create_index(op.f("ix_users_email"), "users", ["email"], unique=True)
    op.create_index(op.f("ix_users_id"), "users", ["id"], unique=False)
    op.create_index(op.f("ix_users_username"), "users", ["username"], unique=True)
    op.create_table(
        "agent_traces",
        sa.Column("id", sa.Integer(), nullable=False),
        sa.Column("thread_uuid", sa.String(), nullable=False),
        sa.Column("user_id", sa.Integer(), nullable=True),
        sa.Column("model", sa.String(), nullable=True),
        sa.Column("input_question", sa.Text(), nullable=True),
        sa.Column("final_answer", sa.Text(), nullable=True),
        sa.Column("execution_trace", postgresql.JSONB(astext_type=sa.Text()), nullable=False),
        sa.Column("total_duration_ms", sa.Integer(), nullable=True),
        sa.Column("llm_commit_id", sa.String(), nullable=True),
        sa.Column("created_at", sa.DateTime(), nullable=True),
        sa.ForeignKeyConstraint(
            ["user_id"],
            ["users.id"],
        ),
        sa.PrimaryKeyConstraint("id"),
    )
    op.create_index(
        op.f("ix_agent_traces_created_at"), "agent_traces", ["created_at"], unique=False
    )
    op.create_index(op.f("ix_agent_traces_id"), "agent_traces", ["id"], unique=False)
    op.create_index(
        op.f("ix_agent_traces_thread_uuid"), "agent_traces", ["thread_uuid"], unique=False
    )
    op.create_table(
        "document_templates",
        sa.Column("id", sa.Integer(), nullable=False),
        sa.Column("user_id", sa.Integer(), nullable=True),
        sa.Column("name", sa.String(), nullable=True),
        sa.Column("template_id", sa.String(), nullable=True),
        sa.Column("created_at", sa.DateTime(), nullable=True),
        sa.ForeignKeyConstraint(
            ["user_id"],
            ["users.id"],
        ),
        sa.PrimaryKeyConstraint("id"),
    )
    op.create_index(op.f("ix_document_templates_id"), "document_templates", ["id"], unique=False)
    op.create_table(
        "folders",
        sa.Column("id", sa.Integer(), nullable=False),
        sa.Column("user_id", sa.Integer(), nullable=True),
        sa.Column("name", sa.String(), nullable=True),
        sa.Column("embedding_provider", sa.String(), nullable=True),
        sa.Column("embedding_model", sa.String(), nullable=True),
        sa.Column("fact_triples_enabled", sa.Boolean(), nullable=True),
        sa.Column("created_at", sa.DateTime(), nullable=True),
        sa.ForeignKeyConstraint(
            ["user_id"],
            ["users.id"],
        ),
        sa.PrimaryKeyConstraint("id"),
    )
    op.create_index(op.f("ix_folders_id"), "folders", ["id"], unique=False)
    op.create_table(
        "graph_edges",
        sa.Column("namespace", sa.Text(), nullable=False),
        sa.Column("source_id", sa.Text(), nullable=False),
        sa.Column("target_id", sa.Text(), nullable=False),
        sa.Column("relation_type", sa.Text(), nullable=False),
        sa.Column("data", postgresql.JSONB(astext_type=sa.Text()), nullable=True),
        sa.Column("source", sa.Text(), nullable=True),
        sa.Column("chunk_ids", postgresql.JSONB(astext_type=sa.Text()), nullable=True),
        sa.ForeignKeyConstraint(
            ["namespace", "source_id"],
            ["graph_nodes.namespace", "graph_nodes.node_id"],
            name="graph_edges_source_fkey",
            ondelete="CASCADE",
        ),
        sa.ForeignKeyConstraint(
            ["namespace", "target_id"],
            ["graph_nodes.namespace", "graph_nodes.node_id"],
            name="graph_edges_target_fkey",
            ondelete="CASCADE",
        ),
        sa.PrimaryKeyConstraint("namespace", "source_id", "target_id", "relation_type"),
    )
    op.create_index(
        "gin_graph_edges_data", "graph_edges", ["data"], unique=False, postgresql_using="gin"
    )
    op.create_index(
        "idx_graph_edges_source", "graph_edges", ["namespace", "source_id"], unique=False
    )
    op.create_index(
        "idx_graph_edges_target", "graph_edges", ["namespace", "target_id"], unique=False
    )
    op.create_table(
        "node_embeddings",
        sa.Column("namespace", sa.Text(), nullable=False),
        sa.Column("node_id", sa.Text(), nullable=False),
        sa.Column("embedding", Vector(), nullable=True),
        sa.Column("model_name", sa.Text(), server_default="text-embedding-3-small", nullable=False),
        sa.Column("meta", postgresql.JSONB(astext_type=sa.Text()), nullable=True),
        sa.Column("created_at", sa.DateTime(), server_default=sa.text("now()"), nullable=True),
        sa.ForeignKeyConstraint(
            ["namespace", "node_id"],
            ["graph_nodes.namespace", "graph_nodes.node_id"],
            ondelete="CASCADE",
        ),
        sa.PrimaryKeyConstraint("namespace", "node_id", "model_name"),
    )
    op.create_index(
        "gin_node_embeddings_meta",
        "node_embeddings",
        ["meta"],
        unique=False,
        postgresql_using="gin",
    )
    op.create_table(
        "system_prompts",
        sa.Column("id", sa.Integer(), nullable=False),
        sa.Column("user_id", sa.Integer(), nullable=True),
        sa.Column("name", sa.String(), nullable=True),
        sa.Column("category", sa.String(), nullable=True),
        sa.Column("content", sa.Text(), nullable=True),
        sa.Column("created_at", sa.DateTime(), nullable=True),
        sa.Column("updated_at", sa.DateTime(), nullable=True),
        sa.ForeignKeyConstraint(
            ["user_id"],
            ["users.id"],
        ),
        sa.PrimaryKeyConstraint("id"),
    )
    op.create_index(op.f("ix_system_prompts_id"), "system_prompts", ["id"], unique=False)
    op.create_index(op.f("ix_system_prompts_name"), "system_prompts", ["name"], unique=False)
    op.create_index(op.f("ix_system_prompts_user_id"), "system_prompts", ["user_id"], unique=False)
    op.create_table(
        "test_runs",
        sa.Column("id", sa.Integer(), nullable=False),
        sa.Column("user_id", sa.Integer(), nullable=True),
        sa.Column("llm_commit_id", sa.String(), nullable=True),
        sa.Column("agent_model", sa.String(), nullable=True),
        sa.Column("test_llm_model", sa.String(), nullable=True),
        sa.Column("total_questions", sa.Integer(), nullable=True),
        sa.Column("correct_answers", sa.Integer(), nullable=True),
        sa.Column("accuracy", sa.Float(), nullable=True),
        sa.Column("created_at", sa.DateTime(), nullable=True),
        sa.ForeignKeyConstraint(
            ["user_id"],
            ["users.id"],
        ),
        sa.PrimaryKeyConstraint("id"),
    )
    op.create_index(op.f("ix_test_runs_id"), "test_runs", ["id"], unique=False)
    op.create_table(
        "user_settings",
        sa.Column("id", sa.Integer(), nullable=False),
        sa.Column("user_id", sa.Integer(), nullable=True),
        sa.Column("provider", sa.String(), nullable=True),
        sa.Column("embedding_provider", sa.String(), nullable=True),
        sa.Column("openai_api_key", sa.Text(), nullable=True),
        sa.Column("deepinfra_api_key", sa.Text(), nullable=True),
        sa.Column("extraction_engine", sa.String(), nullable=True),
        sa.Column("olmocr_safety_enabled", sa.Boolean(), nullable=True),
        sa.Column("olmocr_max_pages", sa.Integer(), nullable=True),
        sa.Column("entity_types", sa.Text(), nullable=True),
        sa.Column("extraction_instructions", sa.Text(), nullable=True),
        sa.Column("exclude_headers_footers", sa.Boolean(), nullable=True),
        sa.Column("include_id_in_lines", sa.Boolean(), nullable=True),
        sa.Column("deepseek_api_key", sa.Text(), nullable=True),
        sa.Column("gemini_api_key", sa.Text(), nullable=True),
        sa.Column("openrouter_api_key", sa.Text(), nullable=True),
        sa.Column("custom_api_key", sa.Text(), nullable=True),
        sa.Column("jina_api_key", sa.Text(), nullable=True),
        sa.Column("stt_model", sa.String(), nullable=True),
        sa.Column("dedup_llm_enabled", sa.Boolean(), nullable=True),
        sa.Column("dedup_llm_model", sa.String(), nullable=True),
        sa.Column("custom_api_base_url", sa.String(), nullable=True),
        sa.Column("custom_api_model", sa.String(), nullable=True),
        sa.Column("mimo_api_key", sa.Text(), nullable=True),
        sa.Column("mimo_model", sa.String(), nullable=True),
        sa.Column("moonshot_api_key", sa.Text(), nullable=True),
        sa.Column("anthropic_api_key", sa.Text(), nullable=True),
        sa.Column("zai_api_key", sa.Text(), nullable=True),
        sa.Column("mistral_api_key", sa.Text(), nullable=True),
        sa.Column("cohere_api_key", sa.Text(), nullable=True),
        sa.Column("xai_api_key", sa.Text(), nullable=True),
        sa.Column("perplexity_api_key", sa.Text(), nullable=True),
        sa.Column("groq_api_key", sa.Text(), nullable=True),
        sa.Column("sambanova_api_key", sa.Text(), nullable=True),
        sa.Column("together_api_key", sa.Text(), nullable=True),
        sa.Column("fireworks_api_key", sa.Text(), nullable=True),
        sa.Column("siliconflow_api_key", sa.Text(), nullable=True),
        sa.Column("huggingface_api_key", sa.Text(), nullable=True),
        sa.Column("aws_access_key", sa.Text(), nullable=True),
        sa.Column("aws_secret_key", sa.Text(), nullable=True),
        sa.Column("aws_region", sa.Text(), nullable=True),
        sa.Column("azure_api_key", sa.Text(), nullable=True),
        sa.Column("azure_endpoint", sa.Text(), nullable=True),
        sa.Column("ollama_base_url", sa.Text(), nullable=True),
        sa.Column("model", sa.String(), nullable=True),
        sa.Column("embedding_model", sa.String(), nullable=True),
        sa.Column("chunk_token_size", sa.Integer(), nullable=True),
        sa.Column("chunk_overlap_token_size", sa.Integer(), nullable=True),
        sa.Column("max_token_for_text_unit", sa.Integer(), nullable=True),
        sa.Column("max_concurrent_docs", sa.Integer(), nullable=True),
        sa.Column("concurrent_requests", sa.Integer(), nullable=True),
        sa.Column("concurrent_requests_llm", sa.Integer(), nullable=True),
        sa.Column("concurrent_requests_embedding", sa.Integer(), nullable=True),
        sa.Column("concurrent_requests_rerank", sa.Integer(), nullable=True),
        sa.Column("app_script_webhook_url", sa.Text(), nullable=True),
        sa.Column("google_docs_folder_id", sa.String(), nullable=True),
        sa.Column("google_access_token", sa.Text(), nullable=True),
        sa.Column("google_refresh_token", sa.Text(), nullable=True),
        sa.Column("google_token_expiry", sa.DateTime(), nullable=True),
        sa.Column("gemini_oauth_token", sa.Text(), nullable=True),
        sa.Column("gemini_refresh_token", sa.Text(), nullable=True),
        sa.Column("gemini_token_expiry", sa.DateTime(), nullable=True),
        sa.Column("openai_access_token", sa.Text(), nullable=True),
        sa.Column("openai_refresh_token", sa.Text(), nullable=True),
        sa.Column("openai_token_expiry", sa.DateTime(), nullable=True),
        sa.Column("openai_account_id", sa.String(), nullable=True),
        sa.Column("allowed_models", sa.Text(), nullable=True),
        sa.Column("custom_openrouter_models", sa.Text(), nullable=True),
        sa.Column("models_pricing", sa.Text(), nullable=True),
        sa.Column("default_chat_model", sa.String(), nullable=True),
        sa.Column("secondary_chat_model", sa.String(), nullable=True),
        sa.Column("default_chat_tokens", sa.Integer(), nullable=True),
        sa.Column("default_chat_chunks", sa.Integer(), nullable=True),
        sa.Column("default_prompt_model", sa.String(), nullable=True),
        sa.Column("secondary_prompt_model", sa.String(), nullable=True),
        sa.Column("default_prompt_chunks", sa.Integer(), nullable=True),
        sa.Column("keyword_extraction_model", sa.String(), nullable=True),
        sa.Column("worker_agent_model", sa.String(), nullable=True),
        sa.Column("agent_max_iterations", sa.Integer(), nullable=True),
        sa.Column("enable_reasoning_main", sa.Boolean(), nullable=True),
        sa.Column("enable_reasoning_worker", sa.Boolean(), nullable=True),
        sa.Column("enable_reasoning_keyword", sa.Boolean(), nullable=True),
        sa.Column("test_llm_model", sa.String(), nullable=True),
        sa.Column("show_reasoning_main", sa.Boolean(), nullable=True),
        sa.Column("advanced_config", postgresql.JSONB(astext_type=sa.Text()), nullable=True),
        sa.Column("created_at", sa.DateTime(), nullable=True),
        sa.Column("updated_at", sa.DateTime(), nullable=True),
        sa.ForeignKeyConstraint(
            ["user_id"],
            ["users.id"],
        ),
        sa.PrimaryKeyConstraint("id"),
    )
    op.create_index(op.f("ix_user_settings_id"), "user_settings", ["id"], unique=False)
    op.create_index(op.f("ix_user_settings_user_id"), "user_settings", ["user_id"], unique=True)
    op.create_table(
        "documents",
        sa.Column("id", sa.Integer(), nullable=False),
        sa.Column("user_id", sa.Integer(), nullable=True),
        sa.Column("filename", sa.String(), nullable=True),
        sa.Column("content_type", sa.String(), nullable=True),
        sa.Column("file_path", sa.String(), nullable=True),
        sa.Column("file_size", sa.Integer(), nullable=True),
        sa.Column("uploaded_at", sa.DateTime(), nullable=True),
        sa.Column("status", sa.String(), nullable=True),
        sa.Column("processed_at", sa.DateTime(), nullable=True),
        sa.Column("error_message", sa.Text(), nullable=True),
        sa.Column("doc_hash_id", sa.String(), nullable=True),
        sa.Column("folder_id", sa.Integer(), nullable=True),
        sa.Column("processing_meta", sa.Text(), nullable=True),
        sa.Column("content_preview", sa.Text(), nullable=True),
        sa.Column("page_count", sa.Integer(), nullable=True),
        sa.Column("extraction_method", sa.String(), nullable=True),
        sa.Column("extracted_text", sa.Text(), nullable=True),
        sa.ForeignKeyConstraint(
            ["folder_id"],
            ["folders.id"],
        ),
        sa.ForeignKeyConstraint(
            ["user_id"],
            ["users.id"],
        ),
        sa.PrimaryKeyConstraint("id"),
    )
    op.create_index("idx_documents_uploaded_at", "documents", ["uploaded_at"], unique=False)
    op.create_index("idx_documents_user_id", "documents", ["user_id"], unique=False)
    op.create_index(op.f("ix_documents_id"), "documents", ["id"], unique=False)
    op.create_table(
        "edge_embeddings",
        sa.Column("namespace", sa.Text(), nullable=False),
        sa.Column("source_id", sa.Text(), nullable=False),
        sa.Column("target_id", sa.Text(), nullable=False),
        sa.Column("relation_type", sa.Text(), server_default="related", nullable=False),
        sa.Column("embedding", Vector(), nullable=True),
        sa.Column("model_name", sa.Text(), server_default="text-embedding-3-small", nullable=False),
        sa.Column("meta", postgresql.JSONB(astext_type=sa.Text()), nullable=True),
        sa.Column("created_at", sa.DateTime(), server_default=sa.text("now()"), nullable=True),
        sa.ForeignKeyConstraint(
            ["namespace", "source_id", "target_id", "relation_type"],
            [
                "graph_edges.namespace",
                "graph_edges.source_id",
                "graph_edges.target_id",
                "graph_edges.relation_type",
            ],
            ondelete="CASCADE",
        ),
        sa.PrimaryKeyConstraint(
            "namespace", "source_id", "target_id", "relation_type", "model_name"
        ),
    )
    op.create_table(
        "forms",
        sa.Column("id", sa.UUID(), nullable=False),
        sa.Column("user_id", sa.Integer(), nullable=True),
        sa.Column("folder_id", sa.Integer(), nullable=True),
        sa.Column("name", sa.String(length=255), nullable=False),
        sa.Column("description", sa.Text(), nullable=True),
        sa.Column("logo_url", sa.String(length=1024), nullable=True),
        sa.Column("theme_color", sa.String(length=50), nullable=True),
        sa.Column("is_public", sa.Boolean(), nullable=True),
        sa.Column("is_active", sa.Boolean(), nullable=True),
        sa.Column("schema", postgresql.JSONB(astext_type=sa.Text()), nullable=False),
        sa.Column("settings", postgresql.JSONB(astext_type=sa.Text()), nullable=True),
        sa.Column("created_at", sa.DateTime(), nullable=True),
        sa.Column("updated_at", sa.DateTime(), nullable=True),
        sa.ForeignKeyConstraint(["folder_id"], ["folders.id"], ondelete="SET NULL"),
        sa.ForeignKeyConstraint(
            ["user_id"],
            ["users.id"],
        ),
        sa.PrimaryKeyConstraint("id"),
    )
    op.create_index(op.f("ix_forms_id"), "forms", ["id"], unique=False)
    op.create_table(
        "prompt_groups",
        sa.Column("id", sa.Integer(), nullable=False),
        sa.Column("user_id", sa.Integer(), nullable=True),
        sa.Column("name", sa.String(), nullable=True),
        sa.Column("description", sa.String(), nullable=True),
        sa.Column("template_id", sa.Integer(), nullable=True),
        sa.Column("folder_id", sa.Integer(), nullable=True),
        sa.Column("output_filename", sa.String(), nullable=True),
        sa.Column("output_folder_id", sa.String(), nullable=True),
        sa.Column("system_prompt", sa.Text(), nullable=True),
        sa.Column("auto_extract_arrays", sa.Boolean(), nullable=True),
        sa.Column("created_at", sa.DateTime(), nullable=True),
        sa.Column("updated_at", sa.DateTime(), nullable=True),
        sa.ForeignKeyConstraint(
            ["folder_id"],
            ["folders.id"],
        ),
        sa.ForeignKeyConstraint(
            ["template_id"],
            ["document_templates.id"],
        ),
        sa.ForeignKeyConstraint(
            ["user_id"],
            ["users.id"],
        ),
        sa.PrimaryKeyConstraint("id"),
    )
    op.create_index(op.f("ix_prompt_groups_id"), "prompt_groups", ["id"], unique=False)
    op.create_table(
        "test_evaluations",
        sa.Column("id", sa.Integer(), nullable=False),
        sa.Column("run_id", sa.Integer(), nullable=True),
        sa.Column("agent_trace_id", sa.Integer(), nullable=True),
        sa.Column("question", sa.Text(), nullable=True),
        sa.Column("expected_answer", sa.Text(), nullable=True),
        sa.Column("generated_answer", sa.Text(), nullable=True),
        sa.Column("is_correct", sa.Boolean(), nullable=True),
        sa.Column("professor_feedback", sa.Text(), nullable=True),
        sa.Column("module_trace_json", postgresql.JSONB(astext_type=sa.Text()), nullable=True),
        sa.Column("resolved_model", sa.String(length=255), nullable=True),
        sa.Column("created_at", sa.DateTime(), nullable=True),
        sa.ForeignKeyConstraint(
            ["agent_trace_id"],
            ["agent_traces.id"],
        ),
        sa.ForeignKeyConstraint(
            ["run_id"],
            ["test_runs.id"],
        ),
        sa.PrimaryKeyConstraint("id"),
    )
    op.create_index(op.f("ix_test_evaluations_id"), "test_evaluations", ["id"], unique=False)
    op.create_table(
        "threads",
        sa.Column("id", sa.Integer(), nullable=False),
        sa.Column("uuid", sa.String(), nullable=True),
        sa.Column("user_id", sa.Integer(), nullable=True),
        sa.Column("title", sa.String(), nullable=True),
        sa.Column("created_at", sa.DateTime(), nullable=True),
        sa.Column("updated_at", sa.DateTime(), nullable=True),
        sa.Column("is_deleted", sa.Boolean(), nullable=True),
        sa.Column("folder_id", sa.Integer(), nullable=True),
        sa.ForeignKeyConstraint(
            ["folder_id"],
            ["folders.id"],
        ),
        sa.ForeignKeyConstraint(
            ["user_id"],
            ["users.id"],
        ),
        sa.PrimaryKeyConstraint("id"),
    )
    op.create_index(op.f("ix_threads_id"), "threads", ["id"], unique=False)
    op.create_index(op.f("ix_threads_uuid"), "threads", ["uuid"], unique=True)
    op.create_table(
        "token_logs",
        sa.Column("id", sa.Integer(), nullable=False),
        sa.Column("user_id", sa.Integer(), nullable=True),
        sa.Column("folder_id", sa.Integer(), nullable=True),
        sa.Column("thread_uuid", sa.String(), nullable=True),
        sa.Column("model", sa.String(), nullable=False),
        sa.Column("action", sa.String(), nullable=True),
        sa.Column("prompt_tokens", sa.Integer(), nullable=True),
        sa.Column("completion_tokens", sa.Integer(), nullable=True),
        sa.Column("reasoning_tokens", sa.Integer(), nullable=True),
        sa.Column("total_tokens", sa.Integer(), nullable=True),
        sa.Column("cost_usd", sa.Float(), nullable=True),
        sa.Column("created_at", sa.DateTime(), nullable=True),
        sa.ForeignKeyConstraint(
            ["folder_id"],
            ["folders.id"],
        ),
        sa.ForeignKeyConstraint(
            ["user_id"],
            ["users.id"],
        ),
        sa.PrimaryKeyConstraint("id"),
    )
    op.create_index(op.f("ix_token_logs_folder_id"), "token_logs", ["folder_id"], unique=False)
    op.create_index(op.f("ix_token_logs_id"), "token_logs", ["id"], unique=False)
    op.create_index(op.f("ix_token_logs_thread_uuid"), "token_logs", ["thread_uuid"], unique=False)
    op.create_table(
        "chats",
        sa.Column("id", sa.Integer(), nullable=False),
        sa.Column("user_id", sa.Integer(), nullable=True),
        sa.Column("thread_id", sa.Integer(), nullable=True),
        sa.Column("role", sa.String(), nullable=True),
        sa.Column("message", sa.Text(), nullable=True),
        sa.Column("context", sa.Text(), nullable=True),
        sa.Column("created_at", sa.DateTime(), nullable=True),
        sa.ForeignKeyConstraint(
            ["thread_id"],
            ["threads.id"],
        ),
        sa.ForeignKeyConstraint(
            ["user_id"],
            ["users.id"],
        ),
        sa.PrimaryKeyConstraint("id"),
    )
    op.create_index(op.f("ix_chats_id"), "chats", ["id"], unique=False)
    op.create_table(
        "form_responses",
        sa.Column("id", sa.UUID(), nullable=False),
        sa.Column("form_id", sa.UUID(), nullable=True),
        sa.Column("responder_ip", sa.String(length=45), nullable=True),
        sa.Column("responder_user_agent", sa.Text(), nullable=True),
        sa.Column("responder_name", sa.String(length=255), nullable=True),
        sa.Column("data", postgresql.JSONB(astext_type=sa.Text()), nullable=False),
        sa.Column("completion_time_seconds", sa.Integer(), nullable=True),
        sa.Column("status", sa.String(length=50), nullable=True),
        sa.Column("created_at", sa.DateTime(), nullable=True),
        sa.Column("updated_at", sa.DateTime(), nullable=True),
        sa.ForeignKeyConstraint(["form_id"], ["forms.id"], ondelete="CASCADE"),
        sa.PrimaryKeyConstraint("id"),
    )
    op.create_index(op.f("ix_form_responses_id"), "form_responses", ["id"], unique=False)
    op.create_table(
        "prompt_variables",
        sa.Column("id", sa.Integer(), nullable=False),
        sa.Column("user_id", sa.Integer(), nullable=True),
        sa.Column("group_id", sa.Integer(), nullable=True),
        sa.Column("name", sa.String(), nullable=True),
        sa.Column("prompt", sa.Text(), nullable=True),
        sa.Column("retrieval_query", sa.Text(), nullable=True),
        sa.Column("value", sa.Text(), nullable=True),
        sa.Column("context", sa.Text(), nullable=True),
        sa.Column("context_data", sa.Text(), nullable=True),
        sa.Column("folder_id", sa.Integer(), nullable=True),
        sa.Column("provider", sa.String(), nullable=True),
        sa.Column("model", sa.String(), nullable=True),
        sa.Column("chunk_count", sa.Integer(), nullable=True),
        sa.Column("position", sa.Float(), nullable=True),
        sa.Column("extracted_from", sa.String(), nullable=True),
        sa.Column("created_at", sa.DateTime(), nullable=True),
        sa.Column("updated_at", sa.DateTime(), nullable=True),
        sa.ForeignKeyConstraint(
            ["folder_id"],
            ["folders.id"],
        ),
        sa.ForeignKeyConstraint(
            ["group_id"],
            ["prompt_groups.id"],
        ),
        sa.ForeignKeyConstraint(
            ["user_id"],
            ["users.id"],
        ),
        sa.PrimaryKeyConstraint("id"),
    )
    op.create_index(op.f("ix_prompt_variables_id"), "prompt_variables", ["id"], unique=False)
    op.create_table(
        "rag_documents",
        sa.Column("namespace", sa.Text(), nullable=False),
        sa.Column("id", sa.Text(), nullable=False),
        sa.Column("content", sa.Text(), nullable=True),
        sa.Column("meta", postgresql.JSONB(astext_type=sa.Text()), nullable=True),
        sa.Column("created_at", sa.DateTime(), server_default=sa.text("now()"), nullable=True),
        sa.Column("parent_doc_id", sa.Integer(), nullable=True),
        sa.Column("title", sa.Text(), sa.Computed("(meta ->> 'filename'::text)", persisted=True)),
        sa.Column(
            "content_type",
            sa.Text(),
            sa.Computed("(meta ->> 'document_type'::text)", persisted=True),
        ),
        sa.Column(
            "content_tsv",
            postgresql.TSVECTOR(),
            sa.Computed(
                "to_tsvector('portuguese'::regconfig, COALESCE(content, ''::text))", persisted=True
            ),
            nullable=True,
        ),
        sa.ForeignKeyConstraint(["parent_doc_id"], ["documents.id"], ondelete="CASCADE"),
        sa.PrimaryKeyConstraint("namespace", "id"),
    )
    op.create_index(
        "gin_rag_documents_meta", "rag_documents", ["meta"], unique=False, postgresql_using="gin"
    )
    op.create_index(
        "idx_rag_documents_content_trgm",
        "rag_documents",
        ["content"],
        unique=False,
        postgresql_using="gin",
        postgresql_ops={"content": "gin_trgm_ops"},
    )
    op.create_index("idx_rag_documents_created_at", "rag_documents", ["created_at"], unique=False)
    op.create_index(
        "idx_rag_documents_fts",
        "rag_documents",
        ["content_tsv"],
        unique=False,
        postgresql_using="gin",
    )
    op.create_index(
        "idx_rag_documents_parent_doc_id", "rag_documents", ["parent_doc_id"], unique=False
    )
    op.create_table(
        "chunk_embeddings",
        sa.Column("namespace", sa.Text(), nullable=False),
        sa.Column("doc_id", sa.Text(), nullable=False),
        sa.Column("chunk_index", sa.Integer(), nullable=False),
        sa.Column("chunk_id", sa.Text(), nullable=True),
        sa.Column("embedding", Vector(), nullable=True),
        sa.Column("page_number", sa.Integer(), nullable=True),
        sa.Column("chunk_ids", postgresql.ARRAY(sa.Text()), server_default="{}", nullable=True),
        sa.Column("model_name", sa.Text(), server_default="text-embedding-3-small", nullable=False),
        sa.Column("meta", postgresql.JSONB(astext_type=sa.Text()), nullable=True),
        sa.Column("created_at", sa.DateTime(), server_default=sa.text("now()"), nullable=True),
        sa.ForeignKeyConstraint(
            ["namespace", "doc_id"],
            ["rag_documents.namespace", "rag_documents.id"],
            ondelete="CASCADE",
        ),
        sa.PrimaryKeyConstraint("namespace", "doc_id", "chunk_index", "model_name"),
    )
    op.create_index(
        "gin_chunk_embeddings_chunk_ids",
        "chunk_embeddings",
        ["chunk_ids"],
        unique=False,
        postgresql_using="gin",
    )
    op.create_index(
        "gin_chunk_embeddings_meta",
        "chunk_embeddings",
        ["meta"],
        unique=False,
        postgresql_using="gin",
    )
    op.create_index(
        "idx_chunk_embeddings_doc", "chunk_embeddings", ["namespace", "doc_id"], unique=False
    )
    op.create_index(
        "idx_chunk_embeddings_page",
        "chunk_embeddings",
        ["namespace", "doc_id", "page_number"],
        unique=False,
    )
    op.create_table(
        "graph_edge_evidence",
        sa.Column("namespace", sa.Text(), nullable=False),
        sa.Column("source_id", sa.Text(), nullable=False),
        sa.Column("target_id", sa.Text(), nullable=False),
        sa.Column("relation_type", sa.Text(), nullable=False),
        sa.Column("doc_id", sa.Text(), nullable=False),
        sa.Column("chunk_ids", postgresql.ARRAY(sa.Text()), nullable=True),
        sa.Column("data", postgresql.JSONB(astext_type=sa.Text()), nullable=True),
        sa.Column("created_at", sa.DateTime(), server_default=sa.text("now()"), nullable=True),
        sa.ForeignKeyConstraint(
            ["namespace", "doc_id"],
            ["rag_documents.namespace", "rag_documents.id"],
            ondelete="CASCADE",
        ),
        sa.ForeignKeyConstraint(
            ["namespace", "source_id", "target_id", "relation_type"],
            [
                "graph_edges.namespace",
                "graph_edges.source_id",
                "graph_edges.target_id",
                "graph_edges.relation_type",
            ],
            onupdate="CASCADE",
            ondelete="CASCADE",
        ),
        sa.PrimaryKeyConstraint("namespace", "source_id", "target_id", "relation_type", "doc_id"),
    )
    op.create_index(
        "gin_graph_edge_evidence_chunk_ids",
        "graph_edge_evidence",
        ["chunk_ids"],
        unique=False,
        postgresql_using="gin",
    )
    op.create_index(
        "idx_graph_edge_evidence_doc", "graph_edge_evidence", ["namespace", "doc_id"], unique=False
    )
    op.create_index(
        "idx_graph_edge_evidence_source",
        "graph_edge_evidence",
        ["namespace", "source_id"],
        unique=False,
    )
    op.create_index(
        "idx_graph_edge_evidence_target",
        "graph_edge_evidence",
        ["namespace", "target_id"],
        unique=False,
    )
    op.create_table(
        "graph_node_evidence",
        sa.Column("namespace", sa.Text(), nullable=False),
        sa.Column("node_id", sa.Text(), nullable=False),
        sa.Column("doc_id", sa.Text(), nullable=False),
        sa.Column("chunk_ids", postgresql.ARRAY(sa.Text()), nullable=True),
        sa.Column("data", postgresql.JSONB(astext_type=sa.Text()), nullable=True),
        sa.Column("created_at", sa.DateTime(), server_default=sa.text("now()"), nullable=True),
        sa.ForeignKeyConstraint(
            ["namespace", "doc_id"],
            ["rag_documents.namespace", "rag_documents.id"],
            ondelete="CASCADE",
        ),
        sa.ForeignKeyConstraint(
            ["namespace", "node_id"],
            ["graph_nodes.namespace", "graph_nodes.node_id"],
            ondelete="CASCADE",
        ),
        sa.PrimaryKeyConstraint("namespace", "node_id", "doc_id"),
    )
    op.create_index(
        "gin_graph_node_evidence_chunk_ids",
        "graph_node_evidence",
        ["chunk_ids"],
        unique=False,
        postgresql_using="gin",
    )
    op.create_index(
        "idx_graph_node_evidence_doc", "graph_node_evidence", ["namespace", "doc_id"], unique=False
    )
    op.create_index(
        "idx_graph_node_evidence_node",
        "graph_node_evidence",
        ["namespace", "node_id"],
        unique=False,
    )
    op.create_table(
        "prompt_variable_chunks",
        sa.Column("id", sa.Integer(), nullable=False),
        sa.Column("prompt_variable_id", sa.Integer(), nullable=True),
        sa.Column("chunk_id", sa.String(), nullable=True),
        sa.ForeignKeyConstraint(
            ["prompt_variable_id"],
            ["prompt_variables.id"],
        ),
        sa.PrimaryKeyConstraint("id"),
    )
    op.create_index(
        op.f("ix_prompt_variable_chunks_id"), "prompt_variable_chunks", ["id"], unique=False
    )
    op.create_table(
        "rag_fact_triples",
        sa.Column("id", sa.Integer(), nullable=False),
        sa.Column("namespace", sa.String(), nullable=True),
        sa.Column("subject", sa.Text(), nullable=True),
        sa.Column("subject_norm", sa.Text(), nullable=True),
        sa.Column("predicate", sa.Text(), nullable=True),
        sa.Column("object", sa.Text(), nullable=True),
        sa.Column("source_id", sa.String(), nullable=True),
        sa.Column("doc_id", sa.String(), nullable=False),
        sa.Column("confidence", sa.Float(), nullable=True),
        sa.Column("meta", postgresql.JSONB(astext_type=sa.Text()), nullable=True),
        sa.Column("model_name", sa.Text(), nullable=True),
        sa.Column("embedding", Vector(), nullable=True),
        sa.Column("created_at", sa.DateTime(), nullable=True),
        sa.ForeignKeyConstraint(
            ["namespace", "doc_id"],
            ["rag_documents.namespace", "rag_documents.id"],
            name="fk_rag_fact_triples_doc",
            ondelete="CASCADE",
        ),
        sa.PrimaryKeyConstraint("id"),
    )
    op.create_index(
        "idx_rag_fact_triples_namespace", "rag_fact_triples", ["namespace"], unique=False
    )
    op.create_index(
        "idx_rag_fact_triples_subject_norm", "rag_fact_triples", ["subject_norm"], unique=False
    )
    op.create_index(
        op.f("ix_rag_fact_triples_doc_id"), "rag_fact_triples", ["doc_id"], unique=False
    )
    op.create_index(op.f("ix_rag_fact_triples_id"), "rag_fact_triples", ["id"], unique=False)
    op.create_index(
        op.f("ix_rag_fact_triples_namespace"), "rag_fact_triples", ["namespace"], unique=False
    )
    op.create_index(
        op.f("ix_rag_fact_triples_source_id"), "rag_fact_triples", ["source_id"], unique=False
    )
    op.create_index(
        op.f("ix_rag_fact_triples_subject_norm"), "rag_fact_triples", ["subject_norm"], unique=False
    )
    _create_hnsw_indexes()


def downgrade() -> None:
    op.drop_table("rag_fact_triples")
    op.drop_table("prompt_variable_chunks")
    op.drop_table("graph_node_evidence")
    op.drop_table("graph_edge_evidence")
    op.drop_table("chunk_embeddings")
    op.drop_table("rag_documents")
    op.drop_table("prompt_variables")
    op.drop_table("form_responses")
    op.drop_table("chats")
    op.drop_table("token_logs")
    op.drop_table("threads")
    op.drop_table("test_evaluations")
    op.drop_table("prompt_groups")
    op.drop_table("forms")
    op.drop_table("edge_embeddings")
    op.drop_table("documents")
    op.drop_table("user_settings")
    op.drop_table("test_runs")
    op.drop_table("system_prompts")
    op.drop_table("node_embeddings")
    op.drop_table("graph_edges")
    op.drop_table("folders")
    op.drop_table("document_templates")
    op.drop_table("agent_traces")
    op.drop_table("users")
    op.drop_table("llm_audit_events")
    op.drop_table("image_cache")
    op.drop_table("graph_nodes")
    op.drop_table("agent_sessions")
    op.drop_table("agent_namespace_memory")
    op.drop_table("agent_instructions")


def _create_hnsw_indexes() -> None:
    # The embedding columns accept mixed dimensions. Index each model separately.
    vector_models = {
        "text-embedding-ada-002": 1536,
        "text-embedding-3-small": 1536,
        "text-embedding-004": 768,
        "embedding-001": 768,
        "sentence-transformers/all-MiniLM-L6-v2": 384,
        "jina-embeddings-v2-base-en": 768,
        "jina-embeddings-v2-base-pt": 768,
        "jina-embeddings-v3": 1024,
    }
    for table in ("chunk_embeddings", "node_embeddings", "edge_embeddings"):
        for model, dimension in vector_models.items():
            suffix = model.lower().replace("-", "_").replace("/", "_").replace(".", "_")
            op.execute(
                f"CREATE INDEX idx_{table}_hnsw_{suffix} "
                f"ON {table} USING hnsw ((CAST(embedding AS vector({dimension}))) vector_cosine_ops) "
                f"WHERE model_name = '{model}'"
            )
        op.execute(
            f"CREATE INDEX idx_{table}_hnsw_hv_text_embedding_3_large "
            f"ON {table} USING hnsw ((CAST(embedding AS halfvec(3072))) halfvec_cosine_ops) "
            "WHERE model_name = 'text-embedding-3-large'"
        )
        # Qwen's legacy and current dimensions coexist under the same model name.
        for dimension in (1024, 2560):
            op.execute(
                f"CREATE INDEX idx_{table}_hnsw_hv_qwen_qwen3_embedding_4b_{dimension}d "
                f"ON {table} USING hnsw ((CAST(embedding AS halfvec({dimension}))) halfvec_cosine_ops) "
                f"WHERE model_name = 'Qwen/Qwen3-Embedding-4B' AND vector_dims(embedding) = {dimension}"
            )
