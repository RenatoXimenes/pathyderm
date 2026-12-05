"""
Typed error codes for `Error` events issued by pipelines.

Instead of scattered ad-hoc strings, all errores issued by pipeline layer
use constants from here. Allows filtros/agregações in logs/audit without string
fragile matching.

Convention:
- Prefix `cancelled` → request cancelled (HTTP disconnect/timeout)
- Prefixo `config_*`  → setup/contexto faltando
- `provider_*` Prefix → LLM provider error (network, 401, etc.)
- Prefix `parse_*` → response parsing error
- Prefix `legacy_*` → error coming from legacy path (via adapter)
- `validation_*` Prefix → input/output has not passed semantic validation
"""

from __future__ import annotations

from typing import Final

# Cancellation
CANCELLED: Final[str] = "cancelled"
"""Request foi cancelada via context.cancel_token."""

TIMEOUT: Final[str] = "timeout"
"""Request excedeu budget de tempo configurado."""

# Config / setup
CONFIG_ERROR: Final[str] = "config_error"
"""Configuração faltando ou inválida (resources, settings, secrets)."""

CONFIG_MISSING_RESOURCE: Final[str] = "config_missing_resource"
"""Recurso esperado em context.resources não foi injetado."""

# Provider / LLM
PROVIDER_ERROR: Final[str] = "provider_error"
"""Erro genérico do LLM provider (network, 5xx, etc)."""

PROVIDER_AUTH_ERROR: Final[str] = "provider_auth_error"
"""401/403 do provider — credenciais inválidas/ausentes."""

PROVIDER_RATE_LIMIT: Final[str] = "provider_rate_limit"
"""429 do provider — rate limit hit."""

PROVIDER_QUOTA_EXCEEDED: Final[str] = "provider_quota_exceeded"
"""Cota/budget do provider excedido."""

# Parse / response
PARSE_ERROR: Final[str] = "parse_error"
"""Resposta do provider veio mal formatada (JSON inválido, etc)."""

# Legacy bridge
LEGACY_EXCEPTION: Final[str] = "legacy_exception"
"""Exception não capturada vinda do caminho legacy (kg_query_stream)."""

# Validation
VALIDATION_NO_EVIDENCE: Final[str] = "validation_no_evidence"
"""Synthesis sem evidências suficientes pra responder."""

VALIDATION_NO_CITATIONS: Final[str] = "validation_no_citations"
"""Resposta sem citations válidas após validator."""


# Set of all codes — useful for validation in tests
ALL_CODES: Final[frozenset[str]] = frozenset(
    {
        CANCELLED,
        TIMEOUT,
        CONFIG_ERROR,
        CONFIG_MISSING_RESOURCE,
        PROVIDER_ERROR,
        PROVIDER_AUTH_ERROR,
        PROVIDER_RATE_LIMIT,
        PROVIDER_QUOTA_EXCEEDED,
        PARSE_ERROR,
        LEGACY_EXCEPTION,
        VALIDATION_NO_EVIDENCE,
        VALIDATION_NO_CITATIONS,
    }
)
