"""Pipelines.registry tests — register/get/list."""

from __future__ import annotations

from collections.abc import AsyncIterator

import pytest

from pathyderm.pipelines import (
    PipelineConfig,
    PipelineContext,
    PipelineRequest,
    get_pipeline,
    list_pipelines,
    register_pipeline,
)
from pathyderm.pipelines.registry import (
    MODE_AUTO,
    MODE_LEGACY,
    MODE_NAIVE_RAG,
    clear_registry,
)
from pathyderm.streaming.events import Final, PipelineEvent, Started


class _FakePipeline:
    """Minimal Pipeline Fake to test registry — issues Started + Final."""

    name: str = "fake"

    async def run(
        self,
        request: PipelineRequest,
        config: PipelineConfig,
        context: PipelineContext,
    ) -> AsyncIterator[PipelineEvent]:
        yield Started(pipeline_name=self.name, trace_id=context.trace_id)
        yield Final(answer=f"echoed: {request.query}")


# ============================================================================
# Registry CRUD
# ============================================================================
def test_register_and_get(monkeypatch):
    """Registry maintains reference of the registered instance."""
    p = _FakePipeline()
    register_pipeline("test_mode", p)
    try:
        assert get_pipeline("test_mode") is p
    finally:
        # Cleanup test mode only — preserves legacy registered by import
        from pathyderm.pipelines.registry import _REGISTRY

        _REGISTRY.pop("test_mode", None)


def test_get_unregistered_raises_with_helpful_message():
    with pytest.raises(ValueError, match="não registrado"):
        get_pipeline("nonexistent_mode")


def test_get_auto_raises_without_resolution():
    with pytest.raises(ValueError, match="precisa ser resolvido"):
        get_pipeline(MODE_AUTO)


def test_register_overwrites():
    """Register 2x overwrite — useful for mocks/tests."""
    p1 = _FakePipeline()
    p2 = _FakePipeline()
    register_pipeline("test_overwrite", p1)
    register_pipeline("test_overwrite", p2)
    try:
        assert get_pipeline("test_overwrite") is p2
    finally:
        from pathyderm.pipelines.registry import _REGISTRY

        _REGISTRY.pop("test_overwrite", None)


def test_list_pipelines_includes_legacy():
    """Legacy adapter auto-registra no import — always present.

    Uses reload to be robust to clear_registry of other tests (order
    non-deterministic execution).
    """
    import importlib

    import pathyderm.pipelines.legacy_adapter as legacy_mod

    importlib.reload(legacy_mod)

    modes = list_pipelines()
    assert MODE_LEGACY in modes


# ============================================================================
# Constants
# ============================================================================
def test_mode_constants_are_strings():
    assert MODE_LEGACY == "legacy"
    assert MODE_NAIVE_RAG == "naive_rag"
    assert MODE_AUTO == "auto"


# ============================================================================
# clear_registry (test-only)
# ============================================================================
def test_clear_registry_empties():
    """clear_registry removes everything. ONLY for testing — do not use in prod."""
    register_pipeline("temp1", _FakePipeline())
    register_pipeline("temp2", _FakePipeline())
    clear_registry()
    assert list_pipelines() == []
    # Re-imports the adapter to restore state to the next tests
    import importlib

    import pathyderm.pipelines.legacy_adapter as legacy_mod

    importlib.reload(legacy_mod)
