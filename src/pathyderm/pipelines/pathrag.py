import asyncio
import logging
import os
from dataclasses import asdict, dataclass, field
from datetime import datetime
from functools import partial

from pathyderm.ingestion.chunking import chunking_by_token_size
from pathyderm.ingestion.management import PathRAGManagementMixin
from pathyderm.ingestion.pipeline import PathRAGIngestionMixin
from pathyderm.kg.demo import JsonKVStorage, NanoVectorDBStorage, NetworkXStorage
from pathyderm.lib.base import (
    BaseGraphStorage,
    BaseKVStorage,
    BaseVectorStorage,
    QueryParam,
)
from pathyderm.lib.utils import (
    EmbeddingFunc,
    convert_response_to_json,
    limit_async_func_call,
    logger,
    set_logger,
)
from pathyderm.llm.openai import (
    openai_complete,
    openai_embedding,
)


def lazy_external_import(module_name: str, class_name: str):
    import inspect

    caller_frame = inspect.currentframe().f_back
    module = inspect.getmodule(caller_frame)
    package = module.__package__ if module else None

    def import_class(*args, **kwargs):
        import importlib

        module_obj = importlib.import_module(module_name, package=package)
        cls = getattr(module_obj, class_name)
        return cls(*args, **kwargs)

    return import_class


def build_chunk_id(full_doc_id: str, page_number: int, chunk_index: int) -> str:
    return f"{full_doc_id}::p{page_number}::c{chunk_index}"


Neo4JStorage = lazy_external_import("pathyderm.kg.neo4j_impl", "Neo4JStorage")
OracleKVStorage = lazy_external_import("pathyderm.kg.oracle_impl", "OracleKVStorage")
OracleGraphStorage = lazy_external_import("pathyderm.kg.oracle_impl", "OracleGraphStorage")
OracleVectorDBStorage = lazy_external_import("pathyderm.kg.oracle_impl", "OracleVectorDBStorage")
MilvusVectorDBStorge = lazy_external_import("pathyderm.kg.milvus_impl", "MilvusVectorDBStorge")
MongoKVStorage = lazy_external_import("pathyderm.kg.mongo_impl", "MongoKVStorage")
ChromaVectorDBStorage = lazy_external_import("pathyderm.kg.chroma_impl", "ChromaVectorDBStorage")
TiDBKVStorage = lazy_external_import("pathyderm.kg.tidb_impl", "TiDBKVStorage")
TiDBVectorDBStorage = lazy_external_import("pathyderm.kg.tidb_impl", "TiDBVectorDBStorage")
AGEStorage = lazy_external_import("pathyderm.kg.age_impl", "AGEStorage")
PostgresKVStorage = lazy_external_import("pathyderm.kg.postgres.kv", "PostgresKVStorage")
PostgresVectorDBStorage = lazy_external_import(
    "pathyderm.kg.postgres.vector", "PostgresVectorDBStorage"
)
PostgresGraphStorage = lazy_external_import("pathyderm.kg.postgres.graph", "PostgresGraphStorage")


def always_get_an_event_loop() -> asyncio.AbstractEventLoop:
    try:
        current_loop = asyncio.get_event_loop()
        if current_loop.is_closed():
            raise RuntimeError("Event loop is closed.")
        return current_loop
    except RuntimeError:
        logger.info("Creating a new event loop in main thread.")
        new_loop = asyncio.new_event_loop()
        asyncio.set_event_loop(new_loop)
        return new_loop


@dataclass
class PathRAG(PathRAGIngestionMixin, PathRAGManagementMixin):
    working_dir: str = field(
        default_factory=lambda: f"./PathRAG_cache_{datetime.now().strftime('%Y-%m-%d-%H:%M:%S')}"
    )
    embedding_cache_config: dict = field(
        default_factory=lambda: {
            "enabled": False,
            "similarity_threshold": 0.95,
            "use_llm_check": False,
        }
    )
    kv_storage: str = field(default="PostgresKVStorage")
    vector_storage: str = field(default="PostgresVectorDBStorage")
    graph_storage: str = field(default="PostgresGraphStorage")

    # Default DEBUG: `set_logger` in __post_init__ sets level=DEBUG.
    # It used to be `lambda: logger.level` but it captured NOTSET (0) BEFORE
    # of set_logger running, making the logger inherit from root (usually ERROR
    # when running via test_qa_accuracy). Result: no INFO wrote
    # on PathRAG.log during benchmark. Override via PathRAG(log_level=...)
    # se quiser silenciar.
    log_level: int | str = field(default=logging.DEBUG)

    chunk_token_size: int = 600
    chunk_overlap_token_size: int = 80
    chunk_min_token_size: int = 100  # merge chunks <100 tokens with next (anti-fragmentation)
    tiktoken_model_name: str = "gpt-4o-mini"
    kb_namespace: str = "default"

    entity_extract_max_gleaning: int = 1
    entity_summary_to_max_tokens: int = 500

    node_embedding_algorithm: str = "node2vec"
    node2vec_params: dict = field(
        default_factory=lambda: {
            "dimensions": 1536,
            "num_walks": 10,
            "walk_length": 40,
            "window_size": 2,
            "iterations": 3,
            "random_seed": 3,
        }
    )

    embedding_func: EmbeddingFunc = field(default_factory=lambda: openai_embedding)
    embedding_batch_num: int = 32
    embedding_func_max_async: int = 16

    llm_model_func: callable = openai_complete
    llm_model_name: str = ""
    llm_model_max_token_size: int = field(
        default_factory=lambda: int(os.getenv("MAX_TOKENS", 32768))
    )
    llm_model_max_async: int = 24
    llm_limiter_name: str = "global_llm"
    llm_model_kwargs: dict = field(default_factory=dict)

    vector_db_storage_cls_kwargs: dict = field(default_factory=dict)
    enable_llm_cache: bool = True
    addon_params: dict = field(default_factory=dict)
    convert_response_to_json_func: callable = convert_response_to_json

    def __post_init__(self):
        # Logs stay in logs/ (gitignored). Creates dir if not.
        os.makedirs("logs", exist_ok=True)
        log_file = os.path.join("logs", "PathRAG.log")
        set_logger(log_file)
        logger.setLevel(self.log_level)
        logger.info(f"Logger initialized for working directory: {self.working_dir}")

        self.chunking_by_token_size = chunking_by_token_size
        from pathyderm.generation.pipeline import kg_query
        from pathyderm.ingestion.extraction import extract_entities

        self.extract_entities = extract_entities
        self.kg_query = kg_query

        self.key_string_value_json_storage_cls: type[BaseKVStorage] = self._get_storage_class()[
            self.kv_storage
        ]
        self.vector_db_storage_cls: type[BaseVectorStorage] = self._get_storage_class()[
            self.vector_storage
        ]
        self.graph_storage_cls: type[BaseGraphStorage] = self._get_storage_class()[
            self.graph_storage
        ]

        if not os.path.exists(self.working_dir):
            logger.info(f"Creating working directory {self.working_dir}")
            os.makedirs(self.working_dir)

        self.llm_response_cache = (
            self.key_string_value_json_storage_cls(
                namespace=f"llm_response_cache_{self.kb_namespace}",
                global_config=asdict(self),
                embedding_func=None,
            )
            if self.enable_llm_cache
            else None
        )

        if getattr(self, "embedding_func_max_async", 0) > 0:
            self.embedding_func = limit_async_func_call(
                self.embedding_func_max_async, limiter_name="global_embed"
            )(self.embedding_func)

        self.full_docs = self.key_string_value_json_storage_cls(
            namespace=self.kb_namespace,
            global_config=asdict(self),
            embedding_func=self.embedding_func,
            storage_mode="full_docs",
        )
        self.text_chunks = self.key_string_value_json_storage_cls(
            namespace=self.kb_namespace,
            global_config=asdict(self),
            embedding_func=self.embedding_func,
        )
        self.chunk_entity_relation_graph = self.graph_storage_cls(
            namespace=self.kb_namespace,
            global_config=asdict(self),
            embedding_func=self.embedding_func,
        )

        self.entities_vdb = self.vector_db_storage_cls(
            namespace=self.kb_namespace,
            global_config=asdict(self),
            embedding_func=self.embedding_func,
            meta_fields={
                "entity_name",
                "entity_type",
                "language",
                "document_type",
                "chunk_type",
                "topics",
                "entities",
                "evidence_type",
                "confidence",
                "ingestion",
                "page_number",
            },
            storage_type="nodes",
        )
        self.relationships_vdb = self.vector_db_storage_cls(
            namespace=self.kb_namespace,
            global_config=asdict(self),
            embedding_func=self.embedding_func,
            meta_fields={
                "src_id",
                "tgt_id",
                "language",
                "document_type",
                "chunk_type",
                "topics",
                "entities",
                "evidence_type",
                "confidence",
                "ingestion",
                "page_number",
            },
            storage_type="edges",
        )
        self.chunks_vdb = self.vector_db_storage_cls(
            namespace=self.kb_namespace,
            global_config=asdict(self),
            embedding_func=self.embedding_func,
            meta_fields={
                "full_doc_id",
                "chunk_order_index",
                "content",
                "filename",
                "page_number",
                "char_index",
                "language",
                "document_type",
                "chunk_type",
                "topics",
                "entities",
                "evidence_type",
                "confidence",
                "ingestion",
                "start_line",
                "end_line",
                "section_path",
                "is_structural",
                "position_ratio",
            },
        )

        self._setup_llm_model_func()

    def _setup_llm_model_func(self):
        self.llm_model_func = limit_async_func_call(
            self.llm_model_max_async, limiter_name=self.llm_limiter_name
        )(
            partial(
                self.llm_model_func,
                hashing_kv=self.llm_response_cache
                if self.llm_response_cache and hasattr(self.llm_response_cache, "global_config")
                else self.key_string_value_json_storage_cls(global_config=asdict(self)),
                **self.llm_model_kwargs,
            )
        )

    @staticmethod
    def _build_chunk_id(full_doc_id: str, page_number: int, chunk_index: int) -> str:
        return build_chunk_id(full_doc_id, page_number, chunk_index)

    @staticmethod
    def _get_event_loop() -> asyncio.AbstractEventLoop:
        return always_get_an_event_loop()

    def _get_storage_class(self) -> type[BaseGraphStorage]:
        return {
            "JsonKVStorage": JsonKVStorage,
            "OracleKVStorage": OracleKVStorage,
            "MongoKVStorage": MongoKVStorage,
            "TiDBKVStorage": TiDBKVStorage,
            "NanoVectorDBStorage": NanoVectorDBStorage,
            "OracleVectorDBStorage": OracleVectorDBStorage,
            "MilvusVectorDBStorge": MilvusVectorDBStorge,
            "ChromaVectorDBStorage": ChromaVectorDBStorage,
            "TiDBVectorDBStorage": TiDBVectorDBStorage,
            "NetworkXStorage": NetworkXStorage,
            "Neo4JStorage": Neo4JStorage,
            "OracleGraphStorage": OracleGraphStorage,
            "AGEStorage": AGEStorage,
            "PostgresKVStorage": PostgresKVStorage,
            "PostgresVectorDBStorage": PostgresVectorDBStorage,
            "PostgresGraphStorage": PostgresGraphStorage,
        }


__all__ = [
    "PathRAG",
    "QueryParam",
    "always_get_an_event_loop",
    "build_chunk_id",
]
