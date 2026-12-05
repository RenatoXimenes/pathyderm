"""
Stable resolution of the project root directory.

Avoids `Path(__file__).resolve().parents[N]` spread by code — these
Magic indexes break silently if a file changes level in the tree.
Instead, climb from this file until you find a known bookmark
(`pyproject.toml` ou `.git`).
"""

from __future__ import annotations

from functools import lru_cache
from pathlib import Path

_MARKERS = ("pyproject.toml", ".git")


@lru_cache(maxsize=1)
def project_root() -> Path:
    """
    Returns the root directory of the PathRAG project.

    Search up from this file looking for stable markers.
    Cached — the root does not change during an execution.
    """
    here = Path(__file__).resolve()
    for parent in (here, *here.parents):
        for marker in _MARKERS:
            if (parent / marker).exists():
                return parent
    # Fallback: if no marker is found (very atypical case, e.g.:
    # installed as wheel), uses the historical parent. Better a wrong path
    # explicit than a silently-wrong.
    return here.parents[4]


PROJECT_ROOT: Path = project_root()
