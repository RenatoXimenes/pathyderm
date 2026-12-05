# Adapted from BUPT-GAMMA/PathRAG (MIT License).
# See THIRD_PARTY_NOTICES.md for the upstream copyright and permission notice.
import asyncio
import itertools

from pathyderm.lib.base import (
    BaseGraphStorage,
    BaseKVStorage,
    BaseVectorStorage,
    QueryParam,
    TextChunkSchema,
)
from pathyderm.lib.prompts import GRAPH_FIELD_SEP
from pathyderm.lib.utils import (
    list_of_list_to_csv,
    logger,
    split_string_by_multi_markers,
    truncate_list_by_token_size,
)


async def _get_node_data(
    query,
    knowledge_graph_inst: BaseGraphStorage,
    entities_vdb: BaseVectorStorage,
    text_chunks_db: BaseKVStorage[TextChunkSchema],
    query_param: QueryParam,
    full_docs_db: BaseKVStorage = None,
    original_query: str = "",
    global_config: dict | None = None,
):
    # PRIMARY: full natural-language query.
    # Modern embedding models (Qwen3-Embedding-*, BGE-M3, e5-large-v2, etc.)
    # were trained for retrieval with query = natural-language question
    # (NQ, MS MARCO, HotpotQA). The instruction prefix `Instruct: Given a user
    # question...` applied in vector.py reinforces this contract.
    # Bag-of-words keywords were great for text-embedding-ada-002 (original
    # PathRAG) but lose intent/syntax with current models.
    primary_search = original_query or query
    results = await entities_vdb.query(
        primary_search, top_k=query_param.top_k, document_ids=query_param.document_ids
    )

    # SECONDARY (dual-channel): keywords extracted as augmentation.
    # Covers cases where the LLM keyword extractor surfaced important terms
    # that the original question left implicit.
    if query and query != primary_search:
        secondary_top_k = max(3, query_param.top_k // 2)
        secondary_results = await entities_vdb.query(
            query, top_k=secondary_top_k, document_ids=query_param.document_ids
        )
        if secondary_results:
            seen_entities = {r["entity_name"] for r in results}
            added = 0
            for r in secondary_results:
                if r["entity_name"] not in seen_entities:
                    results.append(r)
                    seen_entities.add(r["entity_name"])
                    added += 1
            if added:
                logger.info(
                    f"Dual-channel entity search: +{added} entities from keyword augmentation"
                )

    if not len(results):
        return "", "", "", []

    node_datas = await knowledge_graph_inst.get_nodes([r["entity_name"] for r in results])
    if not all(n is not None for n in node_datas):
        logger.warning("Some nodes are missing, maybe the storage is damaged")

    node_degrees = await asyncio.gather(
        *[knowledge_graph_inst.node_degree(r["entity_name"]) for r in results]
    )
    node_datas = [
        {**n, "entity_name": k["entity_name"], "rank": d}
        for k, n, d in zip(results, node_datas, node_degrees, strict=False)
        if n is not None
    ]

    # Rerank of seed entities (opt-in, uses the unified reranker).
    # Fixes upstream noise: entities_vdb ranks by bi-encoder cosine, which
    # is imprecise. The rerank reorders the seeds before the DFS.
    #
    # Toggle: addon_params.rerank_entity_seeds (default False, opt-in).
    # Model: addon_params.cross_encoder_model = unified reranker_model
    # (same as the main reranker model, kind=local or api).
    _addon = (global_config or {}).get("addon_params", {}) or {}
    _rerank_seeds_enabled = bool(_addon.get("rerank_entity_seeds", False))
    _ce_model = _addon.get("cross_encoder_model")
    _rerank_query = original_query or query
    if _rerank_seeds_enabled and _ce_model and _rerank_query and len(node_datas) > 1:
        try:
            from pathyderm.retrieval.unified_scorer import (
                resolve_reranker_params,
                score_pairs_unified,
            )

            _n_before = len(node_datas)
            texts = [
                " | ".join(
                    filter(
                        None,
                        [
                            n.get("entity_name", ""),
                            n.get("entity_type", ""),
                            n.get("description", ""),
                        ],
                    )
                )
                for n in node_datas
            ]
            _rk_params = resolve_reranker_params(_addon)
            scores = await score_pairs_unified(
                query=_rerank_query,
                texts=texts,
                **_rk_params,
            )
            if scores and len(scores) == len(node_datas):
                scored = sorted(
                    zip(node_datas, scores, strict=False), key=lambda x: x[1], reverse=True
                )
                _cap = max(1, query_param.top_k)
                reranked = [n for n, _ in scored[:_cap]]
                _top_log = ", ".join(f"{n['entity_name'][:20]}={s:.3f}" for n, s in scored[:3])
                logger.info(
                    f"[EntitySeedRerank] ACTIVE via {_ce_model}: "
                    f"{_n_before} candidates → top-{len(reranked)}. Top-3: {_top_log}"
                )
                node_datas = reranked
            else:
                logger.info(
                    f"[EntitySeedRerank] {_ce_model} returned invalid scores — "
                    f"keeping original order."
                )
        except Exception as e:
            logger.error(
                f"[EntitySeedRerank] failed ({_ce_model}) — keeping original bi-encoder order: {e}"
            )
    elif _rerank_seeds_enabled and not _ce_model:
        logger.info(
            "[EntitySeedRerank] Toggle ON but cross_encoder_model not configured "
            "— rerank SKIPPED (audit: no hidden fallback)."
        )
    else:
        logger.debug(
            f"[EntitySeedRerank] Off (toggle={_rerank_seeds_enabled}, "
            f"model={'set' if _ce_model else 'unset'}, candidates={len(node_datas)})"
        )

    use_text_units = await _find_most_related_text_unit_from_entities(
        node_datas,
        query_param,
        text_chunks_db,
        knowledge_graph_inst,
        query_text=original_query or query,
        global_config=global_config,
    )

    use_relations = await _find_most_related_edges_from_entities3(
        node_datas,
        query_param,
        knowledge_graph_inst,
        query_text=original_query or query,
        global_config=global_config,
    )

    logger.info(
        f"Local query uses {len(node_datas)} entites, {len(use_relations)} relations, {len(use_text_units)} text units"
    )

    entites_section_list = [["id", "entity", "type", "description", "rank"]]
    for i, n in enumerate(node_datas):
        entites_section_list.append(
            [
                i,
                n["entity_name"],
                n.get("entity_type", "DESCONHECIDO"),
                n.get("description", "DESCONHECIDO"),
                n["rank"],
            ]
        )
    entities_context = list_of_list_to_csv(entites_section_list)

    relations_section_list = [["id", "context"]]
    for i, e in enumerate(use_relations):
        relations_section_list.append([i, e])
    relations_context = list_of_list_to_csv(relations_section_list)

    text_units_section_list = [["id", "source", "page", "content"]]
    for i, t in enumerate(use_text_units):
        content = t["content"]
        source = "Unknown"
        page = t.get("page_number", "")
        if full_docs_db and "full_doc_id" in t:
            doc_data = await full_docs_db.get_by_id(t["full_doc_id"])
            if doc_data and "filename" in doc_data:
                source = doc_data["filename"]

        # Ensure filename is baked into the text unit item for the API to pick up
        if source and source != "Unknown":
            t["filename"] = source
            t["source_filename"] = source

        text_units_section_list.append([i, source, page, content])
    text_units_context = list_of_list_to_csv(text_units_section_list)

    return entities_context, relations_context, text_units_context, use_text_units


async def _find_most_related_text_unit_from_entities(
    node_datas: list[dict],
    query_param: QueryParam,
    text_chunks_db: BaseKVStorage[TextChunkSchema],
    knowledge_graph_inst: BaseGraphStorage,
    query_text: str = "",
    global_config: dict | None = None,
):
    node_datas = [dp for dp in node_datas if dp and (dp.get("chunk_ids") or dp.get("source_id"))]

    # Hub-aware cap per entity (Week 3, fix P3)
    # Limits how many chunks each source entity can contribute.
    # Hubs (e.g. ACME_HOSPITAL=97 chunks) stop flooding the pool.
    # Opt-in via addon_params.hub_aware_enabled.
    _hub_aware_enabled = bool(
        (global_config or {}).get("addon_params", {}).get("hub_aware_enabled", False)
    )
    _max_chunks_per_entity = int(
        (global_config or {}).get("addon_params", {}).get("max_chunks_per_entity", 8)
    )

    text_units = []
    for dp in node_datas:
        if "chunk_ids" in dp and isinstance(dp["chunk_ids"], list):
            chunk_list = dp["chunk_ids"]
        elif "source_id" in dp:
            chunk_list = split_string_by_multi_markers(dp["source_id"], [GRAPH_FIELD_SEP])
        else:
            chunk_list = []
        # Cap per entity when hub-aware is on
        if _hub_aware_enabled and len(chunk_list) > _max_chunks_per_entity:
            chunk_list = chunk_list[:_max_chunks_per_entity]
        text_units.append(chunk_list)
    edges = await knowledge_graph_inst.get_node_edges_batch(
        [dp["entity_name"] for dp in node_datas]
    )
    all_one_hop_nodes = set()
    for this_edges in edges:
        if not this_edges:
            continue
        all_one_hop_nodes.update([e[1] for e in this_edges])

    all_one_hop_nodes = list(all_one_hop_nodes)
    all_one_hop_nodes_data = await knowledge_graph_inst.get_nodes(all_one_hop_nodes)

    all_one_hop_text_units_lookup = {}
    for k, v in zip(all_one_hop_nodes, all_one_hop_nodes_data, strict=False):
        if v is not None:
            if "chunk_ids" in v and isinstance(v["chunk_ids"], list):
                all_one_hop_text_units_lookup[k] = set(v["chunk_ids"])
            elif "source_id" in v:
                all_one_hop_text_units_lookup[k] = set(
                    split_string_by_multi_markers(v["source_id"], [GRAPH_FIELD_SEP])
                )

    # Batch-fetch all text units in 1 SQL query instead of N sequential roundtrips
    all_chunk_ids_ordered = []
    all_chunk_ids_set = set()
    for this_text_units_list in text_units:
        for c_id in this_text_units_list:
            if c_id not in all_chunk_ids_set:
                all_chunk_ids_ordered.append(c_id)
                all_chunk_ids_set.add(c_id)

    # 1 SQL: SELECT ... WHERE id IN (:ids) — instead of 60+ individual queries
    all_chunks_data = await text_chunks_db.get_by_ids(all_chunk_ids_ordered)
    prefetched = dict(zip(all_chunk_ids_ordered, all_chunks_data, strict=False))

    all_text_units_lookup = {}
    for index, (this_text_units, this_edges) in enumerate(zip(text_units, edges, strict=False)):
        # Identifies the source entity of this batch (for MMR entity-only and hub penalty)
        this_entity_name = node_datas[index]["entity_name"] if index < len(node_datas) else None
        this_entity_chunk_count = len(this_text_units)
        for c_id in this_text_units:
            if c_id not in all_text_units_lookup:
                all_text_units_lookup[c_id] = {
                    "data": prefetched.get(c_id),
                    "order": index,
                    "relation_counts": 0,
                    "entity_source": this_entity_name,
                    "entity_chunk_count": this_entity_chunk_count,
                }

            if this_edges:
                for e in this_edges:
                    if (
                        e[1] in all_one_hop_text_units_lookup
                        and c_id in all_one_hop_text_units_lookup[e[1]]
                    ):
                        all_text_units_lookup[c_id]["relation_counts"] += 1

    all_text_units = [
        {"id": k, **v}
        for k, v in all_text_units_lookup.items()
        if v is not None and v.get("data") is not None and "content" in v["data"]
    ]

    if not all_text_units:
        logger.warning("No valid text units found")
        return []

    # ── Hub-aware ranking (Week 3, fix P3) ──
    # When hub_aware_enabled, apply saturated penalty `1/√(1+entity_chunk_count)`
    # to the sorting score ONLY for entities with low similarity to the query.
    # Result: chunks from irrelevant hubs drop; hubs that are the answer rise.
    if _hub_aware_enabled and query_text:
        from pathyderm.retrieval.hub_aware import (
            entity_query_similarity,
            saturated_hub_penalty,
        )

        _sim_threshold = float(
            (global_config or {}).get("addon_params", {}).get("hub_sim_threshold", 0.30)
        )

        # Precompute similarity per source entity (cache)
        entity_sim_cache: dict[str, float] = {}
        for nd in node_datas:
            ename = nd.get("entity_name", "")
            edesc = nd.get("description", "")
            entity_sim_cache[ename] = entity_query_similarity(ename, edesc, query_text)

        for tu in all_text_units:
            esrc = tu.get("entity_source")
            ecount = tu.get("entity_chunk_count", 0)
            qs = entity_sim_cache.get(esrc, 0.0) if esrc else 0.0
            if qs < _sim_threshold and ecount > 0:
                # Hub entity irrelevant to the query: penalize
                tu["_hub_penalty"] = saturated_hub_penalty(ecount)
            else:
                tu["_hub_penalty"] = 1.0

        # Sorting: order asc, then penalty desc (higher first),
        # then relation_counts desc.
        all_text_units = sorted(
            all_text_units,
            key=lambda x: (
                x["order"],
                -x.get("_hub_penalty", 1.0),
                -x["relation_counts"],
            ),
        )
        # Penalty also acts as "downvote" — multiplies base score and reorders
        for tu in all_text_units:
            base = tu.get("data", {}).get("score", 0.0) or 0.0
            try:
                base = float(base)
            except Exception:
                base = 0.0
            tu["_adaptive_score"] = base * tu.get("_hub_penalty", 1.0)
        # Sort by adaptive score when it varies (hub_aware fired)
        if any(tu.get("_hub_penalty", 1.0) < 1.0 for tu in all_text_units):
            all_text_units.sort(key=lambda x: x.get("_adaptive_score", 0.0), reverse=True)
            logger.info(
                f"[HubAware] applied: {sum(1 for tu in all_text_units if tu.get('_hub_penalty', 1.0) < 1.0)} "
                f"chunks with penalty (sim<{_sim_threshold:.2f})"
            )
    else:
        all_text_units = sorted(all_text_units, key=lambda x: (x["order"], -x["relation_counts"]))

    all_text_units = truncate_list_by_token_size(
        all_text_units,
        key=lambda x: x["data"]["content"],
        max_token_size=query_param.max_token_for_text_unit,
    )

    # Enforce chunk count limit (top_k) on top of token truncation
    if query_param.top_k and len(all_text_units) > query_param.top_k:
        all_text_units = all_text_units[: query_param.top_k]

    # Carry entity_source / hub_penalty in the data object for downstream MMR
    output = []
    for tu in all_text_units:
        d = dict(tu["data"]) if tu.get("data") else {}
        if tu.get("entity_source"):
            d["_entity_source"] = tu["entity_source"]
        if "_hub_penalty" in tu:
            d["_hub_penalty"] = tu["_hub_penalty"]
        output.append(d)
    return output


async def _find_most_related_edges_from_entities3(
    node_datas: list[dict],
    query_param: QueryParam,
    knowledge_graph_inst: BaseGraphStorage,
    query_text: str = "",
    global_config: dict | None = None,
):
    """
    PathRAG flow-based path retrieval. Aligned with original BUPT-GAMMA/PathRAG.

    query_text + global_config.addon_params.cross_encoder_model enable
    semantic pruning of hubs in the DFS. Without configuration → the DFS does
    arbitrary cutting (original behaviour of the paper) and logs the decision to
    keep traceability (no model is silently picked as a default).
    """
    if not node_datas:
        return []

    from pathyderm.retrieval.graph_utils import (
        bfs_weighted_paths,
        find_paths_and_edges_with_stats,
    )

    G = await knowledge_graph_inst.get_networkx_graph()

    source_nodes = [dp["entity_name"] for dp in node_datas]

    threshold = 0.3
    alpha = 0.8

    # Resolve the model ONLY via explicit config (no hidden default).
    # Path pruning runs synchronously inside the BFS — only accepts a LOCAL reranker.
    # Kind=api models are skipped here (path pruning is by flow weight).
    reranker = None
    _ce_model = (global_config or {}).get("addon_params", {}).get("cross_encoder_model")
    _ce_is_local = False
    if _ce_model:
        try:
            from pathyderm.retrieval.reranker_catalog import get_reranker_info

            _info = get_reranker_info(_ce_model)
            _ce_is_local = (_info.kind == "local") if _info else False
        except Exception:
            _ce_is_local = False
    if query_text and _ce_model and _ce_is_local:
        try:
            from pathyderm.retrieval.local_reranker import get_cross_encoder

            reranker = get_cross_encoder(_ce_model)
            if reranker is None:
                logger.info(
                    f"[PathPrune] cross_encoder_model='{_ce_model}' invalid — "
                    f"semantic pruning disabled, arbitrary fallback active."
                )
            else:
                logger.info(f"[PathPrune] Semantic pruning active — model: {_ce_model}")
        except Exception as e:
            logger.error(f"[PathPrune] failed loading {_ce_model}: {e}")
            reranker = None
    elif query_text and _ce_model and not _ce_is_local:
        logger.info(
            f"[PathPrune] Semantic pruning SKIPPED — model {_ce_model} is kind=api "
            f"(BFS runs synchronously, only accepts a local model). Flow-weight fallback active."
        )
    elif query_text:
        logger.info(
            "[PathPrune] Semantic pruning SKIPPED — no cross_encoder_model "
            "in advanced_config (audit: no hidden fallback)."
        )

    # Phase 1: DFS — returns per-pair path dict with hop segregation
    # max_neighbors: activates CE pruning when the node is a hub. 30 is more aggressive than
    # the original paper (50) — in document graphs most nodes have <50
    # neighbors, so 50 almost never triggered semantic pruning. Override via
    # addon_params.path_max_neighbors.
    _max_neighbors = int(
        (global_config or {}).get("addon_params", {}).get("path_max_neighbors", 30)
    )
    result, _path_stats, one_hop_paths, two_hop_paths, three_hop_paths = await asyncio.to_thread(
        find_paths_and_edges_with_stats,
        G,
        source_nodes,
        5000,
        _max_neighbors,
        query_text,
        reranker,
    )

    all_results = []

    # Phase 2: BFS flow-based pruning — use paths SPECIFIC to each (node1, node2) pair
    for node1 in source_nodes:
        for node2 in source_nodes:
            if node1 != node2 and (node1, node2) in result:
                paths = result[(node1, node2)]["paths"]
                extracted_paths = await asyncio.to_thread(
                    bfs_weighted_paths, G, paths, node1, node2, threshold, alpha
                )
                all_results += extracted_paths

    # Phase 3: Rank by reliability and deduplicate
    all_results = sorted(all_results, key=lambda x: x[1], reverse=True)

    seen = set()
    result_edge = []
    for edge_sequence, weight in all_results:
        sorted_edge = tuple(sorted(edge_sequence))
        if sorted_edge not in seen:
            seen.add(sorted_edge)
            result_edge.append((edge_sequence, weight))

    # Phase 3.5: CE rerank of the final paths (point missing from the pipeline).
    # The flow weight (BFS alpha decay) captures structural connectivity but is
    # blind to query semantics — paths via hubs with high flow can be
    # irrelevant. This is where we score each path by the
    # text-relation `(query, "u (kw) v: desc | v (kw) w: desc | ...")` and
    # combine it with normalized flow: hybrid = alpha·flow + (1-alpha)·ce_score.
    # alpha=0.4 → CE dominant (precision), flow as structural tiebreaker.
    if reranker is not None and query_text and len(result_edge) > 1:
        _path_alpha = float(
            (global_config or {}).get("addon_params", {}).get("path_rerank_alpha", 0.4)
        )
        # Limit CE inference cost: rerank only the top-N by flow. The rest is kept
        # at the end in flow order (goes to the tail of final_result later).
        _rerank_cap = int((global_config or {}).get("addon_params", {}).get("path_rerank_topn", 60))
        candidates = result_edge[:_rerank_cap]
        rest = result_edge[_rerank_cap:]

        def _path_text(path: list[str]) -> str:
            parts: list[str] = []
            for u, v in itertools.pairwise(path):
                if G.has_edge(u, v):
                    edata = G.edges[u, v]
                elif G.has_edge(v, u):
                    edata = G.edges[v, u]
                else:
                    edata = {}
                kw = str(edata.get("keywords", "") or "").strip()
                desc = str(edata.get("description", "") or "").strip()
                seg = f"{u} ({kw or 'related'}) {v}"
                if desc:
                    seg += f": {desc}"
                parts.append(seg)
            return " | ".join(parts) if parts else " ".join(path)

        try:
            texts = [_path_text(p) for p, _ in candidates]
            ce_scores = await asyncio.to_thread(reranker.score_pairs, query_text, texts)
            flow_max = max((w for _, w in candidates), default=1.0) or 1.0
            rescored = [
                (p, _path_alpha * (w / flow_max) + (1.0 - _path_alpha) * float(s))
                for (p, w), s in zip(candidates, ce_scores, strict=False)
            ]
            rescored.sort(key=lambda x: x[1], reverse=True)
            result_edge = rescored + rest
            try:
                _top3 = ", ".join(f"hops={len(p) - 1} score={s:.3f}" for p, s in rescored[:3])
                logger.info(
                    f"[PathRerank] CE-reranked {len(candidates)} paths "
                    f"(α_flow={_path_alpha}). Top-3: {_top3}"  # noqa: RUF001 - log label
                )
            except Exception:
                pass
        except Exception as e:
            logger.warning(f"[PathRerank] CE rerank failed — keeping pure flow order: {e}")

    # Phase 4: Hop quotas — balance 1/2/3-hop paths (original paper logic)
    length_1 = int(len(one_hop_paths) / 2) if one_hop_paths else 0
    length_2 = int(len(two_hop_paths) / 2) if two_hop_paths else 0
    length_3 = int(len(three_hop_paths) / 2) if three_hop_paths else 0

    total_edges = min(15, length_1 + length_2 + length_3)
    if total_edges == 0:
        total_edges = 15

    if len(result_edge) > total_edges:
        sort_result = result_edge[:total_edges]
    else:
        sort_result = result_edge

    final_result = [edge for edge, weight in sort_result]

    # Reverse: highest-scored paths at end (closest to user query in prompt) — "Lost in the Middle"
    final_result.reverse()

    # Formatting into Textual Relational Paths
    relationship = []
    # A3: counter of paths discarded due to a missing edge. Aggregated so as not to
    # pollute the log — emit 1 message at the end with the total + sample.
    _dropped_null_edges = 0
    _dropped_samples: list[tuple] = []

    for path in final_result:
        if len(path) == 4:
            s_name, b1_name, b2_name, t_name = path[0], path[1], path[2], path[3]
            edge0 = await knowledge_graph_inst.get_edge(
                path[0], path[1]
            ) or await knowledge_graph_inst.get_edge(path[1], path[0])
            edge1 = await knowledge_graph_inst.get_edge(
                path[1], path[2]
            ) or await knowledge_graph_inst.get_edge(path[2], path[1])
            edge2 = await knowledge_graph_inst.get_edge(
                path[2], path[3]
            ) or await knowledge_graph_inst.get_edge(path[3], path[2])

            if None in [edge0, edge1, edge2]:
                _dropped_null_edges += 1
                if len(_dropped_samples) < 3:
                    _dropped_samples.append(tuple(path))
                continue

            e1 = f" through edge({edge0.get('keywords', 'related')}: {edge0.get('description', '')}) to connect to {s_name} and {b1_name}. "
            e2 = f" through edge({edge1.get('keywords', 'related')}: {edge1.get('description', '')}) to connect to {b1_name} and {b2_name}. "
            e3 = f" through edge({edge2.get('keywords', 'related')}: {edge2.get('description', '')}) to connect to {b2_name} and {t_name}. "

            s = await knowledge_graph_inst.get_node(s_name)
            s_desc = (
                f"The entity {s_name} is a {s.get('entity_type', 'UNKNOWN')} with the description({s.get('description', '')})"
                if s
                else ""
            )

            b1 = await knowledge_graph_inst.get_node(b1_name)
            b1_desc = (
                f"The entity {b1_name} is a {b1.get('entity_type', 'UNKNOWN')} with the description({b1.get('description', '')})"
                if b1
                else ""
            )

            b2 = await knowledge_graph_inst.get_node(b2_name)
            b2_desc = (
                f"The entity {b2_name} is a {b2.get('entity_type', 'UNKNOWN')} with the description({b2.get('description', '')})"
                if b2
                else ""
            )

            t = await knowledge_graph_inst.get_node(t_name)
            t_desc = (
                f"The entity {t_name} is a {t.get('entity_type', 'UNKNOWN')} with the description({t.get('description', '')})"
                if t
                else ""
            )

            relationship.append(
                f"{s_desc}{e1}{b1_desc} and {b1_desc}{e2}{b2_desc} and {b2_desc}{e3}{t_desc}"
            )

        elif len(path) == 3:
            s_name, b_name, t_name = path[0], path[1], path[2]
            edge0 = await knowledge_graph_inst.get_edge(
                path[0], path[1]
            ) or await knowledge_graph_inst.get_edge(path[1], path[0])
            edge1 = await knowledge_graph_inst.get_edge(
                path[1], path[2]
            ) or await knowledge_graph_inst.get_edge(path[2], path[1])

            if None in [edge0, edge1]:
                _dropped_null_edges += 1
                if len(_dropped_samples) < 3:
                    _dropped_samples.append(tuple(path))
                continue

            e1 = f" through edge({edge0.get('keywords', 'related')}: {edge0.get('description', '')}) to connect to {s_name} and {b_name}. "
            e2 = f" through edge({edge1.get('keywords', 'related')}: {edge1.get('description', '')}) to connect to {b_name} and {t_name}. "

            s = await knowledge_graph_inst.get_node(s_name)
            s_desc = (
                f"The entity {s_name} is a {s.get('entity_type', 'UNKNOWN')} with the description({s.get('description', '')})"
                if s
                else ""
            )

            b = await knowledge_graph_inst.get_node(b_name)
            b_desc = (
                f"The entity {b_name} is a {b.get('entity_type', 'UNKNOWN')} with the description({b.get('description', '')})"
                if b
                else ""
            )

            t = await knowledge_graph_inst.get_node(t_name)
            t_desc = (
                f"The entity {t_name} is a {t.get('entity_type', 'UNKNOWN')} with the description({t.get('description', '')})"
                if t
                else ""
            )

            relationship.append(f"{s_desc}{e1}{b_desc} and {b_desc}{e2}{t_desc}")

        elif len(path) == 2:
            s_name, t_name = path[0], path[1]
            edge0 = await knowledge_graph_inst.get_edge(
                path[0], path[1]
            ) or await knowledge_graph_inst.get_edge(path[1], path[0])

            if edge0 is None:
                _dropped_null_edges += 1
                if len(_dropped_samples) < 3:
                    _dropped_samples.append(tuple(path))
                continue

            e = f" through edge({edge0.get('keywords', 'related')}: {edge0.get('description', '')}) to connect to {s_name} and {t_name}. "

            s = await knowledge_graph_inst.get_node(s_name)
            s_desc = (
                f"The entity {s_name} is a {s.get('entity_type', 'UNKNOWN')} with the description({s.get('description', '')})"
                if s
                else ""
            )

            t = await knowledge_graph_inst.get_node(t_name)
            t_desc = (
                f"The entity {t_name} is a {t.get('entity_type', 'UNKNOWN')} with the description({t.get('description', '')})"
                if t
                else ""
            )

            relationship.append(f"{s_desc}{e}{t_desc}")

    if _dropped_null_edges:
        logger.info(
            f"[PathDrop] {_dropped_null_edges}/{len(final_result)} paths discarded "
            f"due to missing edge. Sample: {_dropped_samples}"
        )

    # Truncate by token size (original paper does this, prevents context overflow)
    relationship = truncate_list_by_token_size(
        relationship,
        key=lambda x: x,
        max_token_size=query_param.max_token_for_local_context,
    )

    return relationship
