# Adapted from BUPT-GAMMA/PathRAG (MIT License).
# See THIRD_PARTY_NOTICES.md for the upstream copyright and permission notice.
import asyncio
import difflib
import re
from collections import defaultdict
from collections.abc import Callable

from tqdm.asyncio import tqdm as tqdm_async

from pathyderm.ingestion.extraction_handlers import (
    _handle_single_entity_extraction,
    _handle_single_keywords_extraction,
    _handle_single_language_extraction,
    _handle_single_relationship_extraction,
)
from pathyderm.kg.merger import _merge_edges_then_upsert, _merge_nodes_then_upsert
from pathyderm.kg.resolution.entity_resolution import get_normalized_key
from pathyderm.lib.base import (
    BaseGraphStorage,
    BaseKVStorage,
    BaseVectorStorage,
    TextChunkSchema,
)
from pathyderm.lib.prompts import PROMPTS, get_prompt
from pathyderm.lib.utils import (
    compute_content_hash,
    encode_string_by_tiktoken,
    logger,
    pack_user_ass_to_openai_messages,
    remove_accents,
    split_string_by_multi_markers,
)


def align_entity_to_text(entity_name: str, chunk_text: str) -> tuple[int, int] | None:
    """Find the exact position of the entity in the text (Source Grounding)."""
    if not entity_name or not chunk_text:
        return None

    # Normalizing both entity and text (lowercasing and removing accents) for fair comparison.
    # remove_accents preserves length (1 char for 1 char).
    lower_entity = remove_accents(entity_name).lower()
    lower_text = remove_accents(chunk_text).lower()

    # 1. Exact match (case/accent-insensitive)
    idx = lower_text.find(lower_entity)
    if idx >= 0:
        return (idx, idx + len(entity_name))

    # 2. Fuzzy match via SequenceMatcher
    matcher = difflib.SequenceMatcher(None, lower_text, lower_entity)
    match = matcher.find_longest_match(0, len(lower_text), 0, len(lower_entity))
    if match.size >= len(lower_entity) * 0.75:
        return (match.a, match.a + match.size)

    return None


async def extract_entities(
    chunks: dict[str, TextChunkSchema],
    knowledge_graph_inst: BaseGraphStorage,
    entity_vdb: BaseVectorStorage,
    relationships_vdb: BaseVectorStorage,
    global_config: dict,
    text_chunks_storage: BaseKVStorage = None,
    chunks_vdb: BaseVectorStorage = None,
    progress_callback: Callable[[int, int], None] | None = None,
    check_cancel: Callable[[], bool] | None = None,
) -> BaseGraphStorage | None:
    use_llm_func: callable = global_config["llm_model_func"]
    entity_extract_max_gleaning = global_config["entity_extract_max_gleaning"]

    ordered_chunks = list(chunks.items())

    language = global_config["addon_params"].get("language", PROMPTS["DEFAULT_LANGUAGE"])
    raw_entity_types = global_config["addon_params"].get("entity_types")
    if not raw_entity_types:
        raw_entity_types = PROMPTS["DEFAULT_ENTITY_TYPES"]

    # Parse entity types and descriptions
    entity_types_names = []
    entity_definitions = []

    for et in raw_entity_types:
        if isinstance(et, str):
            entity_types_names.append(et)
        elif isinstance(et, dict):
            name = et.get("name")
            if name:
                entity_types_names.append(name)
                desc = et.get("description")
                if desc:
                    entity_definitions.append(f"- {name}: {desc}")
        # Handle EntityType object if pydantic model is passed directly (unlikely via config dict but possible)
        elif hasattr(et, "name"):
            entity_types_names.append(et.name)
            if hasattr(et, "description") and et.description:
                entity_definitions.append(f"- {et.name}: {et.description}")

    entity_definitions_str = (
        "\n".join(entity_definitions) if entity_definitions else "No additional definitions."
    )

    example_number = global_config["addon_params"].get("example_number", None)
    if example_number and example_number < len(PROMPTS["entity_extraction_examples"]):
        examples = "\n".join(PROMPTS["entity_extraction_examples"][: int(example_number)])
    else:
        examples = "\n".join(PROMPTS["entity_extraction_examples"])

    example_context_base = {
        "tuple_delimiter": PROMPTS["DEFAULT_TUPLE_DELIMITER"],
        "record_delimiter": PROMPTS["DEFAULT_RECORD_DELIMITER"],
        "completion_delimiter": PROMPTS["DEFAULT_COMPLETION_DELIMITER"],
        "entity_types": ",".join(entity_types_names),
        "language": language,
    }

    examples = examples.format(**example_context_base)

    extraction_instructions = global_config["addon_params"].get(
        "extraction_instructions", "No additional instructions."
    )

    entity_extract_prompt = get_prompt("entity_extraction", global_config)
    context_base = {
        "tuple_delimiter": PROMPTS["DEFAULT_TUPLE_DELIMITER"],
        "record_delimiter": PROMPTS["DEFAULT_RECORD_DELIMITER"],
        "completion_delimiter": PROMPTS["DEFAULT_COMPLETION_DELIMITER"],
        "entity_types": ",".join(entity_types_names),
        "entity_definitions": entity_definitions_str,
        "examples": examples,
        "language": language,
        "extraction_instructions": extraction_instructions,
    }

    continue_prompt = get_prompt("entiti_continue_extraction", global_config)

    # --- Context Window Cross-Chunk ---
    # Pre-compute previous chunk tails so each chunk can resolve coreferences
    # (e.g., "O referido especialista" → "Dr. John Smith" from previous chunk).
    # Grouped by document to prevent context bleeding between unrelated docs.
    context_window_chars = global_config.get("context_window_chars", 600)
    prev_chunk_context: dict[str, str] = {}  # chunk_key → tail of previous chunk

    if context_window_chars and context_window_chars > 0:
        from collections import defaultdict as _defaultdict

        doc_groups: dict[str, list[tuple[str, TextChunkSchema]]] = _defaultdict(list)
        for chunk_key, chunk_dp in ordered_chunks:
            doc_id = chunk_dp.get("full_doc_id") or chunk_dp.get("doc_id") or "__unknown__"
            doc_groups[doc_id].append((chunk_key, chunk_dp))

        for doc_chunks in doc_groups.values():
            # Sort by chunk_order_index within each document
            doc_chunks.sort(key=lambda x: int(x[1].get("chunk_order_index") or 0))
            for i in range(1, len(doc_chunks)):
                prev_content = doc_chunks[i - 1][1].get("content", "")
                current_key = doc_chunks[i][0]
                # Store the tail of the previous chunk
                tail = (
                    prev_content[-context_window_chars:]
                    if len(prev_content) > context_window_chars
                    else prev_content
                )
                prev_chunk_context[current_key] = tail

        if prev_chunk_context:
            logger.info(
                f"🔗 Context window cross-chunk: {len(prev_chunk_context)} chunks "
                f"will receive {context_window_chars} chars of previous context"
            )
    # -----------------------------------------------

    already_processed = 0
    already_entities = 0
    already_relations = 0

    async def _process_single_content(chunk_key_dp: tuple[str, TextChunkSchema]):
        if check_cancel and check_cancel():
            raise asyncio.CancelledError("Document was deleted. Ghost LLM requests aborted.")

        nonlocal already_processed, already_entities, already_relations
        chunk_key = chunk_key_dp[0]
        chunk_dp = chunk_key_dp[1]
        content = chunk_dp["content"]
        # print(
        #     f"DEBUG_EXTRACT: chunk_key={chunk_key}, keys={list(chunk_dp.keys())}, full_doc_id={chunk_dp.get('full_doc_id')}, doc_id={chunk_dp.get('doc_id')}"
        # )

        current_context = context_base.copy()

        # Inject previous chunk tail for coreference resolution
        prev_tail = prev_chunk_context.get(chunk_key)
        if prev_tail:
            current_context["input_text"] = (
                f"[Previous context (DO NOT extract entities from this excerpt, use it only to resolve references)]: ...{prev_tail}\n\n"
                f"---CURRENT TEXT (extract entities ONLY from the excerpt below)---\n{content}"
            )
        else:
            current_context["input_text"] = content

        hint_prompt = entity_extract_prompt.format(**current_context)

        final_result = await use_llm_func(hint_prompt)
        if not final_result:
            logger.warning(f"LLM returned empty/None for chunk {chunk_key}. Skipping extraction.")
            return {}, {}
        history = pack_user_ass_to_openai_messages(hint_prompt, final_result)
        # Smart gleaning: skip for short chunks where first pass captures everything
        gleaning_min_tokens = global_config.get("gleaning_min_tokens", 800)
        content_tokens = len(encode_string_by_tiktoken(content))
        if entity_extract_max_gleaning > 0 and content_tokens >= gleaning_min_tokens:
            glean_result = await use_llm_func(continue_prompt, history_messages=history)
            if glean_result:
                final_result += glean_result

        chunk_meta = chunk_dp.copy()
        # Remove large/irrelevant fields
        chunk_meta.pop("content", None)
        chunk_meta.pop("tokens", None)

        # Remove markdown code blocks (e.g., ```text ... ```)
        final_result = re.sub(
            r"```[a-zA-Z]*\n?(.*?)```", r"\1", final_result, flags=re.DOTALL
        ).strip()

        records = split_string_by_multi_markers(
            final_result,
            [context_base["record_delimiter"], context_base["completion_delimiter"]],
        )

        # Fallback: if Gemini missed the record_delimiter (##) but separated by newlines
        if len(records) == 1 and "\n" in records[0]:
            records = records[0].split("\n")

        maybe_nodes = defaultdict(list)
        maybe_edges = defaultdict(list)
        extracted_topics = []
        extracted_entities = []
        extracted_language = None

        for record in records:
            match = re.search(r"\((.*)\)", record)
            if match is None:
                continue
            record = match.group(1)
            record_attributes = split_string_by_multi_markers(
                record, [context_base["tuple_delimiter"], "</|>", "|>", "<|", '"|"', "|"]
            )

            if_keywords = await _handle_single_keywords_extraction(record_attributes, chunk_key)
            if if_keywords:
                extracted_topics.extend(if_keywords)
                continue

            if_language = await _handle_single_language_extraction(record_attributes, chunk_key)
            if if_language:
                extracted_language = if_language
                continue

            if_entities = await _handle_single_entity_extraction(
                record_attributes, chunk_key, allowed_entity_types=entity_types_names
            )
            if if_entities is not None:
                if_entities["filename"] = chunk_meta.get("filename", "UNKNOWN")
                if_entities["source_chunk_id"] = chunk_key

                # --- Source Grounding ---
                alignment = align_entity_to_text(if_entities["entity_name"], content)
                if alignment:
                    if_entities["start_char"] = alignment[0]
                    if_entities["end_char"] = alignment[1]
                # ------------------------

                maybe_nodes[if_entities["entity_name"]].append(if_entities)
                extracted_entities.append(if_entities["entity_name"])
                continue

            if_relation = await _handle_single_relationship_extraction(record_attributes, chunk_key)
            if if_relation is not None:
                if_relation["source_id"] = chunk_key
                if_relation["full_doc_id"] = chunk_meta.get("full_doc_id")
                if_relation["doc_id"] = chunk_meta.get("full_doc_id") or chunk_meta.get("doc_id")
                if_relation["filename"] = chunk_meta.get("filename", "UNKNOWN")
                if_relation["source_chunk_id"] = chunk_key
                edge_type = if_relation.get("type", "RELATED")
                maybe_edges[(if_relation["src_id"], if_relation["tgt_id"], edge_type)].append(
                    if_relation
                )

        # Update chunk_meta with extracted info
        if extracted_topics:
            chunk_meta["topics"] = list(set(chunk_meta.get("topics", []) + extracted_topics))
        if extracted_entities:
            chunk_meta["entities"] = list(set(chunk_meta.get("entities", []) + extracted_entities))
        if extracted_language:
            chunk_meta["language"] = extracted_language

        # Upsert updated chunk metadata back to storage
        chunk_meta_for_storage = chunk_meta.copy()
        chunk_meta_for_storage["content"] = chunk_dp["content"]
        chunk_meta_for_storage["entities_extracted"] = True
        await text_chunks_storage.upsert({chunk_key: chunk_meta_for_storage})

        # We skip updating chunks_vdb metadata here because it would trigger unnecessary
        # re-embeddings of the chunk text. text_chunks_storage already has the metadata.

        # Apply metadata to all extracted items (chunk_meta as base, extracted as override)
        for node_list in maybe_nodes.values():
            for i, node in enumerate(node_list):
                full_node = chunk_meta.copy()
                full_node.update(node)
                node_list[i] = full_node

        for edge_list in maybe_edges.values():
            for i, edge in enumerate(edge_list):
                full_edge = chunk_meta.copy()
                full_edge.update(edge)
                edge_list[i] = full_edge

        already_processed += 1
        already_entities += len(maybe_nodes)
        already_relations += len(maybe_edges)
        # now_ticks = PROMPTS["process_tickers"][
        #     already_processed % len(PROMPTS["process_tickers"])
        # ]
        # print(
        #     f"{now_ticks} Processed {already_processed} chunks, {already_entities} entities(duplicated), {already_relations} relations(duplicated)\r",
        #     end="",
        #     flush=True,
        # )
        return dict(maybe_nodes), dict(maybe_edges)

    results = []
    completed_chunks = 0
    total_chunks = len(ordered_chunks)

    chunk_tasks = [asyncio.create_task(_process_single_content(c)) for c in ordered_chunks]
    try:
        for result in tqdm_async(
            asyncio.as_completed(chunk_tasks),
            total=total_chunks,
            desc="Extracting entities from chunks",
            unit="chunk",
        ):
            results.append(await result)
            completed_chunks += 1
            if progress_callback:
                progress_callback(completed_chunks, total_chunks)
    except BaseException:
        for t in chunk_tasks:
            if not t.done():
                t.cancel()
        raise

    maybe_nodes = defaultdict(list)
    maybe_edges = defaultdict(list)
    for m_nodes, m_edges in results:
        for k, v in m_nodes.items():
            maybe_nodes[k].extend(v)
        for k, v in m_edges.items():
            maybe_edges[k].extend(v)

    # --- Topological Filter: Remove isolated nodes ---
    connected_node_names = set()
    for edge_key, _edges_data in maybe_edges.items():
        src_id, tgt_id, edge_type = edge_key
        connected_node_names.add(src_id)
        connected_node_names.add(tgt_id)

    original_node_count = len(maybe_nodes)
    maybe_nodes = {k: v for k, v in maybe_nodes.items() if k in connected_node_names}
    logger.info(
        f"Topological filter removed {original_node_count - len(maybe_nodes)} isolated nodes."
    )
    # -----------------------------------------------

    # --- Canonical Name Resolution: Prevent duplicate entities ---
    # Build a map: normalized_key → canonical entity name
    # Existing entities in the graph take priority over new ones
    canonical_map = {}  # normalized_key → canonical entity name

    # PHASE 1: Load existing graph entities as the authoritative canonical names
    try:
        existing_node_ids = await knowledge_graph_inst.nodes()
        for node_id in existing_node_ids:
            norm_key = get_normalized_key(node_id.strip('"'))
            if norm_key not in canonical_map:
                canonical_map[norm_key] = node_id
    except Exception as e:
        logger.warning(f"Could not load existing nodes for canonical resolution: {e}")

    # Register new batch entities (first occurrence wins if no existing match)
    for entity_name in list(maybe_nodes.keys()):
        norm_key = get_normalized_key(entity_name.strip('"'))
        if norm_key not in canonical_map:
            canonical_map[norm_key] = entity_name

    # PHASE 1.5: Acronym extraction — build bidirectional acronym map
    # Detects patterns like "LONG ENTITY NAME - ABC", "LONG ENTITY NAME (ABC)"
    # and creates deterministic mappings so standalone acronyms resolve.
    acronym_pattern = re.compile(
        r"^(.{15,})\s*[\-–—]\s*([A-Z]{2,10})\s*$"  # noqa: RUF001 - en dash is matched on purpose
        r"|^(.{15,})\s*\(([A-Z]{2,10})\)\s*$"  # "LONG NAME (ACRONYM)"
        r"|^([A-Z]{2,10})\s*[\-–—]\s*(.{15,})$"  # noqa: RUF001 - en dash is matched on purpose
    )
    for entity_name in list(maybe_nodes.keys()):
        m = acronym_pattern.match(entity_name.strip('"'))
        if m:
            groups = m.groups()
            # Find which pair matched
            if groups[0] and groups[1]:
                _long_name, acronym = groups[0].strip(), groups[1].strip()
            elif groups[2] and groups[3]:
                _long_name, acronym = groups[2].strip(), groups[3].strip()
            elif groups[4] and groups[5]:
                acronym, _long_name = groups[4].strip(), groups[5].strip()
            else:
                continue

            # If the standalone acronym exists in the batch, map it to the long name
            if acronym in maybe_nodes and acronym != entity_name:
                acronym_norm = get_normalized_key(acronym)
                if acronym_norm not in canonical_map or canonical_map[acronym_norm] == acronym:
                    # Prefer the long name (entity_name with acronym stripped)
                    canonical_map[acronym_norm] = entity_name
                    logger.info(f"🏷️ Acronym map: '{acronym}' → '{entity_name}'")

    # PHASE 2: Embedding similarity for unresolved entities
    # Uses name-only embeddings (no description) to avoid asymmetry with stored VDB vectors.
    # Two sub-phases: intra-batch NxN comparison + VDB lookup against existing graph.
    vdb_reconciliation_threshold = global_config.get("vdb_reconciliation_threshold", 0.90)
    if entity_vdb is not None:
        unresolved_names = []
        unresolved_types = []
        for entity_name in maybe_nodes:
            norm_key = get_normalized_key(entity_name.strip('"'))
            canonical = canonical_map.get(norm_key)
            # Only check entities that resolved to themselves (no existing match)
            if canonical == entity_name:
                unresolved_names.append(entity_name)
                unresolved_types.append(maybe_nodes[entity_name][0].get("entity_type", "UNKNOWN"))

        if unresolved_names:
            try:
                # Embed ONLY the entity name — no description contamination.
                # Description text varies wildly between chunks and diverges from
                # the summarized description stored in the VDB, causing false negatives.
                texts_to_embed = [name.strip('"') for name in unresolved_names]
                embeddings = await entity_vdb.embedding_func(texts_to_embed)

                import numpy as np

                from pathyderm.lib.utils import cosine_similarity

                def _adaptive_threshold(name_a: str, name_b: str, base: float) -> float:
                    """Shorter names need higher threshold to avoid false positives."""
                    min_len = min(len(name_a), len(name_b))
                    if min_len <= 8:  # acronyms / very short
                        return max(base, 0.96)
                    elif min_len <= 15:  # short names
                        return max(base, 0.93)
                    else:  # long names — use base
                        return base

                # Sub-phase 2a: Intra-batch pairwise comparison
                # Only compare entities of the same type to prevent cross-type merges.
                intra_batch_map = {}
                intra_merge_count = 0
                for i in range(len(unresolved_names)):
                    if i in intra_batch_map:
                        continue
                    for j in range(i + 1, len(unresolved_names)):
                        if j in intra_batch_map:
                            continue
                        # Entity type blocking: never merge different types
                        if unresolved_types[i] != unresolved_types[j]:
                            continue

                        emb_i = (
                            np.array(embeddings[i])
                            if not hasattr(embeddings[i], "tolist")
                            else embeddings[i]
                        )
                        emb_j = (
                            np.array(embeddings[j])
                            if not hasattr(embeddings[j], "tolist")
                            else embeddings[j]
                        )
                        sim = cosine_similarity(emb_i, emb_j)

                        threshold = _adaptive_threshold(
                            unresolved_names[i], unresolved_names[j], vdb_reconciliation_threshold
                        )
                        if sim >= threshold:
                            name_i = unresolved_names[i]
                            name_j = unresolved_names[j]
                            # Keep the longer (more specific) name as canonical
                            if len(name_i) >= len(name_j):
                                intra_batch_map[j] = i
                                canonical_map[get_normalized_key(name_j.strip('"'))] = name_i
                                logger.info(
                                    f"🔍 Intra-batch merge: '{name_j}' → '{name_i}' (score: {sim:.3f}, thr: {threshold:.2f})"
                                )
                            else:
                                intra_batch_map[i] = j
                                canonical_map[get_normalized_key(name_i.strip('"'))] = name_j
                                logger.info(
                                    f"🔍 Intra-batch merge: '{name_i}' → '{name_j}' (score: {sim:.3f}, thr: {threshold:.2f})"
                                )
                            intra_merge_count += 1

                if intra_merge_count > 0:
                    logger.info(f"✅ Intra-batch merged {intra_merge_count} entity pairs.")

                # Sub-phase 2b: VDB lookup against existing graph entities
                vdb_match_count = 0
                for i, (name, emb) in enumerate(zip(unresolved_names, embeddings, strict=False)):
                    if i in intra_batch_map:
                        continue  # Already merged intra-batch

                    emb_list = emb.tolist() if hasattr(emb, "tolist") else emb
                    entity_type = unresolved_types[i]
                    # Filter by entity_type to prevent cross-type merges
                    filter_meta = {}
                    if entity_type and entity_type not in {"UNKNOWN", "OUTROS"}:
                        filter_meta["entity_type"] = entity_type

                    results = await entity_vdb.query_similar_with_filter(
                        emb_list,
                        filter_meta=filter_meta,
                        top_k=1,
                        min_score=vdb_reconciliation_threshold,
                    )
                    if results:
                        candidate = results[0]
                        candidate_name = candidate.get("entity_name", "")
                        # Don't match to itself
                        if candidate_name and candidate_name != name:
                            norm_key = get_normalized_key(name.strip('"'))
                            canonical_map[norm_key] = candidate_name
                            vdb_match_count += 1
                            logger.info(
                                f"🔍 VDB reconciliation: '{name}' → "
                                f"'{candidate_name}' "
                                f"(score: {candidate['score']:.3f})"
                            )

                if vdb_match_count > 0:
                    logger.info(
                        f"✅ VDB reconciliation resolved {vdb_match_count} "
                        f"entities via embedding similarity "
                        f"(threshold: {vdb_reconciliation_threshold})"
                    )
            except Exception as e:
                logger.warning(f"⚠️ VDB reconciliation failed (non-fatal): {e}")

    # Helper: resolve transitive canonical chain
    def _resolve_transitive(name: str) -> str:
        norm_key = get_normalized_key(name.strip('"'))
        canonical = canonical_map.get(norm_key, name)
        visited = {canonical}
        while True:
            next_norm = get_normalized_key(canonical.strip('"'))
            next_canonical = canonical_map.get(next_norm, canonical)
            if next_canonical == canonical or next_canonical in visited:
                break
            canonical = next_canonical
            visited.add(canonical)
        return canonical

    # PHASE 3: Remap — redirect duplicate entity names to their canonical name
    remapped_nodes = defaultdict(list)
    remap_count = 0
    for entity_name, data_list in maybe_nodes.items():
        canonical = _resolve_transitive(entity_name)
        if canonical != entity_name:
            remap_count += 1
            logger.info(f"🔄 Resolved duplicate: '{entity_name}' → '{canonical}'")
        remapped_nodes[canonical].extend(data_list)
    maybe_nodes = dict(remapped_nodes)

    # Remap edge source/target IDs to canonical names (with transitivity)
    remapped_edges = defaultdict(list)
    for (src_id, tgt_id, edge_type), data_list in maybe_edges.items():
        canonical_src = _resolve_transitive(src_id)
        canonical_tgt = _resolve_transitive(tgt_id)
        remapped_edges[(canonical_src, canonical_tgt, edge_type)].extend(data_list)
    maybe_edges = dict(remapped_edges)

    if remap_count > 0:
        logger.info(f"✅ Canonical resolution merged {remap_count} duplicate entity names.")
    # -----------------------------------------------

    logger.info("Inserting entities and relationships into storage...")
    all_entities_data = []
    all_relationships_data = []

    # Run entity and relationship insertion in PARALLEL
    async def _insert_entities():
        results = []
        for result in tqdm_async(
            asyncio.as_completed(
                [
                    _merge_nodes_then_upsert(k, v, knowledge_graph_inst, global_config)
                    for k, v in maybe_nodes.items()
                ]
            ),
            total=len(maybe_nodes),
            desc="Inserting entities",
            unit="entity",
        ):
            results.append(await result)
        return results

    async def _insert_relationships():
        edge_results = []
        auto_stubs = []
        for result in tqdm_async(
            asyncio.as_completed(
                [
                    _merge_edges_then_upsert(k[0], k[1], v, knowledge_graph_inst, global_config)
                    for k, v in maybe_edges.items()
                ]
            ),
            total=len(maybe_edges),
            desc="Inserting relationships",
            unit="relationship",
        ):
            merged = await result
            if merged is None:
                continue
            edge_data, stubs = merged
            edge_results.append(edge_data)
            auto_stubs.extend(stubs)
        return edge_results, auto_stubs

    entity_results, (rel_results, auto_stubs) = await asyncio.gather(
        _insert_entities(),
        _insert_relationships(),
    )
    all_relationships_data = rel_results

    # Merge stubs created inside _merge_edges_then_upsert into the entity
    # embedding pipeline. Real entities (extracted directly by the LLM) win
    # over stubs when names collide — the stub only fills in the gap.
    existing_entity_names = {e["entity_name"] for e in entity_results}
    unique_stubs = [s for s in auto_stubs if s["entity_name"] not in existing_entity_names]
    all_entities_data = entity_results + unique_stubs
    if unique_stubs:
        logger.info(f"Including {len(unique_stubs)} auto-created node stub(s) in entity embeddings")

    if not len(all_entities_data) and not len(all_relationships_data):
        logger.warning(
            "Didn't extract any entities and relationships, maybe your LLM is not working"
        )
        return None

    if not len(all_entities_data):
        logger.warning("Didn't extract any entities")
    if not len(all_relationships_data):
        logger.warning("Didn't extract any relationships")

    # Upsert entity and relationship VDB embeddings in PARALLEL
    vdb_tasks = []
    if entity_vdb is not None:
        data_for_vdb = {
            compute_content_hash(dp["entity_name"], prefix="ent-"): {
                "content": dp["entity_name"] + " " + (dp.get("description") or ""),
                "entity_name": dp["entity_name"],
                "entity_type": dp.get("entity_type", "UNKNOWN"),
                "doc_id": dp.get("doc_id") or dp.get("full_doc_id"),
                "page_number": dp.get("page_number", []),
                "topics": dp.get("topics", []),
                "entities": dp.get("entities", []),
                "chunk_ids": dp.get("chunk_ids", []),
                "language": dp.get("language", PROMPTS["DEFAULT_LANGUAGE"]),
                "document_type": dp.get("document_type", "unknown"),
                "chunk_type": dp.get("chunk_type", "entity"),
                "evidence_type": dp.get("evidence_type", "inferred"),
                "confidence": dp.get("confidence", 1.0),
                "ingestion": dp.get("ingestion", {}),
            }
            for dp in all_entities_data
        }
        vdb_tasks.append(entity_vdb.upsert(data_for_vdb))

    if relationships_vdb is not None:
        data_for_vdb = {
            compute_content_hash(dp["src_id"] + dp["tgt_id"] + dp.get("type", ""), prefix="rel-"): {
                "src_id": dp["src_id"],
                "tgt_id": dp["tgt_id"],
                "type": dp.get("type", "RELATED"),
                "doc_id": dp.get("doc_id") or dp.get("full_doc_id"),
                "page_number": dp.get("page_number", []),
                "content": dp["keywords"]
                + " "
                + dp["src_id"]
                + " "
                + dp["tgt_id"]
                + " "
                + dp["description"],
                "topics": dp.get("topics", []),
                "entities": dp.get("entities", []),
                "language": dp.get("language", PROMPTS["DEFAULT_LANGUAGE"]),
                "document_type": dp.get("document_type", "unknown"),
                "chunk_type": dp.get("chunk_type", "relationship"),
                "evidence_type": dp.get("evidence_type", "inferred"),
                "confidence": dp.get("confidence", 1.0),
                "chunk_ids": dp.get("chunk_ids", []),
                "ingestion": dp.get("ingestion", {}),
            }
            for dp in all_relationships_data
        }
        vdb_tasks.append(relationships_vdb.upsert(data_for_vdb))

    if vdb_tasks:
        await asyncio.gather(*vdb_tasks)

    knowledge_graph_inst._extracted_entities_count = len(all_entities_data)
    knowledge_graph_inst._extracted_relations_count = len(all_relationships_data)

    return knowledge_graph_inst
