"""
Pydantic-settings tests.

Garante que:
- Defaults apply when env is not set (dev mode)
- Env vars overwrite defaults
- Required settings raise if missing (DATABASE_URL, JWT_SECRET)
- Validator anti-prod-raw-prompts funciona
"""

from __future__ import annotations

import pytest
from pydantic import ValidationError

from pathyderm.config.settings import Settings


# ============================================================================
# Helpers
# ============================================================================
def _base_env(monkeypatch):
    """Minimum setup for settings instantiar (DATABASE_URL + JWT_SECRET)."""
    monkeypatch.setenv("DATABASE_URL", "postgresql://t:t@localhost:5432/t")
    monkeypatch.setenv("JWT_SECRET", "test-secret-32-chars-minimum-required")


# ============================================================================
# Defaults
# ============================================================================
def test_defaults_apply(monkeypatch):
    _base_env(monkeypatch)
    # Limpa overrides antigos
    for k in list(__import__("os").environ.keys()):
        if k.startswith("PATHYDERM_") or k.startswith("DB_"):
            monkeypatch.delenv(k, raising=False)

    s = Settings(_env_file=None)  # type: ignore[call-arg]
    assert s.env == "dev"
    assert s.debug is False
    assert s.api_host == "0.0.0.0"
    assert s.api_port == 8000
    assert s.db_pool_size == 10
    assert s.synthesis_model_default == "openai:gpt-4o-mini"
    assert s.audit_enabled is True
    assert s.audit_log_raw_prompts is False


def test_env_vars_override(monkeypatch):
    _base_env(monkeypatch)
    monkeypatch.setenv("PATHYDERM_ENV", "prod")
    monkeypatch.setenv("API_PORT", "9000")
    monkeypatch.setenv("PATHYDERM_MODEL_SYNTHESIS", "gemini:gemini-2.5-flash")

    s = Settings(_env_file=None)  # type: ignore[call-arg]
    assert s.env == "prod"
    assert s.api_port == 9000
    assert s.synthesis_model_default == "gemini:gemini-2.5-flash"


# ============================================================================
# Required fields
# ============================================================================
def test_database_url_required(monkeypatch):
    monkeypatch.delenv("DATABASE_URL", raising=False)
    monkeypatch.setenv("JWT_SECRET", "x" * 32)

    with pytest.raises(ValidationError) as exc:
        Settings(_env_file=None)  # type: ignore[call-arg]
    assert "DATABASE_URL" in str(exc.value).upper() or "database_url" in str(exc.value)


def test_jwt_secret_required(monkeypatch):
    monkeypatch.setenv("DATABASE_URL", "postgresql://t:t@localhost/t")
    monkeypatch.delenv("JWT_SECRET", raising=False)

    with pytest.raises(ValidationError) as exc:
        Settings(_env_file=None)  # type: ignore[call-arg]
    assert "jwt_secret" in str(exc.value).lower() or "JWT_SECRET" in str(exc.value)


# ============================================================================
# Validator: prod + raw prompts = bloqueado
# ============================================================================
def test_audit_log_raw_prompts_in_prod_raises(monkeypatch):
    _base_env(monkeypatch)
    monkeypatch.setenv("PATHYDERM_ENV", "prod")
    monkeypatch.setenv("PATHYDERM_AUDIT_LOG_RAW_PROMPTS", "true")

    with pytest.raises(ValidationError) as exc:
        Settings(_env_file=None)  # type: ignore[call-arg]
    assert "raw_prompts" in str(exc.value) or "proibido" in str(exc.value).lower()


def test_audit_log_raw_prompts_in_dev_ok(monkeypatch):
    _base_env(monkeypatch)
    monkeypatch.setenv("PATHYDERM_ENV", "dev")
    monkeypatch.setenv("PATHYDERM_AUDIT_LOG_RAW_PROMPTS", "true")

    s = Settings(_env_file=None)  # type: ignore[call-arg]
    assert s.audit_log_raw_prompts is True
