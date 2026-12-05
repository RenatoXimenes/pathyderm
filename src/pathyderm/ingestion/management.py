import asyncio
from dataclasses import asdict
from typing import cast

from pathyderm.lib.base import QueryParam, StorageNameSpace
from pathyderm.lib.utils import compute_content_hash, logger


class PathRAGManagementMixin:
    def query(self, query: str, param: QueryParam = QueryParam()):
        loop = self._get_event_loop()
        return loop.run_until_complete(self.aquery(query, param))

    async def aquery(self, query: str, param: QueryParam = QueryParam()):
        if param.mode not in ["local", "global", "hybrid"]:
            raise ValueError(f"Unknown mode {param.mode}")

        response, context_data, retrieval_info = await self.kg_query(
            query,
            self.chunk_entity_relation_graph,
            self.entities_vdb,
            self.relationships_vdb,
            self.text_chunks,
            param,
            asdict(self),
            chunks_vdb=self.chunks_vdb,
            hashing_kv=self.llm_response_cache,
            full_docs_db=self.full_docs,
        )
        await self._query_done()
        return response, context_data, retrieval_info

    async def _query_done(self):
        tasks = []
        for storage_inst in [self.llm_response_cache]:
            if storage_inst is None:
                continue
            tasks.append(cast(StorageNameSpace, storage_inst).index_done_callback())
        await asyncio.gather(*tasks)

    def delete_by_entity(self, entity_name: str):
        loop = self._get_event_loop()
        return loop.run_until_complete(self.adelete_by_entity(entity_name))

    async def adelete_by_entity(self, entity_name: str):
        entity_name = f'"{entity_name.upper()}"'

        try:
            await self.entities_vdb.delete_entity(entity_name)
            await self.relationships_vdb.delete_relation(entity_name)
            await self.chunk_entity_relation_graph.delete_node(entity_name)

            logger.info(f"Entity '{entity_name}' and its relationships have been deleted.")
            await self._delete_by_entity_done()
        except Exception as e:
            logger.error(f"Error while deleting entity '{entity_name}': {e}")

    async def _delete_by_entity_done(self):
        tasks = []
        for storage_inst in [
            self.entities_vdb,
            self.relationships_vdb,
            self.chunk_entity_relation_graph,
        ]:
            if storage_inst is None:
                continue
            tasks.append(cast(StorageNameSpace, storage_inst).index_done_callback())
        await asyncio.gather(*tasks)

    def delete_document(self, doc_content: str):
        loop = self._get_event_loop()
        return loop.run_until_complete(self.adelete_document(doc_content))

    async def _cleanup_fact_triples_for_docs(self, doc_ids: list[str]) -> None:
        """Defensive cleanup of `rag_fact_triples`.

        The primary guarantee against orphans comes from FK CASCADE (namespace, doc_id)
        → rag_documents(namespace, id). When rag_documents is deleted, the
        Postgres removes triples automatically.

        This helper exists as a defense-in-depth for the (rarely) case of FK
        having been disabled/removed in a migration. In normal operation, it does a
        0-row DELETE — negligible cost.
        """
        if not doc_ids:
            return
        ns = getattr(self, "kb_namespace", "") or ""
        if not ns:
            return
        try:
            from pathyderm.ingestion.fact_triples import delete_fact_triples_by_doc_ids

            await delete_fact_triples_by_doc_ids(ns, [d for d in doc_ids if d])
        except Exception as e:
            logger.warning(f"[FactTriples] cleanup failed (non-fatal): {e}")

    async def adelete_document(self, doc_content: str):
        doc_id = compute_content_hash(doc_content, prefix="doc-")

        if await self.full_docs.get_by_id(doc_id):
            await self.full_docs.delete([doc_id])
            if self.chunks_vdb:
                await self.chunks_vdb.delete_by_doc_id(doc_id)
            if self.entities_vdb:
                await self.entities_vdb.delete_by_doc_id(doc_id)
            if self.relationships_vdb:
                await self.relationships_vdb.delete_by_doc_id(doc_id)
            if self.text_chunks and hasattr(self.text_chunks, "delete_by_doc_id"):
                await self.text_chunks.delete_by_doc_id(doc_id)
            await self._cleanup_fact_triples_for_docs([doc_id])
            logger.info(f"Document {doc_id} and all related data deleted.")
        else:
            logger.warning(f"Document {doc_id} not found in full_docs.")
            return

        if self.chunk_entity_relation_graph and hasattr(
            self.chunk_entity_relation_graph, "delete_orphan_nodes"
        ):
            logger.info("Performing orphan node/edge cleanup...")
            await self.chunk_entity_relation_graph.delete_orphan_nodes()
            await self.chunk_entity_relation_graph.delete_orphan_edges()

        # Clean orphan embeddings left behind by crashes or partial ingestion
        await self._cleanup_orphan_embeddings()

        if self.chunk_entity_relation_graph is not None:
            self.chunk_entity_relation_graph._load_graph()

        await self._delete_document_done()

    async def adelete_document_by_id(self, doc_id: str):
        if await self.full_docs.get_by_id(doc_id):
            await self.full_docs.delete([doc_id])
            if self.chunks_vdb:
                await self.chunks_vdb.delete_by_doc_id(doc_id)
            if self.entities_vdb:
                await self.entities_vdb.delete_by_doc_id(doc_id)
            if self.relationships_vdb:
                await self.relationships_vdb.delete_by_doc_id(doc_id)
            if self.text_chunks and hasattr(self.text_chunks, "delete_by_doc_id"):
                await self.text_chunks.delete_by_doc_id(doc_id)
            await self._cleanup_fact_triples_for_docs([doc_id])
            logger.info(f"Document {doc_id} deleted successfully.")

            if self.chunk_entity_relation_graph and hasattr(
                self.chunk_entity_relation_graph, "delete_orphan_nodes"
            ):
                logger.info("Performing orphan node/edge cleanup...")
                await self.chunk_entity_relation_graph.delete_orphan_nodes()
                await self.chunk_entity_relation_graph.delete_orphan_edges()

            # Clean orphan embeddings left behind by crashes or partial ingestion
            await self._cleanup_orphan_embeddings()

            if self.chunk_entity_relation_graph is not None:
                self.chunk_entity_relation_graph._load_graph()

            await self._delete_document_done()
        else:
            logger.warning(f"Document {doc_id} not found.")

    async def adelete_document_by_parent_id(self, parent_doc_id: str):
        if not hasattr(self.full_docs, "delete_by_parent_id"):
            logger.warning("Storage does not support delete_by_parent_id")
            return

        logger.info(f"Deleting document via parent_doc_id: {parent_doc_id}")
        deleted_ids = await self.full_docs.delete_by_parent_id(parent_doc_id)

        if deleted_ids:
            logger.info(f"Deleted {len(deleted_ids)} documents from full_docs. Performing cleanup.")
            for doc_id in deleted_ids:
                if self.chunks_vdb:
                    await self.chunks_vdb.delete_by_doc_id(doc_id)
                if self.entities_vdb:
                    await self.entities_vdb.delete_by_doc_id(doc_id)
                if self.relationships_vdb:
                    await self.relationships_vdb.delete_by_doc_id(doc_id)
                if self.text_chunks and hasattr(self.text_chunks, "delete_by_doc_id"):
                    await self.text_chunks.delete_by_doc_id(doc_id)
            await self._cleanup_fact_triples_for_docs(deleted_ids)

        if self.chunk_entity_relation_graph:
            if hasattr(self.chunk_entity_relation_graph, "delete_evidence_by_doc_ids"):
                await self.chunk_entity_relation_graph.delete_evidence_by_doc_ids(deleted_ids)

            if hasattr(self.chunk_entity_relation_graph, "delete_orphan_nodes"):
                logger.info("Performing orphan node/edge cleanup...")
                await self.chunk_entity_relation_graph.delete_orphan_nodes()
                await self.chunk_entity_relation_graph.delete_orphan_edges()

        # Clean orphan embeddings left behind by crashes or partial ingestion
        await self._cleanup_orphan_embeddings()

        if self.chunk_entity_relation_graph is not None:
            self.chunk_entity_relation_graph._load_graph()

        await self._delete_document_done()

    async def adelete_documents_by_ids(self, doc_ids: list[str]):
        if not doc_ids:
            return

        logger.info(f"Batch deleting {len(doc_ids)} documents...")
        await self.full_docs.delete(doc_ids)
        await self._cleanup_fact_triples_for_docs(doc_ids)
        logger.info(f"Batch deletion of {len(doc_ids)} documents completed.")

        if self.chunk_entity_relation_graph:
            if hasattr(self.chunk_entity_relation_graph, "delete_evidence_by_doc_ids"):
                await self.chunk_entity_relation_graph.delete_evidence_by_doc_ids(doc_ids)

            if hasattr(self.chunk_entity_relation_graph, "delete_orphan_nodes"):
                logger.info("Performing orphan node/edge cleanup...")
                await self.chunk_entity_relation_graph.delete_orphan_nodes()
                await self.chunk_entity_relation_graph.delete_orphan_edges()

        # Clean orphan embeddings left behind by crashes or partial ingestion
        await self._cleanup_orphan_embeddings()

        if self.chunk_entity_relation_graph is not None:
            self.chunk_entity_relation_graph._load_graph()

        await self._delete_document_done()

    async def _cleanup_orphan_embeddings(self):
        """Call cleanup_orphan_embeddings on all VDB storages that support it."""
        for vdb in [self.entities_vdb, self.relationships_vdb, self.chunks_vdb]:
            if vdb and hasattr(vdb, "cleanup_orphan_embeddings"):
                try:
                    await vdb.cleanup_orphan_embeddings()
                except Exception as e:
                    logger.warning(f"Orphan embedding cleanup failed for {vdb}: {e}")

    async def _delete_document_done(self):
        tasks = []
        for storage_inst in [
            self.full_docs,
            self.text_chunks,
            self.chunks_vdb,
            self.entities_vdb,
            self.relationships_vdb,
        ]:
            if storage_inst is None:
                continue
            tasks.append(cast(StorageNameSpace, storage_inst).index_done_callback())
        await asyncio.gather(*tasks)
