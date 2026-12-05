# Adapted from BUPT-GAMMA/PathRAG (MIT License).
# See THIRD_PARTY_NOTICES.md for the upstream copyright and permission notice.
import asyncio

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


async def _get_edge_data(
    keywords,
    knowledge_graph_inst: BaseGraphStorage,
    relationships_vdb: BaseVectorStorage,
    text_chunks_db: BaseKVStorage[TextChunkSchema],
    query_param: QueryParam,
    full_docs_db: BaseKVStorage = None,
    original_query: str = "",
):
    """
    Global search: retrieves edges by keyword similarity from VDB.
    Aligned with original BUPT-GAMMA/PathRAG — NO PathRAG DFS/BFS here.
    PathRAG flow-based pruning is ONLY applied in local search (_get_node_data).
    """
    # PRIMARY: full natural-language query (aligned with Qwen3-Embedding and
    # other modern retrieval models trained in natural-question QA).
    # View equivalent comment on local_search._get_node_data.
    primary_search = original_query or keywords
    results = await relationships_vdb.query(
        primary_search, top_k=query_param.top_k, document_ids=query_param.document_ids
    )

    # SECONDARY: HL keywords as augmentation.
    if keywords and keywords != primary_search:
        secondary_top_k = max(3, query_param.top_k // 2)
        secondary_results = await relationships_vdb.query(
            keywords, top_k=secondary_top_k, document_ids=query_param.document_ids
        )
        if secondary_results:
            seen_edges = {(r["src_id"], r["tgt_id"]) for r in results}
            added = 0
            for r in secondary_results:
                key = (r["src_id"], r["tgt_id"])
                if key not in seen_edges:
                    results.append(r)
                    seen_edges.add(key)
                    added += 1
            if added:
                logger.info(
                    f"Dual-channel edge search: +{added} relationships from keyword augmentation"
                )

    if not len(results):
        return "", "", "", []

    edge_datas = await asyncio.gather(
        *[knowledge_graph_inst.get_edge(r["src_id"], r["tgt_id"]) for r in results]
    )

    if not all([n is not None for n in edge_datas]):
        logger.warning("Some edges are missing, maybe the storage is damaged")
    edge_degree = await asyncio.gather(
        *[knowledge_graph_inst.edge_degree(r["src_id"], r["tgt_id"]) for r in results]
    )
    edge_datas = [
        {"src_id": k["src_id"], "tgt_id": k["tgt_id"], "rank": d, **v}
        for k, v, d in zip(results, edge_datas, edge_degree)
        if v is not None
    ]
    edge_datas = sorted(edge_datas, key=lambda x: (x["rank"], x["weight"]), reverse=True)
    edge_datas = truncate_list_by_token_size(
        edge_datas,
        key=lambda x: x["description"],
        max_token_size=query_param.max_token_for_global_context,
    )

    use_entities = await _find_most_related_entities_from_relationships(
        edge_datas, query_param, knowledge_graph_inst
    )
    use_text_units = await _find_related_text_unit_from_relationships(
        edge_datas, query_param, text_chunks_db, knowledge_graph_inst
    )
    logger.info(
        f"Global query uses {len(use_entities)} entites, {len(edge_datas)} relations, {len(use_text_units)} text units"
    )

    # Structured CSV output for relationships (aligned with original paper)
    relations_section_list = [
        ["id", "source", "target", "description", "keywords", "weight", "rank"]
    ]
    for i, e in enumerate(edge_datas):
        relations_section_list.append(
            [
                i,
                e["src_id"],
                e["tgt_id"],
                e["description"],
                e.get("keywords", ""),
                e.get("weight", 1.0),
                e["rank"],
            ]
        )
    relations_context = list_of_list_to_csv(relations_section_list)

    entites_section_list = [["id", "entity", "type", "description", "rank"]]
    for i, n in enumerate(use_entities):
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

    # Build XML context for text units (local extension, kept as improvement over original)
    text_units_xml_parts = ["<documents>"]
    for i, t in enumerate(use_text_units):
        content = t["content"]

        # Use filename directly from chunk data if available
        filename = t.get("filename")
        if not filename and full_docs_db and "full_doc_id" in t:
            doc_data = await full_docs_db.get_by_id(t["full_doc_id"])
            if doc_data:
                filename = doc_data.get("filename")

        # Get page number from metadata
        page_numbers = t.get("page_number") or [1]
        page_str = str(page_numbers) if isinstance(page_numbers, list) else str(page_numbers)

        # Ensure filename is baked into the text unit item for the API to pick up
        if filename:
            t["filename"] = filename
            t["source_filename"] = filename

        # Construct XML entry
        xml_entry = f"""  <document id="{i}">
    <source>{filename or "Unknown"}</source>
    <page>{page_str}</page>
    <content>
{content}
    </content>
  </document>"""
        text_units_xml_parts.append(xml_entry)

    text_units_xml_parts.append("</documents>")
    text_units_context = "\n".join(text_units_xml_parts)

    return entities_context, relations_context, text_units_context, use_text_units


async def _find_most_related_entities_from_relationships(
    edge_datas: list[dict],
    query_param: QueryParam,
    knowledge_graph_inst: BaseGraphStorage,
):
    entity_names = []
    seen = set()

    for e in edge_datas:
        if e["src_id"] not in seen:
            entity_names.append(e["src_id"])
            seen.add(e["src_id"])
        if e["tgt_id"] not in seen:
            entity_names.append(e["tgt_id"])
            seen.add(e["tgt_id"])

    node_datas = await asyncio.gather(
        *[knowledge_graph_inst.get_node(entity_name) for entity_name in entity_names]
    )

    node_degrees = await asyncio.gather(
        *[knowledge_graph_inst.node_degree(entity_name) for entity_name in entity_names]
    )
    node_datas = [
        {**n, "entity_name": k, "rank": d}
        for k, n, d in zip(entity_names, node_datas, node_degrees)
        if n is not None
    ]

    node_datas = truncate_list_by_token_size(
        node_datas,
        key=lambda x: x["description"],
        max_token_size=query_param.max_token_for_local_context,
    )

    return node_datas


async def _find_related_text_unit_from_relationships(
    edge_datas: list[dict],
    query_param: QueryParam,
    text_chunks_db: BaseKVStorage[TextChunkSchema],
    knowledge_graph_inst: BaseGraphStorage,
):
    text_units = []
    for dp in edge_datas:
        if "chunk_ids" in dp and isinstance(dp["chunk_ids"], list):
            text_units.append(dp["chunk_ids"])
        elif "source_id" in dp:
            text_units.append(split_string_by_multi_markers(dp["source_id"], [GRAPH_FIELD_SEP]))
        else:
            text_units.append([])
    all_text_units_lookup = {}
    # Batch-fetch all text units in 1 SQL query instead of N sequential roundtrips
    all_chunk_ids_ordered = []
    all_chunk_ids_set = set()
    for unit_list in text_units:
        for c_id in unit_list:
            if c_id not in all_chunk_ids_set:
                all_chunk_ids_ordered.append(c_id)
                all_chunk_ids_set.add(c_id)

    all_chunks_data = await text_chunks_db.get_by_ids(all_chunk_ids_ordered)
    prefetched = dict(zip(all_chunk_ids_ordered, all_chunks_data))

    for index, unit_list in enumerate(text_units):
        for c_id in unit_list:
            if c_id not in all_text_units_lookup:
                chunk_data = prefetched.get(c_id)

                if chunk_data is not None and "content" in chunk_data:
                    all_text_units_lookup[c_id] = {
                        "data": chunk_data,
                        "order": index,
                    }
                else:
                    logger.debug(
                        f"DEBUG: Chunk {c_id} not found in text_chunks_db or missing content"
                    )

    if not all_text_units_lookup:
        logger.warning(
            f"No valid text chunks found. Searched for {sum(len(u) for u in text_units)} chunk IDs."
        )
        return []

    all_text_units = [{"id": k, **v} for k, v in all_text_units_lookup.items()]
    all_text_units = sorted(all_text_units, key=lambda x: x["order"])

    valid_text_units = [
        t for t in all_text_units if t["data"] is not None and "content" in t["data"]
    ]

    if not valid_text_units:
        logger.warning("No valid text chunks after filtering")
        return []

    truncated_text_units = truncate_list_by_token_size(
        valid_text_units,
        key=lambda x: x["data"]["content"],
        max_token_size=query_param.max_token_for_text_unit,
    )

    # Enforce chunk count limit (top_k) on top of token truncation
    if query_param.top_k and len(truncated_text_units) > query_param.top_k:
        truncated_text_units = truncated_text_units[: query_param.top_k]

    all_text_units: list[TextChunkSchema] = [t["data"] for t in truncated_text_units]

    return all_text_units
