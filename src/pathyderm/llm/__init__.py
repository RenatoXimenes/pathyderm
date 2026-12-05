"""
Pathyderm — llm
================

LLM infrastructure: dispatcher, audit, pricing, registry, and provider
implementations.

Public surface:

**Recommended (dispatcher pattern):**
    from pathyderm.llm import dispatch, dispatch_stream
    from pathyderm.schemas.llm import LLMRequest

**Direct provider calls (low-level):**
    from pathyderm.llm.openai import openai_complete, openai_embedding
    from pathyderm.llm.gemini import gemini_complete
    from pathyderm.llm.deepseek import deepseek_complete
    from pathyderm.llm.openrouter import openrouter_complete

The dispatcher is the unified entry point and provides automatic auditing,
retry, and provider routing. Direct provider calls bypass these features and
are kept for low-level integrations.
"""

from pathyderm.llm.deepseek import (
    deepseek_complete,
    deepseek_complete_stream,
)
from pathyderm.llm.dispatcher import dispatch, dispatch_stream
from pathyderm.llm.gemini import (
    gemini_complete,
    gemini_complete_if_cache,
    gemini_complete_stream,
    gemini_embedding,
)

# Provider entry points (re-exports for ergonomic imports).
from pathyderm.llm.openai import (
    openai_complete,
    openai_complete_if_cache,
    openai_complete_stream,
    openai_embedding,
)
from pathyderm.llm.openrouter import (
    openrouter_complete,
    openrouter_complete_if_cache,
)

__all__ = [
    # Dispatcher
    "dispatch",
    "dispatch_stream",
    # OpenAI
    "openai_complete",
    "openai_complete_if_cache",
    "openai_complete_stream",
    "openai_embedding",
    # Gemini
    "gemini_complete",
    "gemini_complete_if_cache",
    "gemini_complete_stream",
    "gemini_embedding",
    # DeepSeek
    "deepseek_complete",
    "deepseek_complete_stream",
    # OpenRouter
    "openrouter_complete",
    "openrouter_complete_if_cache",
]
