"""Triple extractor from a text chunk via LLM (shim → v2)."""

from typing import Any

# Re-exports preserved for callers who still inspect patterns
from pathyderm.generation.fact_extractor import (  # noqa: F401
    INVALID_PREDICATE_PATTERNS,
    INVALID_SUBJECT_PATTERNS,
    _is_valid_triple,
)


async def extract_fact_triples(
    chunk_text: str,
    llm_func: Any = None,
    max_chars: int = 6000,
) -> list[tuple[str, str, str]]:
    """Shim: delegates to pathyderm.generation.fact_extractor (v2 dispatcher).

    Why: legacy caller (`core/ingestion/pipeline.py`) passes an opaque `llm_func`
    built in `config_resolver`. V2 ignores this — provider/model solve
    via setting `fact_extraction_model` on dispatcher.
    """
    from pathyderm.generation.fact_extractor import (
        extract_fact_triples as _v2_extract,
    )

    return await _v2_extract(chunk_text=chunk_text, max_chars=max_chars)
