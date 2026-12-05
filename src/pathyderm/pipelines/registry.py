"""Pipeline registry — dispatch de mode → Pipeline implementation.

Registry simples (dict). Pipelines registram-se via `register_pipeline()` no
import-time (or explicitly via tech `__init__.py`).

```python
from pathyderm.pipelines import register_pipeline
from .my_pipeline import MyPipeline

register_pipeline("my_mode", MyPipeline())
```

Mode `legacy` points to `LegacyPipelineAdapter` (registered in
`legacy_adapter.py` no import). Default from API is `legacy` until we validate
pipelines v2 com benchmark.
"""

from __future__ import annotations

from typing import Final

from .protocol import Pipeline

PipelineMode = str
"""Identificador de pipeline. Strings livres pra permitir extensões — mas
preferir constantes (`MODE_LEGACY`, `MODE_PATHRAG`, etc) abaixo."""


# Constants for IDE completion and text searches
MODE_LEGACY: Final[PipelineMode] = "legacy"
MODE_NAIVE_RAG: Final[PipelineMode] = "naive_rag"
MODE_PATHRAG: Final[PipelineMode] = "pathrag"
MODE_AGENT: Final[PipelineMode] = "agent"
MODE_PROOFRAG: Final[PipelineMode] = "proofrag"
MODE_AUTO: Final[PipelineMode] = "auto"  # router decides based on heuristics


_REGISTRY: dict[PipelineMode, Pipeline] = {}


def register_pipeline(mode: PipelineMode, pipeline: Pipeline) -> None:
    """Register pipeline in a mode. Overwrite if already exists.

    Impotent: repeated calls with even mode/instance do not emit
    Warning, useful for testing that reimport modules.
    """
    _REGISTRY[mode] = pipeline


def get_pipeline(mode: PipelineMode) -> Pipeline:
    """Solve mode → Pipeline. Root ValueError if not registered.

    `mode="auto"` does not yet have heuristics — raise. Caller should resolve
    `auto` in concrete mode before calling it (in phase 1+).
    """
    if mode == MODE_AUTO:
        raise ValueError(
            "mode='auto' precisa ser resolvido em mode concreto antes "
            "do dispatch. Usar router.resolve_mode(request) pra escolher."
        )
    if mode not in _REGISTRY:
        available = sorted(_REGISTRY.keys())
        raise ValueError(f"Pipeline mode {mode!r} não registrado. Disponíveis: {available}")
    return _REGISTRY[mode]


def list_pipelines() -> list[PipelineMode]:
    """List registered modes (sorted, for stability)."""
    return sorted(_REGISTRY.keys())


def clear_registry() -> None:
    """Clean up the registry, just for testing."""
    _REGISTRY.clear()
