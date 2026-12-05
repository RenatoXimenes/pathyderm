import asyncio
import weakref
from collections import Counter
from datetime import datetime

# WeakValueDictionary: locks are collected by the GC as soon as no coroutine
# keeps them alive (via `async with` or waiting in __aenter__)
# previous dict, which grew indefinitely as new entities appeared.
_locks: "weakref.WeakValueDictionary[str, asyncio.Lock]" = weakref.WeakValueDictionary()


def get_lock(key: str) -> asyncio.Lock:
    lock = _locks.get(key)
    if lock is None:
        lock = asyncio.Lock()
        _locks[key] = lock
    return lock


try:
    from zoneinfo import ZoneInfo
except ImportError:
    from backports.zoneinfo import ZoneInfo

from pathyderm.ingestion.parsing import _infer_entity_type, _normalize_keywords, _sanitize_llm_text
from pathyderm.lib.base import BaseGraphStorage
from pathyderm.lib.prompts import GRAPH_FIELD_SEP, PROMPTS, get_prompt
from pathyderm.lib.utils import (
    decode_tokens_by_tiktoken,
    encode_string_by_tiktoken,
    logger,
    split_string_by_multi_markers,
)


async def _handle_entity_relation_summary(
    entity_or_relation_name: str,
    description: str,
    global_config: dict,
) -> str:
    use_llm_func: callable = global_config["llm_model_func"]
    llm_max_tokens = global_config["llm_model_max_token_size"]
    tiktoken_model_name = global_config["tiktoken_model_name"]
    summary_max_tokens = global_config["entity_summary_to_max_tokens"]
    language = global_config["addon_params"].get("language", PROMPTS["DEFAULT_LANGUAGE"])

    tokens = encode_string_by_tiktoken(description, model_name=tiktoken_model_name)
    if len(tokens) < summary_max_tokens:
        return description
    prompt_template = get_prompt("summarize_entity_descriptions", global_config)
    use_description = decode_tokens_by_tiktoken(
        tokens[:llm_max_tokens], model_name=tiktoken_model_name
    )
    context_base = dict(
        entity_name=entity_or_relation_name,
        description_list=use_description.split(GRAPH_FIELD_SEP),
        language=language,
    )
    use_prompt = prompt_template.format(**context_base)
    logger.debug(f"Trigger summary: {entity_or_relation_name}")
    summary = await use_llm_func(use_prompt, max_tokens=summary_max_tokens)
    return summary


async def _merge_nodes_then_upsert(
    entity_name: str,
    nodes_data: list[dict],
    knowledge_graph_inst: BaseGraphStorage,
    global_config: dict,
):
    already_entity_types = []
    already_source_ids = []
    already_description = []

    async with get_lock(f"node:{entity_name}"):
        already_node = await knowledge_graph_inst.get_node(entity_name)
        if already_node is not None:
            already_entity_types.append(already_node["entity_type"])
            already_source_ids.extend(
                split_string_by_multi_markers(already_node["source_id"], [GRAPH_FIELD_SEP])
            )
            already_description.append(already_node["description"])

        entity_type = sorted(
            Counter([dp["entity_type"] for dp in nodes_data] + already_entity_types).items(),
            key=lambda x: x[1],
            reverse=True,
        )[0][0]

        # Summary is global
        description_candidates = [
            _sanitize_llm_text(dp["description"]) for dp in nodes_data if dp.get("description")
        ]
        description_candidates.extend([_sanitize_llm_text(d) for d in already_description if d])
        description = GRAPH_FIELD_SEP.join(sorted(set(description_candidates)))
        description = await _handle_entity_relation_summary(entity_name, description, global_config)
        description = _sanitize_llm_text(description)
        if not description:
            description = entity_name
        source_ids = set([dp["source_id"] for dp in nodes_data] + already_source_ids)
        node_data = dict(
            entity_type=entity_type,
            type=entity_type,
            description=description,
            source_id=GRAPH_FIELD_SEP.join(source_ids),
            chunk_ids=sorted(list(source_ids)),
        )
        for field in [
            "language",
            "document_type",
            "chunk_type",
            "topics",
            "entities",
            "evidence_type",
            "confidence",
            "ingestion",
            "page_number",
        ]:
            if field == "page_number":
                all_pages = set()
                for dp in nodes_data:
                    if "page_number" in dp and isinstance(dp["page_number"], list):
                        all_pages.update(dp["page_number"])
                if all_pages:
                    node_data["page_number"] = sorted(list(all_pages))
                continue

            if field in node_data:
                continue
            for dp in nodes_data:
                if field in dp:
                    node_data[field] = dp[field]
                    break

        await knowledge_graph_inst.upsert_node(entity_name, node_data)

    vdb_data = nodes_data[0].copy()
    for k in ["entity_name", "entity_type", "description"]:
        vdb_data.pop(k, None)

    return dict(
        entity_name=entity_name,
        entity_type=entity_type,
        description=description,
        chunk_ids=node_data["chunk_ids"],
        **vdb_data,
    )


async def _merge_edges_then_upsert(
    src_id: str,
    tgt_id: str,
    edges_data: list[dict],
    knowledge_graph_inst: BaseGraphStorage,
    global_config: dict,
):
    already_description = []
    already_keywords = []
    already_weight = 0.0
    already_source_ids = []
    already_type = "RELATED"  # Default: initialize before the conditional block

    edge_type = edges_data[0].get("type", "RELATED").upper()

    async with get_lock(f"edge:{src_id}:{tgt_id}:{edge_type}"):
        already_edge = await knowledge_graph_inst.get_edge(src_id, tgt_id, edge_type=edge_type)
        if already_edge is not None:
            already_description.append(already_edge["description"])
            already_keywords.extend(
                split_string_by_multi_markers(already_edge["keywords"], [GRAPH_FIELD_SEP])
            )
            already_weight = already_edge.get("weight", 0.0)
            already_source_ids.extend(
                split_string_by_multi_markers(already_edge.get("source_id", ""), [GRAPH_FIELD_SEP])
            )
            already_type = already_edge.get("type", "RELATED")

        weight = sum([dp["weight"] for dp in edges_data]) + already_weight
        description_candidates = [
            _sanitize_llm_text(dp["description"]) for dp in edges_data if dp.get("description")
        ]
        description_candidates.extend([_sanitize_llm_text(d) for d in already_description if d])
        description = GRAPH_FIELD_SEP.join(sorted(set(description_candidates)))
        merged_keywords = []
        for kw in [dp["keywords"] for dp in edges_data] + already_keywords:
            merged_keywords.extend(_normalize_keywords(kw))
        keywords = ",".join(dict.fromkeys(merged_keywords))
        description = await _handle_entity_relation_summary(
            f"({src_id}, {tgt_id})", description, global_config
        )
        description = _sanitize_llm_text(description)
        if not description:
            description = f"{src_id} relacionado a {tgt_id}."
        source_ids = set([dp["source_id"] for dp in edges_data] + already_source_ids)
        source_id = GRAPH_FIELD_SEP.join(source_ids)

        # Auto-stub creation: when an edge references an entity the LLM didn't
        # extract, we synthesize a placeholder node so the graph is connected.
        # We track these here so the caller can also enroll them in the entity
        # VDB — otherwise they exist in graph_nodes but are invisible to local
        # vector search.
        pending_auto_stubs: list[tuple[str, str, str]] = []
        for need_insert_id in [src_id, tgt_id]:
            if not (await knowledge_graph_inst.has_node(need_insert_id)):
                inferred = _infer_entity_type(need_insert_id.strip('"'), "UNKNOWN")
                resolved_type = inferred if inferred != "UNKNOWN" else "OUTROS"
                auto_desc = f"Auto-created from relationship: {description[:200]}"
                await knowledge_graph_inst.upsert_node(
                    need_insert_id,
                    node_data={
                        "source_id": source_id,
                        "description": auto_desc,
                        "entity_type": resolved_type,
                        "type": resolved_type,
                        "meta": {"auto_created_from_edge": True},
                    },
                )
                pending_auto_stubs.append((need_insert_id, resolved_type, auto_desc))

        edge_data = dict(
            src_id=src_id,
            tgt_id=tgt_id,
            description=description,
            keywords=keywords,
            weight=weight,
            source_id=source_id,
            type=edge_type,
            chunk_ids=sorted(list(source_ids)),
        )

        topics = set()
        entities = set()
        language = PROMPTS["DEFAULT_LANGUAGE"]
        document_type = "unknown"
        confidence = 1.0

        all_pages = set()
        for dp in edges_data:
            if "topics" in dp and isinstance(dp["topics"], list):
                topics.update(dp["topics"])
            if "entities" in dp and isinstance(dp["entities"], list):
                entities.update(dp["entities"])
            if "language" in dp:
                language = dp["language"]
            if "document_type" in dp:
                document_type = dp["document_type"]
            if "confidence" in dp:
                confidence = dp["confidence"]
            if "page_number" in dp and isinstance(dp["page_number"], list):
                all_pages.update(dp["page_number"])

        ingestion_meta = {
            "ingested_at": datetime.now(ZoneInfo("America/Sao_Paulo")).isoformat(),
            "embedding_model": "EmbeddingFunc",
        }

        edge_data.update(
            dict(
                topics=list(topics),
                entities=list(entities),
                page_number=sorted(list(all_pages)) if all_pages else [],
                language=language,
                document_type=document_type,
                chunk_type="relationship",
                evidence_type="inferred",
                confidence=confidence,
                ingestion=ingestion_meta,
            )
        )

        await knowledge_graph_inst.upsert_edge(src_id, tgt_id, edge_data)

    vdb_data = edges_data[0].copy()
    for k in ["src_id", "tgt_id", "description", "keywords", "weight", "type"]:
        vdb_data.pop(k, None)

    edge_return = dict(
        src_id=src_id,
        tgt_id=tgt_id,
        description=description,
        keywords=keywords,
        weight=weight,
        type=edge_type,
        chunk_ids=edge_data["chunk_ids"],  # Pass aggregated chunk IDs
        **vdb_data,
    )

    # Build VDB-shaped dicts for the auto-created stubs so the caller can
    # include them in the entity embedding pass. Same shape as
    # _merge_nodes_then_upsert returns.
    auto_created_nodes: list[dict] = []
    sorted_chunk_ids = sorted(list(source_ids))
    sorted_pages = sorted(list(all_pages)) if all_pages else []
    topics_list = list(topics)
    entities_list = list(entities)
    full_doc_id = edges_data[0].get("full_doc_id")
    doc_id_for_stub = edges_data[0].get("doc_id") or full_doc_id
    for stub_name, stub_type, stub_desc in pending_auto_stubs:
        auto_created_nodes.append(
            dict(
                entity_name=stub_name,
                entity_type=stub_type,
                description=stub_desc,
                chunk_ids=sorted_chunk_ids,
                source_id=source_id,
                full_doc_id=full_doc_id,
                doc_id=doc_id_for_stub,
                page_number=sorted_pages,
                language=language,
                document_type=document_type,
                chunk_type="entity",
                evidence_type="inferred",
                confidence=confidence,
                ingestion=ingestion_meta,
                topics=topics_list,
                entities=entities_list,
            )
        )

    return edge_return, auto_created_nodes
