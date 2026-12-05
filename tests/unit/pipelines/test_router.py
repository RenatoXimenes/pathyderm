"""Pipelines.router tests — mode resolution via signals."""

from __future__ import annotations

from pathyderm.pipelines import (
    PipelineConfig,
    PipelineRequest,
    is_known_mode,
    resolve_mode,
)
from pathyderm.pipelines.registry import (
    MODE_AGENT,
    MODE_AUTO,
    MODE_LEGACY,
    MODE_NAIVE_RAG,
    MODE_PATHRAG,
)


# ============================================================================
# Explicit mode resolution (priority 1)
# ============================================================================
def test_explicit_mode_legacy_respeitado():
    req = PipelineRequest(query="x", mode=MODE_LEGACY)
    cfg = PipelineConfig()
    assert resolve_mode(req, cfg) == MODE_LEGACY


def test_explicit_mode_pathrag_respeitado():
    req = PipelineRequest(query="x", mode=MODE_PATHRAG)
    cfg = PipelineConfig()
    assert resolve_mode(req, cfg) == MODE_PATHRAG


def test_explicit_mode_arbitrary_string_respeitado():
    """Router returns any string other than 'auto' — caller validates."""
    req = PipelineRequest(query="x", mode="custom_pipeline")
    cfg = PipelineConfig()
    assert resolve_mode(req, cfg) == "custom_pipeline"


# ============================================================================
# Mode 'auto' + overrides (priority 2-4)
# ============================================================================
def test_auto_with_vcd_mode_resolves_vcd():
    req = PipelineRequest(query="x", mode=MODE_AUTO, overrides={"vcd_mode": True})
    cfg = PipelineConfig()
    assert resolve_mode(req, cfg) == "vcd"


def test_auto_with_agent_mode_resolves_agent_runtime():
    req = PipelineRequest(query="x", mode=MODE_AUTO, overrides={"agent_mode": True})
    cfg = PipelineConfig()
    assert resolve_mode(req, cfg) == "agent_runtime"


def test_auto_with_long_context_resolves_long_context():
    req = PipelineRequest(query="x", mode=MODE_AUTO, overrides={"long_context": True})
    cfg = PipelineConfig()
    assert resolve_mode(req, cfg) == "long_context"


def test_auto_with_vcd_AND_agent_prefers_vcd():
    """vcd_mode is checked before agent_mode (proof-gated takes precedence)."""
    req = PipelineRequest(
        query="x",
        mode=MODE_AUTO,
        overrides={"vcd_mode": True, "agent_mode": True},
    )
    cfg = PipelineConfig()
    assert resolve_mode(req, cfg) == "vcd"


def test_auto_with_falsy_signals_falls_back():
    """vcd_mode=False + agent_mode=False → fallback legacy."""
    req = PipelineRequest(
        query="x",
        mode=MODE_AUTO,
        overrides={"vcd_mode": False, "agent_mode": False, "long_context": False},
    )
    cfg = PipelineConfig()
    assert resolve_mode(req, cfg) == MODE_LEGACY


# ============================================================================
# Config preference (prioridade 5)
# ============================================================================
def test_auto_with_config_preferred_pipeline():
    req = PipelineRequest(query="x", mode=MODE_AUTO)
    cfg = PipelineConfig(extra={"preferred_pipeline": MODE_PATHRAG})
    assert resolve_mode(req, cfg) == MODE_PATHRAG


def test_config_preference_ignored_if_invalid():
    """Favorite unknown mode falls into fallback legacy."""
    req = PipelineRequest(query="x", mode=MODE_AUTO)
    cfg = PipelineConfig(extra={"preferred_pipeline": "fictional_mode_xyz"})
    assert resolve_mode(req, cfg) == MODE_LEGACY


def test_overrides_have_precedence_over_config_preference():
    """Override in request > preferred in config."""
    req = PipelineRequest(query="x", mode=MODE_AUTO, overrides={"vcd_mode": True})
    cfg = PipelineConfig(extra={"preferred_pipeline": MODE_PATHRAG})
    assert resolve_mode(req, cfg) == "vcd"


# ============================================================================
# Fallback (prioridade 6)
# ============================================================================
def test_auto_without_signals_falls_back_to_legacy():
    req = PipelineRequest(query="x", mode=MODE_AUTO)
    cfg = PipelineConfig()
    assert resolve_mode(req, cfg) == MODE_LEGACY


def test_empty_mode_string_falls_back_to_legacy():
    req = PipelineRequest(query="x", mode="")
    cfg = PipelineConfig()
    assert resolve_mode(req, cfg) == MODE_LEGACY


# ============================================================================
# is_known_mode helper
# ============================================================================
def test_is_known_mode_true_for_canonical():
    assert is_known_mode(MODE_LEGACY)
    assert is_known_mode(MODE_PATHRAG)
    assert is_known_mode(MODE_NAIVE_RAG)
    assert is_known_mode(MODE_AGENT)
    assert is_known_mode(MODE_AUTO)


def test_is_known_mode_true_for_router_special():
    assert is_known_mode("vcd")
    assert is_known_mode("long_context")
    assert is_known_mode("agent_runtime")


def test_is_known_mode_false_for_unknown():
    assert not is_known_mode("future_pipeline")
    assert not is_known_mode("")
