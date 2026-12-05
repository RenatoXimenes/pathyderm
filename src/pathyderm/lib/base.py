from dataclasses import dataclass, field
from typing import Generic, Literal, TypedDict, TypeVar

import numpy as np

from .utils import EmbeddingFunc


class TextChunkSchema(TypedDict):
    tokens: int
    content: str
    full_doc_id: str
    chunk_order_index: int
    page_number: list[int]
    start_line: int
    end_line: int


T = TypeVar("T")


@dataclass
class QueryParam:
    mode: Literal["hybrid"] = "global"
    only_need_context: bool = False
    only_need_prompt: bool = False
    response_type: str = "Multiple Paragraphs"
    stream: bool = False
    top_k: int = 40
    max_token_for_text_unit: int = 4000
    max_token_for_global_context: int = 3000
    max_token_for_local_context: int = 5000
    history_messages: list = field(default_factory=list)
    system_prompt: str | None = None
    min_score: float = 0.15
    document_ids: list[str] | None = None


@dataclass
class StorageNameSpace:
    namespace: str
    global_config: dict

    async def index_done_callback(self):
        pass

    async def query_done_callback(self):
        pass


@dataclass
class BaseVectorStorage(StorageNameSpace):
    embedding_func: EmbeddingFunc
    meta_fields: set = field(default_factory=set)

    async def query(
        self, query: str, top_k: int, document_ids: list[str] | None = None
    ) -> list[dict]:
        raise NotImplementedError

    async def upsert(self, data: dict[str, dict]):
        raise NotImplementedError

    async def delete_by_doc_id(self, doc_id: str):
        raise NotImplementedError


@dataclass
class BaseKVStorage(Generic[T], StorageNameSpace):  # noqa: UP046 - keep explicit Generic base
    embedding_func: EmbeddingFunc

    async def all_keys(self) -> list[str]:
        raise NotImplementedError

    async def get_by_id(self, id: str) -> T | None:
        raise NotImplementedError

    async def get_by_ids(self, ids: list[str], fields: set[str] | None = None) -> list[T | None]:
        raise NotImplementedError

    async def filter_keys(self, data: list[str]) -> set[str]:
        raise NotImplementedError

    async def upsert(self, data: dict[str, T]):
        raise NotImplementedError

    async def drop(self):
        raise NotImplementedError

    async def full_text_search(
        self, query: str, top_k: int = 10, document_ids: list[str] | None = None
    ) -> list[dict]:
        """BM25-style full-text search using PostgreSQL tsvector/tsquery.
        Returns results in the same format as vector chunk queries.
        Default no-op for storages that don't support FTS."""
        return []


@dataclass
class BaseGraphStorage(StorageNameSpace):
    embedding_func: EmbeddingFunc = None

    async def has_node(self, node_id: str) -> bool:
        raise NotImplementedError

    async def has_edge(self, source_node_id: str, target_node_id: str) -> bool:
        raise NotImplementedError

    async def node_degree(self, node_id: str) -> int:
        raise NotImplementedError

    async def edge_degree(self, src_id: str, tgt_id: str) -> int:
        raise NotImplementedError

    async def get_pagerank(self, node_id: str) -> float:
        raise NotImplementedError

    async def get_node(self, node_id: str) -> dict | None:
        raise NotImplementedError

    async def get_edge(
        self, source_node_id: str, target_node_id: str, edge_type: str | None = None
    ) -> dict | None:
        raise NotImplementedError

    async def get_nodes(self, node_ids: list[str]) -> list[dict | None]:
        # Default implementation: loop
        import asyncio

        return await asyncio.gather(*[self.get_node(id) for id in node_ids])

    async def get_edges(self, edge_pairs: list[tuple[str, str]]) -> list[dict | None]:
        # Default implementation: loop
        import asyncio

        return await asyncio.gather(*[self.get_edge(src, tgt) for src, tgt in edge_pairs])

    async def get_edges_between(self, source_node_id: str, target_node_id: str) -> list[dict]:
        raise NotImplementedError

    async def get_node_edges(self, source_node_id: str) -> list[tuple[str, str]] | None:
        raise NotImplementedError

    async def get_node_edges_batch(self, source_node_ids: list[str]) -> list[list[tuple[str, str]]]:
        # Default implementation: loop
        import asyncio

        return await asyncio.gather(*[self.get_node_edges(id) for id in source_node_ids])

    async def get_node_in_edges(self, source_node_id: str) -> list[tuple[str, str]] | None:
        raise NotImplementedError

    async def get_node_out_edges(self, source_node_id: str) -> list[tuple[str, str]] | None:
        raise NotImplementedError

    async def upsert_node(self, node_id: str, node_data: dict[str, str]):
        raise NotImplementedError

    async def upsert_edge(
        self, source_node_id: str, target_node_id: str, edge_data: dict[str, str]
    ):
        raise NotImplementedError

    async def delete_node(self, node_id: str):
        raise NotImplementedError

    async def embed_nodes(self, algorithm: str) -> tuple[np.ndarray, list[str]]:
        raise NotImplementedError("Node embedding is not used in PathRag.")
