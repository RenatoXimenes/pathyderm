import asyncio
import json
from collections import defaultdict

from pathyderm.lib.prompts import get_prompt
from pathyderm.lib.utils import compute_mdhash_id, logger


async def run_deterministic_deduplication(pipeline):
    """
    Runs deterministic deduplication based on normalization and dictionary validation.
    Returns a list of proposals: [{"source": id, "target": id, "reason": str, "score": 1.0}]
    """
    logger.info("Starting Deterministic Entity Resolution...")

    if hasattr(pipeline.graph_storage, "_load_graph"):
        pipeline.graph_storage._load_graph()

    if hasattr(pipeline.graph_storage, "_graph"):
        all_nodes = list(pipeline.graph_storage._graph.nodes(data=True))
    else:
        # Fetch all nodes and their data for PostgresGraphStorage
        all_node_ids = await pipeline.graph_storage.nodes()
        if all_node_ids:
            # Fetch data in chunks to avoid overwhelming memory if graph is huge
            all_data = await pipeline.graph_storage.get_nodes(all_node_ids)
            all_nodes = [
                (nid, data or {}) for nid, data in zip(all_node_ids, all_data, strict=False)
            ]
        else:
            all_nodes = []

    logger.info(f"Checking {len(all_nodes)} nodes for deterministic matches...")

    normalized_groups = defaultdict(list)
    for nid, _data in all_nodes:
        clean_id = nid.strip('"')
        norm_key = pipeline._normalize_key(clean_id)
        normalized_groups[norm_key].append((clean_id, nid))

    proposals = []
    for norm_key, candidates in normalized_groups.items():
        if len(candidates) < 2:
            continue

        words_seen = {name for name, _ in candidates}
        if len(words_seen) > 1:
            if pipeline.spell:
                valid_words = [word for word in words_seen if pipeline.spell.known([word.lower()])]
            else:
                valid_words = []

            if len(valid_words) >= 2:
                accent_groups = defaultdict(list)
                for name, full_id in candidates:
                    accent_key = name.lower()
                    accent_groups[accent_key].append((name, full_id))

                if len(accent_groups) > 1:
                    valid_accent_keys = []
                    if pipeline.spell:
                        for acc_key in accent_groups:
                            if pipeline.spell.known([acc_key]):
                                valid_accent_keys.append(acc_key)

                    if len(valid_accent_keys) >= 2:
                        logger.info(
                            f"Skipping merge for {norm_key}: Found distinct valid words {valid_accent_keys}"
                        )
                        for acc_key, sub_candidates in accent_groups.items():
                            if len(sub_candidates) <= 1:
                                continue
                            target = pipeline._pick_best_candidate(sub_candidates)
                            for _, full_id in sub_candidates:
                                if full_id == target:
                                    continue
                                proposals.append(
                                    {
                                        "source": full_id,
                                        "target": target,
                                        "reason": f"Deterministic (Accent Group: {acc_key})",
                                        "score": 1.0,
                                    }
                                )
                        continue

        target = pipeline._pick_best_candidate(candidates)
        for _, full_id in candidates:
            if full_id == target:
                continue
            proposals.append(
                {
                    "source": full_id,
                    "target": target,
                    "reason": f"Deterministic (Normalized: {norm_key})",
                    "score": 1.0,
                }
            )

    logger.info(f"Found {len(proposals)} deterministic proposals.")
    return proposals


async def analyze_deduplication(
    pipeline, threshold: float = 0.9, batch_size: int = 20, mode: str = "hybrid"
):
    """
    Analyzes the graph for potential duplicates.
    Modes: "deterministic", "ai", "hybrid".
    Returns a list of proposals: [{"source": id, "target": id, "reason": str, "score": float}]
    """
    import time

    t_start = time.monotonic()
    logger.info(f"Starting Entity Resolution Analysis (Mode: {mode})...")

    proposals = []

    if mode in ["deterministic", "hybrid"]:
        det_proposals = await run_deterministic_deduplication(pipeline)
        logger.info(f"Deterministic analysis found {len(det_proposals)} proposals.")
        proposals.extend(det_proposals)

    if mode not in ["ai", "hybrid"]:
        elapsed = time.monotonic() - t_start
        logger.info(f"Entity Resolution completed in {elapsed:.1f}s ({len(proposals)} proposals)")
        return proposals

    # --- AI/Hybrid Mode: Semantic similarity ---

    if hasattr(pipeline.graph_storage, "_load_graph"):
        pipeline.graph_storage._load_graph()

    if hasattr(pipeline.graph_storage, "_graph"):
        all_nodes = list(pipeline.graph_storage._graph.nodes(data=True))
    else:
        all_node_ids = await pipeline.graph_storage.nodes()
        if all_node_ids:
            all_data = await pipeline.graph_storage.get_nodes(all_node_ids)
            all_nodes = [
                (nid, data or {}) for nid, data in zip(all_node_ids, all_data, strict=False)
            ]
        else:
            all_nodes = []
    logger.info(f"Found {len(all_nodes)} nodes to check.")

    # Group nodes by entity_type (only compare within same type)
    nodes_by_type = defaultdict(list)
    for nid, data in all_nodes:
        etype = data.get("entity_type", "UNKNOWN")
        nodes_by_type[etype].append((nid, data))

    # Filter out structured data types (dates, CPFs, etc.)
    filtered_node_ids_by_type = {}
    node_data_map = {}
    for etype, nodes in nodes_by_type.items():
        if etype == "UNKNOWN" or len(nodes) < 2:
            continue
        filtered_ids = []
        for nid, data in nodes:
            norm_key = pipeline._normalize_key(nid.strip('"'))
            if norm_key.startswith(("DATE:", "CPF:", "RG:", "PHONE:")):
                continue
            filtered_ids.append(nid)
            node_data_map[nid] = data
        if len(filtered_ids) >= 2:
            filtered_node_ids_by_type[etype] = filtered_ids

    total_filtered = sum(len(ids) for ids in filtered_node_ids_by_type.values())
    logger.info(
        f"After filtering: {total_filtered} nodes across {len(filtered_node_ids_by_type)} entity types"
    )

    sim_candidates = []
    seen_pairs = set()

    # Exclude pairs already proposed by deterministic dedup
    det_pairs = set()
    for p in proposals:
        det_pairs.add(tuple(sorted((p["source"].strip('"'), p["target"].strip('"')))))

    t_sim_start = time.monotonic()

    for etype, node_ids in filtered_node_ids_by_type.items():
        logger.info(f"Similarity search for type '{etype}' ({len(node_ids)} nodes)...")

        # Lightweight check: which nodes already have embeddings in DB?
        has_query_by_node_id = hasattr(pipeline.entities_vdb, "query_by_node_id")
        has_check_keys = hasattr(pipeline.entities_vdb, "check_existing_keys")

        if has_check_keys:
            existing_keys = await pipeline.entities_vdb.check_existing_keys(node_ids)
        else:
            existing_keys = set()
        logger.info(f"  {len(existing_keys)}/{len(node_ids)} already have embeddings")

        # Generate missing embeddings and upsert to DB
        missing_nids = [nid for nid in node_ids if nid not in existing_keys]
        newly_embedded_nids = set()
        if missing_nids:
            logger.info(f"  Generating {len(missing_nids)} missing embeddings...")
            batch_embed_size = 500
            for bi in range(0, len(missing_nids), batch_embed_size):
                batch = missing_nids[bi : bi + batch_embed_size]
                texts = []
                for nid in batch:
                    data = node_data_map.get(nid, {})
                    texts.append(data.get("entity_name", nid) + " " + data.get("description", ""))
                try:
                    new_embs = await pipeline.kg.embedding_func(texts)
                    upsert_data = {}
                    for nid, _emb in zip(batch, new_embs, strict=False):
                        data = node_data_map.get(nid, {})
                        upsert_data[compute_mdhash_id(nid, prefix="ent-")] = {
                            "content": data.get("entity_name", nid)
                            + " "
                            + data.get("description", ""),
                            "entity_name": nid,
                            "entity_type": data.get("entity_type", "UNKNOWN"),
                            "description": data.get("description", ""),
                        }
                        newly_embedded_nids.add(nid)
                    await pipeline.entities_vdb.upsert(upsert_data)
                except Exception as e:
                    logger.error(f"  Embedding generation failed: {e}")

        # Build similarity queries — use query_by_node_id (SQL-only, no vector transfer)
        all_searchable = [
            nid for nid in node_ids if nid in existing_keys or nid in newly_embedded_nids
        ]
        queries = []
        for nid in all_searchable:
            if has_query_by_node_id:
                queries.append(
                    (
                        nid,
                        pipeline.entities_vdb.query_by_node_id(
                            nid,
                            top_k=5,
                            min_score=threshold,
                        ),
                    )
                )
            else:
                # Fallback: query_similar_with_filter needs the embedding vector
                # This path should rarely be hit now
                queries.append(
                    (
                        nid,
                        pipeline.entities_vdb.query_similar_with_filter(
                            [],
                            filter_meta={},
                            top_k=5,
                            min_score=threshold,
                        ),
                    )
                )

        # Execute in controlled batches
        QUERY_BATCH = 50
        for qi in range(0, len(queries), QUERY_BATCH):
            batch_queries = queries[qi : qi + QUERY_BATCH]
            results = await asyncio.gather(*[coro for _, coro in batch_queries])

            for (nid, _), similar_items in zip(batch_queries, results, strict=False):
                curr_id = nid.strip('"')
                for item in similar_items:
                    cand_id = (
                        item.get("entity_name")
                        or item.get("meta", {}).get("entity_name")
                        or item.get("id")
                    )
                    if not cand_id:
                        continue
                    cand_id = cand_id.strip('"')
                    if cand_id == curr_id:
                        continue

                    import re

                    nums1 = set(re.findall(r"\b\d+(?:[.,]\d+)?\b", curr_id))
                    nums2 = set(re.findall(r"\b\d+(?:[.,]\d+)?\b", cand_id))
                    if nums1 and nums2 and not (nums1 & nums2):
                        continue

                    pair_key = tuple(sorted((curr_id, cand_id)))
                    if pair_key in seen_pairs or pair_key in det_pairs:
                        continue
                    seen_pairs.add(pair_key)

                    cand_meta = item.get("meta") or {}
                    cand_desc = cand_meta.get("description", "")
                    curr_data = node_data_map.get(nid, {})
                    sim_candidates.append(
                        {
                            "pair_id": f"{pair_key[0]}|{pair_key[1]}",
                            "a": {"id": pair_key[0], "desc": curr_data.get("description", "")},
                            "b": {"id": pair_key[1], "desc": cand_desc},
                        }
                    )

        logger.info(
            f"  Found {len(sim_candidates)} candidates for '{etype}' ({time.monotonic() - t_sim_start:.1f}s)"
        )

    logger.info(
        f"Similarity search completed: {len(sim_candidates)} candidate pairs "
        f"({time.monotonic() - t_sim_start:.1f}s)"
    )

    # LLM verification of similarity candidates
    if sim_candidates:
        t_llm_start = time.monotonic()
        sem = asyncio.Semaphore(5)

        async def _evaluate_batch(batch_pairs):
            async with sem:
                pairs_str = json.dumps(
                    [{"pair_id": c["pair_id"], "A": c["a"], "B": c["b"]} for c in batch_pairs],
                    indent=2,
                    ensure_ascii=False,
                )
                _gc = {"system_prompts": getattr(pipeline, "system_prompts", {}) or {}}
                prompt = get_prompt("entity_resolution_check", _gc).replace("{pairs}", pairs_str)
                try:
                    for attempt in range(3):
                        try:
                            response = await pipeline.llm_func(prompt)
                            start = response.find("[")
                            end = response.rfind("]") + 1
                            json_str = response[start:end]
                            return json.loads(json_str)
                        except Exception as e:
                            if attempt == 2:
                                logger.error(f"Failed to parse LLM response after 3 attempts: {e}")
                                return []
                            await asyncio.sleep(2)
                except Exception as e:
                    logger.error(f"Unexpected error in LLM evaluation: {e}")
                    return []

        tasks = []
        for i in range(0, len(sim_candidates), batch_size):
            batch = sim_candidates[i : i + batch_size]
            tasks.append(_evaluate_batch(batch))

        results = await asyncio.gather(*tasks)
        for matches in results:
            for match_id in matches:
                parts = match_id.split("|")
                if len(parts) != 2:
                    continue

                p1, p2 = parts[0], parts[1]
                if len(p1) > len(p2):
                    target, source = p1, p2
                else:
                    target, source = p2, p1

                proposals.append(
                    {
                        "source": source,
                        "target": target,
                        "reason": "AI Similarity + LLM Verification",
                        "score": threshold,
                    }
                )

        logger.info(f"LLM verification completed ({time.monotonic() - t_llm_start:.1f}s)")

    elapsed = time.monotonic() - t_start
    logger.info(f"Entity Resolution completed in {elapsed:.1f}s ({len(proposals)} total proposals)")
    return proposals
