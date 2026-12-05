"""
Typed error codes for `Error` events issued by pipelines.

Instead of scattered ad-hoc strings, all errors issued by the pipeline layer
use constants from here. Allows filtering/aggregation in logs/audit without
fragile string matching.

Convention:
- Prefix `cancelled` → request cancelled (HTTP disconnect/timeout)
- Prefix `config_*`  → missing setup/context
- `provider_*` Prefix → LLM provider error (network, 401, etc.)
- Prefix `parse_*` → response parsing error
- Prefix `legacy_*` → error coming from legacy path (via adapter)
- `validation_*` Prefix → input/output has not passed semantic validation
"""

from __future__ import annotations

from typing import Final

# Cancellation
CANCELLED: Final[str] = "cancelled"
"""Request was cancelled via context.cancel_token."""

TIMEOUT: Final[str] = "timeout"
"""Request exceeded the configured time budget."""

# Config / setup
CONFIG_ERROR: Final[str] = "config_error"
"""Missing or invalid configuration (resources, settings, secrets)."""

CONFIG_MISSING_RESOURCE: Final[str] = "config_missing_resource"
"""Expected resource in context.resources was not injected."""

# Provider / LLM
PROVIDER_ERROR: Final[str] = "provider_error"
"""Generic LLM provider error (network, 5xx, etc)."""

PROVIDER_AUTH_ERROR: Final[str] = "provider_auth_error"
"""401/403 from the provider — invalid/missing credentials."""

PROVIDER_RATE_LIMIT: Final[str] = "provider_rate_limit"
"""429 from the provider — rate limit hit."""

PROVIDER_QUOTA_EXCEEDED: Final[str] = "provider_quota_exceeded"
"""Provider quota/budget exceeded."""

# Parse / response
PARSE_ERROR: Final[str] = "parse_error"
"""Provider response was malformed (invalid JSON, etc)."""

# Legacy bridge
LEGACY_EXCEPTION: Final[str] = "legacy_exception"
"""Uncaught exception coming from the legacy path (kg_query_stream)."""

# Validation
VALIDATION_NO_EVIDENCE: Final[str] = "validation_no_evidence"
"""Synthesis lacks enough evidence to answer."""

VALIDATION_NO_CITATIONS: Final[str] = "validation_no_citations"
"""Answer has no valid citations after the validator."""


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
