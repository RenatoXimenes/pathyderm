"""
Resolver for the fact_triples_enabled setting.

Hierarchy (highest priority to lowest):
  1. folder.fact_triples_enabled (None = no override, user inherits)
  2. user_settings.advanced_config["fact_triples_enabled"]
  3. Default: False (opt-in explicit)
"""

from typing import Any


def resolve_fact_triples_enabled(user_settings: Any, folder: Any | None = None) -> bool:
    """Returns True if fact-triples is enabled for this user+folder combination.

    Args:
        user_settings: instance of UserSettings (or dict-like with `advanced_config`)
        folder: Folder instance (optional). If None, only use user default.

    Returns:
        bool — True if fact-triples should be extracted/indexed/used in this context.
    """
    # 1) Folder Explicit Override (True/False)
    if folder is not None:
        override = getattr(folder, "fact_triples_enabled", None)
        if override is not None:
            return bool(override)

    # 2) User Default via advanced_config
    if user_settings is None:
        return False

    advanced = getattr(user_settings, "advanced_config", None)
    if isinstance(advanced, dict):
        return bool(advanced.get("fact_triples_enabled", False))

    return False
