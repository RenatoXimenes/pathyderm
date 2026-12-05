import asyncio
from dataclasses import asdict
from datetime import datetime
from typing import cast
from zoneinfo import ZoneInfo

from tqdm.asyncio import tqdm as tqdm_async

from pathyderm.lib.base import StorageNameSpace
from pathyderm.lib.prompts import PROMPTS
from pathyderm.lib.utils import (
    compute_content_hash,
    compute_mdhash_id,
    logger,
    normalize_for_embedding,
)


class PathRAGIngestionMixin:
    def insert(self, string_or_strings, doc_metadata=None):
        loop = self._get_event_loop()
        return loop.run_until_complete(self.ainsert(string_or_strings, doc_metadata))

    async def ainsert(
        self,
        string_or_strings,
        doc_metadata=None,
        timings=None,
        force=False,
        progress_callback=None,
        check_cancel=None,
    ):
        update_storage = False
        try:
            if isinstance(string_or_strings, str):
                string_or_strings = [string_or_strings]

            if doc_metadata is None:
                doc_metadata = [{}] * len(string_or_strings)
            elif isinstance(doc_metadata, dict):
                doc_metadata = [doc_metadata]

            new_docs = {
                f"doc-{meta.get('document_id')}"
                if meta.get("document_id")
                else compute_content_hash(c.strip(), prefix="doc-"): {
                    "content": c.strip(),
                    **meta,
                }
                for c, meta in zip(string_or_strings, doc_metadata, strict=False)
            }
            if force:
                _add_doc_keys = list(new_docs.keys())
            else:
                _add_doc_keys = await self.full_docs.filter_keys(list(new_docs.keys()))

            new_docs = {k: v for k, v in new_docs.items() if k in _add_doc_keys}
            if not new_docs:
                logger.warning("All docs are already in the storage")
                return

            update_storage = True
            logger.info(f"📄 [PathRAG] Inserting {len(new_docs)} new documents")
            await self.full_docs.upsert(new_docs)

            inserting_chunks = {}
            for doc_key, doc in tqdm_async(new_docs.items(), desc="Chunking documents", unit="doc"):
                chunks = {}
                filename = doc.get("filename", "Unknown")
                doc_type = filename.split(".")[-1].lower() if "." in filename else "unknown"

                cleaned_content = normalize_for_embedding(doc["content"])
                page_map = doc.get("page_map")

                for dp in self.chunking_by_token_size(
                    cleaned_content,
                    overlap_token_size=self.chunk_overlap_token_size,
                    max_token_size=self.chunk_token_size,
                    min_token_size=getattr(self, "chunk_min_token_size", 100),
                    tiktoken_model=self.tiktoken_model_name,
                    page_map=page_map,
                ):
                    page_number = dp.get("page_number", [1])
                    if isinstance(page_number, list) and page_number:
                        page_number = page_number[0]
                    elif not isinstance(page_number, int):
                        page_number = 1

                    chunk_index = dp.get("chunk_order_index", 0)
                    chunk_id = self._build_chunk_id(doc_key, page_number, chunk_index)

                    enriched_meta = {
                        "content": dp.get("content", ""),
                        **dp,
                        "chunk_id": chunk_id,
                        "full_doc_id": doc_key,
                        "filename": filename,
                        "language": dp.get("language")
                        or doc.get("language")
                        or PROMPTS["DEFAULT_LANGUAGE"],
                        "document_type": doc_type,
                        "chunk_type": "paragraph",
                        "topics": [],
                        "entities": [],
                        "evidence_type": "primary",
                        "confidence": 1.0,
                        "ingestion": {
                            "embedding_model": getattr(
                                self.embedding_func, "model_name", "unknown"
                            ),
                            "ingested_at": datetime.now(ZoneInfo("America/Sao_Paulo")).isoformat(),
                            "normalization_version": "sha256_nfkc_lower_ws_v1",
                        },
                        "source_chunk_id": chunk_id,
                        "document_id": doc.get("document_id"),
                    }

                    section_path = dp.get("section_path", "")
                    is_structural = dp.get("is_structural", False)
                    embedding_prefix = ""
                    if filename and filename != "Unknown":
                        clean_name = filename.rsplit(".", 1)[0] if "." in filename else filename
                        embedding_prefix += clean_name + ". "
                    if section_path:
                        embedding_prefix += section_path + ". "

                    if is_structural and dp.get("_structural_neighbor_context"):
                        enriched_meta["_embedding_content"] = (
                            embedding_prefix + dp["_structural_neighbor_context"]
                        )
                    elif embedding_prefix:
                        enriched_meta["_embedding_content"] = (
                            embedding_prefix + enriched_meta["content"]
                        )
                    else:
                        enriched_meta["_embedding_content"] = enriched_meta["content"]

                    enriched_meta["section_path"] = section_path
                    enriched_meta["is_structural"] = is_structural
                    chunks[chunk_id] = enriched_meta
                inserting_chunks.update(chunks)

            if force:
                _add_chunk_keys = list(inserting_chunks.keys())
            else:
                _add_chunk_keys = await self.text_chunks.filter_keys(list(inserting_chunks.keys()))
            inserting_chunks = {k: v for k, v in inserting_chunks.items() if k in _add_chunk_keys}
            if not inserting_chunks:
                logger.warning("All chunks are already in the storage")
                # Even if chunks are cached, we still must flush the full_docs
                # callback to ensure the document itself gets marked as completed
                # and persisted in the relational database properly.
                if self.full_docs is not None:
                    await self.full_docs.index_done_callback()
                if self.text_chunks is not None:
                    await self.text_chunks.index_done_callback()
                return

            logger.info(f"🧩 [PathRAG] Generated {len(inserting_chunks)} chunks from documents")

            import time

            # When resuming (force=True), determine which chunks still need entity extraction.
            # Must happen BEFORE the upsert below, which would overwrite the stored flag.
            if force:
                stored_raw = await self.text_chunks.get_by_ids(list(inserting_chunks.keys()))
                stored_map = {
                    chunk_id: data
                    for chunk_id, data in zip(inserting_chunks.keys(), stored_raw, strict=False)
                    if data is not None
                }
                extraction_chunks = {}
                for k, v in inserting_chunks.items():
                    if stored_map.get(k, {}).get("entities_extracted"):
                        # Preserve the flag so the upsert below doesn't erase it
                        inserting_chunks[k]["entities_extracted"] = True
                    else:
                        extraction_chunks[k] = v
                skipped = len(inserting_chunks) - len(extraction_chunks)
                if skipped:
                    logger.info(
                        f"⏭️ [PathRAG] Resuming: skipping {skipped} already-extracted chunks, {len(extraction_chunks)} remaining"
                    )
            else:
                extraction_chunks = inserting_chunks

            # Save text chunks to KV storage FIRST (extraction needs it)
            await self.text_chunks.upsert(inserting_chunks)
            if self.full_docs is not None:
                await self.full_docs.index_done_callback()
            if self.text_chunks is not None:
                await self.text_chunks.index_done_callback()

            # Build cross-doc reference index from chunk content
            try:
                from pathyderm.retrieval.reference_resolver import get_reference_index

                _ref_idx = get_reference_index()
                for cid, chunk in inserting_chunks.items():
                    content = chunk.get("content", "")
                    if content:
                        _ref_idx.add_chunk(cid, content)
                logger.info(
                    f"[ReferenceIndex] Indexed {len(inserting_chunks)} chunks, "
                    f"{len(_ref_idx)} unique tokens"
                )
            except Exception as e:
                logger.warning(f"[ReferenceIndex] Failed (non-fatal): {e}")

            # === RUN VECTORIZATION + ENTITY EXTRACTION IN PARALLEL ===
            t0_parallel = time.time()
            logger.info("🔢 [PathRAG] Starting Vectorization + Entity Extraction in PARALLEL...")

            async def _do_vectorization():
                # Skip vectorization if RAG embedding is disabled
                _rag_enabled = self.addon_params.get("rag_enabled", True)
                if not _rag_enabled:
                    logger.info("⏭️ [PathRAG] RAG disabled — skipping vectorization")
                    return 0.0
                t0_vec = time.time()
                logger.info(f"🔢 [PathRAG] Vectorizing {len(inserting_chunks)} chunks...")
                await self.chunks_vdb.upsert(inserting_chunks)
                elapsed = time.time() - t0_vec
                logger.info(f"✅ [PathRAG] Vectorization complete ({elapsed:.2f}s)")
                return elapsed

            async def _do_entity_extraction():
                # Skip entity extraction if PathRAG graph is disabled
                _pathrag_enabled = self.addon_params.get("pathrag_enabled", True)
                if not _pathrag_enabled:
                    logger.info("⏭️ [PathRAG] PathRAG disabled — skipping entity extraction")
                    return None, 0.0, 0, 0
                if not extraction_chunks:
                    logger.info(
                        "⏭️ [PathRAG] All chunks already extracted — skipping entity extraction"
                    )
                    return None, 0.0, 0, 0
                t0_llm = time.time()
                logger.info("🕵️ [PathRAG] Starting Entity Extraction (LLM)...")
                try:
                    result = await self.extract_entities(
                        extraction_chunks,
                        knowledge_graph_inst=self.chunk_entity_relation_graph,
                        entity_vdb=self.entities_vdb,
                        relationships_vdb=self.relationships_vdb,
                        global_config=asdict(self),
                        text_chunks_storage=self.text_chunks,
                        chunks_vdb=self.chunks_vdb,
                        progress_callback=progress_callback,
                        check_cancel=check_cancel,
                    )
                    elapsed = time.time() - t0_llm
                    logger.info(f"✅ [PathRAG] Entity Extraction complete ({elapsed:.2f}s)")

                    e_count = getattr(result, "_extracted_entities_count", 0) if result else 0
                    r_count = getattr(result, "_extracted_relations_count", 0) if result else 0
                    return result, elapsed, e_count, r_count
                except Exception as e:
                    elapsed = time.time() - t0_llm
                    logger.error(
                        f"❌ [PathRAG] Entity Extraction FAILED after {elapsed:.2f}s "
                        f"(non-fatal, vectorization continues): {e}"
                    )
                    return None, elapsed, 0, 0

            async def _do_span_classification():
                t0_span = time.time()
                try:
                    from pathyderm.retrieval.span_classifier import classify_chunks_structural

                    scores = classify_chunks_structural(inserting_chunks)
                    for cid, s in scores.items():
                        if cid in inserting_chunks:
                            inserting_chunks[cid]["position_ratio"] = s["position_ratio"]
                    elapsed = time.time() - t0_span
                    logger.info(
                        f"✅ [PathRAG] Structural scoring complete ({elapsed:.4f}s, "
                        f"{len(scores)} chunks)"
                    )
                    return scores, elapsed
                except Exception as e:
                    elapsed = time.time() - t0_span
                    logger.warning(
                        f"⚠️ [PathRAG] Structural scoring FAILED ({elapsed:.4f}s, non-fatal): {e}"
                    )
                    return {}, elapsed

            (
                vec_elapsed,
                (maybe_new_kg, llm_elapsed, entities_count, relations_count),
                (span_scores, span_elapsed),
            ) = await asyncio.gather(
                _do_vectorization(),
                _do_entity_extraction(),
                _do_span_classification(),
            )

            parallel_elapsed = time.time() - t0_parallel
            logger.info(
                f"⚡ [PathRAG] Parallel stage complete in {parallel_elapsed:.2f}s "
                f"(vec: {vec_elapsed:.2f}s, extraction: {llm_elapsed:.2f}s, "
                f"struct: {span_elapsed:.4f}s) "
                f"— saved {vec_elapsed + llm_elapsed + span_elapsed - parallel_elapsed:.1f}s vs serial"
            )

            if span_scores:
                await self.text_chunks.upsert(inserting_chunks)

            if timings is not None:
                timings["vectorization"] = vec_elapsed
                timings["llm_extraction"] = llm_elapsed
                timings["extracted_entities"] = entities_count
                timings["extracted_relations"] = relations_count
                timings["vector_chunks"] = len(inserting_chunks)
                # Chunking parameters used in this intake (auditory)
                timings["chunk_token_size"] = self.chunk_token_size
                timings["chunk_overlap_token_size"] = self.chunk_overlap_token_size
                timings["chunk_min_token_size"] = getattr(self, "chunk_min_token_size", 100)

            # --- [Architecture 2] Fact-triples extraction (opt-in) ---
            # Runs independently of KG state (entities/relations). Even
            # if entity extraction failed or found nothing, triples
            # can be extracted from chunks for direct retrieval.
            # Historical bug: when maybe_new_kg=None returned early,
            # fact-triples were silently skipped.
            try:
                _ft_enabled = bool(self.addon_params.get("fact_triples_enabled", False))
                if _ft_enabled and inserting_chunks:
                    await self._ingest_fact_triples(inserting_chunks)
            except Exception as _ft_err:
                logger.warning(f"⚠️ [PathRAG] Fact-triples extraction failed (non-fatal): {_ft_err}")

            if maybe_new_kg is None:
                logger.warning("No new entities and relationships found")
                return

            self.chunk_entity_relation_graph = maybe_new_kg

            # --- Automatic Deterministic Dedup (safety net) ---
            # It only makes sense when there is a KG (entities/relations). Skip if empty.
            try:
                from ..graph.resolution.entity_resolution import EntityResolutionPipeline

                dedup_pipeline = EntityResolutionPipeline(self)
                det_proposals = await dedup_pipeline.run_deterministic_deduplication()
                if det_proposals:
                    logger.info(
                        f"🔄 [PathRAG] Auto-merging {len(det_proposals)} deterministic duplicates..."
                    )
                    merges = [{"source": p["source"], "target": p["target"]} for p in det_proposals]
                    merged_count = await dedup_pipeline.apply_merges(merges)
                    logger.info(f"✅ [PathRAG] Auto-merged {merged_count} duplicate entities.")
            except Exception as e:
                logger.warning(f"⚠️ [PathRAG] Auto-dedup failed (non-fatal): {e}")
            # -----------------------------------------------
        finally:
            if update_storage:
                await self._insert_done()

    async def _ingest_fact_triples(self, inserting_chunks: dict):
        """Extract + triple index in parallel. Best-efffort.

        inserting_chunks: dict[chunk_id → {content, full_doc_id, ...}]
        """
        import time as _t

        from pathyderm.ingestion.fact_triples import extract_fact_triples, index_fact_triples

        _t0 = _t.time()
        logger.info(f"🔷 [PathRAG] Extracting fact-triples from {len(inserting_chunks)} chunks...")

        async def _process_chunk(chunk_id: str, chunk: dict):
            content = str(chunk.get("content", ""))[:6000]
            if len(content) < 50:
                return 0
            # Without full_doc_id the triple has no way of erasing via FK
            # (NULL ESCAPE MATCH SIMPLE) Jump to not raise orphan.
            full_doc_id = chunk.get("full_doc_id")
            if not full_doc_id:
                return 0
            triples = await extract_fact_triples(content, self.llm_model_func)
            if not triples:
                return 0
            return await index_fact_triples(
                triples=triples,
                namespace=self.kb_namespace,
                source_id=chunk_id,
                doc_id=full_doc_id,
                embedding_func=self.embedding_func,
                confidence=1.0,
                meta={
                    "page_number": chunk.get("page_number"),
                    "chunk_order_index": chunk.get("chunk_order_index"),
                },
            )

        # Respects embedding_func_max_async concurrency
        sem = asyncio.Semaphore(max(1, getattr(self, "embedding_func_max_async", 8) // 2))

        async def _guarded(cid, c):
            async with sem:
                return await _process_chunk(cid, c)

        counts = await asyncio.gather(
            *(_guarded(cid, c) for cid, c in inserting_chunks.items()),
            return_exceptions=True,
        )
        total = sum(x for x in counts if isinstance(x, int))
        logger.info(f"✅ [PathRAG] Indexed {total} fact-triples in {_t.time() - _t0:.2f}s")

    async def _insert_done(self):
        tasks = []
        for storage_inst in [
            self.full_docs,
            self.text_chunks,
            self.llm_response_cache,
            self.entities_vdb,
            self.relationships_vdb,
            self.chunks_vdb,
            self.chunk_entity_relation_graph,
        ]:
            if storage_inst is None:
                continue
            tasks.append(cast(StorageNameSpace, storage_inst).index_done_callback())
        await asyncio.gather(*tasks)

    def insert_custom_kg(self, custom_kg: dict):
        loop = self._get_event_loop()
        return loop.run_until_complete(self.ainsert_custom_kg(custom_kg))

    async def ainsert_custom_kg(self, custom_kg: dict):
        update_storage = False
        try:
            all_chunks_data = {}
            chunk_to_source_map = {}
            for chunk_data in custom_kg.get("chunks", []):
                chunk_content = chunk_data["content"]
                source_id = chunk_data["source_id"]
                chunk_id = chunk_data.get("chunk_id")
                if not chunk_id:
                    full_doc_id = chunk_data.get("full_doc_id")
                    page_number = chunk_data.get("page_number", 1)
                    chunk_index = chunk_data.get("chunk_order_index", 0)
                    if isinstance(page_number, list) and page_number:
                        page_number = page_number[0]
                    elif not isinstance(page_number, int):
                        page_number = 1

                    if full_doc_id:
                        chunk_id = self._build_chunk_id(
                            full_doc_id,
                            page_number,
                            chunk_index,
                        )
                    else:
                        chunk_id = compute_content_hash(chunk_content.strip(), prefix="chunk-")

                chunk_entry = {
                    "content": chunk_content.strip(),
                    "source_id": source_id,
                    "chunk_id": chunk_id,
                }
                for field in [
                    "full_doc_id",
                    "filename",
                    "page_number",
                    "chunk_order_index",
                ]:
                    if field in chunk_data:
                        chunk_entry[field] = chunk_data[field]
                all_chunks_data[chunk_id] = chunk_entry
                chunk_to_source_map[source_id] = chunk_id
                update_storage = True

            if self.chunks_vdb is not None and all_chunks_data:
                await self.chunks_vdb.upsert(all_chunks_data)
            if self.text_chunks is not None and all_chunks_data:
                await self.text_chunks.upsert(all_chunks_data)

            all_entities_data = []
            for entity_data in custom_kg.get("entities", []):
                entity_name = f'"{entity_data["entity_name"].upper()}"'
                entity_type = entity_data.get("entity_type", "UNKNOWN")
                description = entity_data.get("description", "No description provided")

                source_chunk_id = entity_data.get("source_id", "UNKNOWN")
                source_id = chunk_to_source_map.get(source_chunk_id, "UNKNOWN")
                if source_id == "UNKNOWN":
                    logger.warning(
                        f"Entity '{entity_name}' has an UNKNOWN source_id. Please check the source mapping."
                    )

                node_data = {
                    "entity_type": entity_type,
                    "description": description,
                    "source_id": source_id,
                }
                await self.chunk_entity_relation_graph.upsert_node(
                    entity_name,
                    node_data=node_data,
                )
                node_data["entity_name"] = entity_name
                all_entities_data.append(node_data)
                update_storage = True

            all_relationships_data = []
            for relationship_data in custom_kg.get("relationships", []):
                src_id = f'"{relationship_data["src_id"].upper()}"'
                tgt_id = f'"{relationship_data["tgt_id"].upper()}"'
                description = relationship_data["description"]
                keywords = relationship_data["keywords"]
                weight = relationship_data.get("weight", 1.0)

                source_chunk_id = relationship_data.get("source_id", "UNKNOWN")
                source_id = chunk_to_source_map.get(source_chunk_id, "UNKNOWN")
                if source_id == "UNKNOWN":
                    logger.warning(
                        f"Relationship from '{src_id}' to '{tgt_id}' has an UNKNOWN source_id. Please check the source mapping."
                    )

                for need_insert_id in [src_id, tgt_id]:
                    if await self.chunk_entity_relation_graph.has_node(need_insert_id):
                        continue
                    from pathyderm.ingestion.parsing import _infer_entity_type

                    inferred = _infer_entity_type(need_insert_id.strip('"'), "UNKNOWN")
                    resolved_type = inferred if inferred != "UNKNOWN" else "OUTROS"
                    await self.chunk_entity_relation_graph.upsert_node(
                        need_insert_id,
                        node_data={
                            "source_id": source_id,
                            "description": f"Auto-created from relationship: {description[:200]}",
                            "entity_type": resolved_type,
                        },
                    )

                await self.chunk_entity_relation_graph.upsert_edge(
                    src_id,
                    tgt_id,
                    edge_data={
                        "weight": weight,
                        "description": description,
                        "keywords": keywords,
                        "source_id": source_id,
                    },
                )
                edge_data = {
                    "src_id": src_id,
                    "tgt_id": tgt_id,
                    "description": description,
                    "keywords": keywords,
                }
                all_relationships_data.append(edge_data)
                update_storage = True

            if self.entities_vdb is not None:
                data_for_vdb = {
                    compute_mdhash_id(dp["entity_name"], prefix="ent-"): {
                        **dp,
                        "content": dp["entity_name"] + dp["description"],
                        "entity_name": dp["entity_name"],
                    }
                    for dp in all_entities_data
                }
                await self.entities_vdb.upsert(data_for_vdb)

            if self.relationships_vdb is not None:
                data_for_vdb = {
                    compute_mdhash_id(dp["src_id"] + dp["tgt_id"], prefix="rel-"): {
                        **dp,
                        "content": dp["keywords"] + dp["src_id"] + dp["tgt_id"] + dp["description"],
                    }
                    for dp in all_relationships_data
                }
                await self.relationships_vdb.upsert(data_for_vdb)
        finally:
            if update_storage:
                await self._insert_done()
