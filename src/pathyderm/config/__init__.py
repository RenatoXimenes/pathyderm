"""
Pathyderm — config
==================

Centralized settings via pydantic-settings.

Hierarchy (from the highest to the lowest):
1. env vars (PATHYDERM_*)
2. .env file
3. explicit defaults in Settings class

Never fallback silent. If mandatory setting is missing, raise on boot.
"""

from pathyderm.config.settings import Settings, get_settings

__all__ = ["Settings", "get_settings"]
