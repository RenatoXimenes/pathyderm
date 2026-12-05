"""
Pipeline router — resolves `mode='auto'` to a concrete mode based on signals.

The API receives `mode='auto'` (or a user-provided string) in the request. The router
inspects signals (request.overrides, config flags) and resolves to a concrete mode
before calling `registry.get_pipeline(mode)`.

Priority order of signals (more specific first):
1. Explicit `request.mode` (not 'auto') → respects.
2. `request.overrides["vcd_mode"]` truthy → 'vcd'.
3. `request.overrides["agent_mode"]` truthy → 'agent_runtime'.
4. `request.overrides["long_context"]` truthy → 'long_context'.
5. `config.extra["preferred_pipeline"]` if set → respects it.
6. Fallback → 'legacy' (default RAG path).

This function does NOT instantiate the pipeline — only returns the string mode. Caller does:
    mode = resolve_mode(request, config)
    pipeline = get_pipeline(mode)
"""

from __future__ import annotations

from typing import Final

from .config import PipelineConfig
from .registry import (
    MODE_AGENT,
    MODE_AUTO,
    MODE_LEGACY,
    MODE_NAIVE_RAG,
    MODE_PATHRAG,
    MODE_PROOFRAG,
    PipelineMode,
)
from .request import PipelineRequest

# Mode strings reserved for special signals (not in MODE_* enum)
# register canonical, but recognized by the router for back-compat).
_MODE_VCD: Final[PipelineMode] = "vcd"
"""VeritasGate Proof-Gated Generation — alternative to the normal path."""

_MODE_LONG_CONTEXT: Final[PipelineMode] = "long_context"
"""RAG bypass — sends all documents as context."""

_MODE_AGENT_RUNTIME: Final[PipelineMode] = "agent_runtime"
"""Internal tool-calling agent."""


# Modes that the router can produce as output
_KNOWN_OUTPUT_MODES: Final[frozenset[PipelineMode]] = frozenset(
    {
        MODE_LEGACY,
        MODE_NAIVE_RAG,
        MODE_PATHRAG,
        MODE_AGENT,
        MODE_PROOFRAG,
        _MODE_VCD,
        _MODE_LONG_CONTEXT,
        _MODE_AGENT_RUNTIME,
    }
)


def resolve_mode(
    request: PipelineRequest,
    config: PipelineConfig,
) -> PipelineMode:
    """Resolve concrete mode from request + config.

    Returns string mode ready for `registry.get_pipeline(mode)`. Always
    returns valid mode — final fallback is `MODE_LEGACY`.

    Do not check if the resulting mode is registered in the register — is
    caller's responsibility to capture `ValueError` if mode does not have
    an implemented pipeline.
    """
    # 1. Explicit mode (not auto)
    if request.mode and request.mode != MODE_AUTO:
        return request.mode

    # 2-4. Signals in request.overrides
    overrides = request.overrides or {}

    if overrides.get("vcd_mode"):
        return _MODE_VCD

    if overrides.get("agent_mode"):
        return _MODE_AGENT_RUNTIME

    if overrides.get("long_context"):
        return _MODE_LONG_CONTEXT

    # 5. Config preference
    if config.extra:
        preferred = config.extra.get("preferred_pipeline")
        if isinstance(preferred, str) and preferred in _KNOWN_OUTPUT_MODES:
            return preferred

    # 6. Fallback default
    return MODE_LEGACY


def is_known_mode(mode: PipelineMode) -> bool:
    """True if the mode is recognized by the router (does not mean registered).

    Useful to validate input before calling registry — distinguishes error
    "mode unknown" vs "mode valid but pipeline not implemented".
    """
    return mode in _KNOWN_OUTPUT_MODES or mode == MODE_AUTO
