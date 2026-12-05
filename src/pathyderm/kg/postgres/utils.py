import asyncio
from functools import partial
from typing import Any

from pathyderm.lib.prompts import GRAPH_FIELD_SEP


async def run_in_executor(func, *args, **kwargs):
    loop = asyncio.get_running_loop()
    return await loop.run_in_executor(None, partial(func, *args, **kwargs))


def _doc_id_from_chunk_id(chunk_id: str) -> str | None:
    if not chunk_id:
        return None
    if "::" in chunk_id:
        return chunk_id.split("::", 1)[0]
    return None


def _chunk_ids_from_data(data: dict[str, Any]) -> list[str]:
    chunk_ids = data.get("chunk_ids")
    if isinstance(chunk_ids, list) and chunk_ids:
        return [c for c in chunk_ids if isinstance(c, str) and c]
    source_id = data.get("source_id")
    if isinstance(source_id, str) and source_id:
        if GRAPH_FIELD_SEP in source_id:
            return [c for c in source_id.split(GRAPH_FIELD_SEP) if c]
        return [source_id]
    return []
