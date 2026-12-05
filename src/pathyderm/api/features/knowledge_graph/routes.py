import logging
from typing import Any

from fastapi import APIRouter, Depends, HTTPException
from fastapi.responses import ORJSONResponse
from sqlalchemy.orm import Session

from pathyderm.api.auth.jwt_handler import get_current_active_user
from pathyderm.api.features.rag_manager import (
    WORKING_DIR,
    get_user_rag_instance,
)
from pathyderm.db.orm import User, get_db
from pathyderm.lib.base import QueryParam
from pathyderm.pipelines.pathrag import PathRAG

from .schemas import (
    GraphQuery,
    ToolInspectRequest,
    ToolKeywordsRequest,
    ToolSearchRequest,
)

logger = logging.getLogger(__name__)

# Initialize PathRAG
rag = PathRAG(
    working_dir=WORKING_DIR,
    kv_storage="PostgresKVStorage",
    vector_storage="PostgresVectorDBStorage",
    graph_storage="PostgresGraphStorage",
)

router = APIRouter(
    prefix="/knowledge-graph",
    tags=["Knowledge Graph"],
    dependencies=[Depends(get_current_active_user)],
)


@router.post("/query", response_class=ORJSONResponse)
async def query_knowledge_graph(
    query: GraphQuery,
    folder_id: int | None = None,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_active_user),
):
    try:
        namespace = str(folder_id) if folder_id is not None else None
        rag = get_user_rag_instance(db, current_user.id, namespace=namespace)
        knowledge_graph = rag.chunk_entity_relation_graph

        nx_graph = getattr(knowledge_graph, "_graph", knowledge_graph)
        if not hasattr(nx_graph, "nodes") or not hasattr(nx_graph, "edges"):
            if hasattr(knowledge_graph, "_load_graph"):
                knowledge_graph._load_graph()
                nx_graph = knowledge_graph._graph
            else:
                return ORJSONResponse({"nodes": [], "edges": []})

        import inspect
        import logging
        import re

        query_str = query.query.strip()
        search_term = query_str.lower()

        # 1. Google-style Query Parser
        # Exact phrases in quotes
        exact_phrases_matches = re.findall(r'"([^"]*)"', query_str)
        exact_phrases = [p.lower() for p in exact_phrases_matches]

        # Remaining broad words
        remaining = re.sub(r'"([^"]*)"', "", query_str)
        broad_words = [w.strip().lower() for w in remaining.split() if w.strip()]

        # 2. Semantic Search Mapping
        semantic_scores = {}
        if hasattr(rag, "entities_vdb") and rag.entities_vdb is not None:
            try:
                top_k = query.top_k if hasattr(query, "top_k") and query.top_k is not None else 20
                semantic_results = await rag.entities_vdb.query(query_str, top_k=top_k)
                for r in semantic_results:
                    if r.get("score", 0) >= 0.35:
                        semantic_scores[str(r["entity_name"])] = r.get("score", 0)
            except Exception as e:
                logging.getLogger(__name__).warning(f"Semantic search failed: {e}")

        # 3. Edges Fetch (For Degree Calculation & Subgraph)
        edges_source = (
            nx_graph.edges() if hasattr(nx_graph, "get_edges") else nx_graph.edges(data=True)
        )
        edges_source_iter = (
            (await edges_source) if inspect.isawaitable(edges_source) else list(edges_source)
        )

        edges_iter = []
        if hasattr(nx_graph, "get_edges"):
            edge_triples = []
            for item in edges_source_iter:
                if len(item) >= 3:
                    edge_triples.append((item[0], item[1], item[2]))
                else:
                    edge_triples.append((item[0], item[1], "related"))

            e_result = nx_graph.get_edges(edge_triples)
            edge_data_list = (await e_result) if inspect.isawaitable(e_result) else e_result
            edge_data_map = {
                triple: data
                for triple, data in zip(edge_triples, edge_data_list, strict=False)
                if data
            }

            for src, tgt, rel in edge_triples:
                edges_iter.append((src, tgt, rel, edge_data_map.get((src, tgt, rel)) or {}))
        else:
            for item in edges_source_iter:
                if len(item) == 4:
                    src, tgt, rel, data = item
                elif len(item) == 3:
                    src, tgt, data = item
                    rel = data.get("type", "related") if isinstance(data, dict) else str(data)
                elif len(item) == 2:
                    src, tgt = item
                    rel, data = "related", {}
                else:
                    continue
                edges_iter.append((src, tgt, rel, data if isinstance(data, dict) else {}))

        degree_map = {}
        for src, tgt, *_ in edges_iter:
            degree_map[str(src)] = degree_map.get(str(src), 0) + 1
            degree_map[str(tgt)] = degree_map.get(str(tgt), 0) + 1

        # 4. Nodes Fetch & Intelligence Scoring
        nodes_result = nx_graph.nodes()
        node_ids = (await nodes_result) if inspect.isawaitable(nodes_result) else list(nodes_result)

        if hasattr(nx_graph, "get_nodes"):
            data_result = nx_graph.get_nodes(node_ids)
            node_data_list = (
                (await data_result) if inspect.isawaitable(data_result) else data_result
            )
            node_data_map = {
                nid: data for nid, data in zip(node_ids, node_data_list, strict=False) if data
            }
        else:
            node_data_map = {nid: nx_graph.nodes[nid] for nid in node_ids}

        target_nodes = {}
        for node_id in node_ids:
            node_data = node_data_map.get(node_id) or {}
            label = str(node_id).lower()
            description = str(node_data.get("description", "")).lower()
            padded_label = f" {label} "

            score = 0.0

            # Exact Phrases Rule
            for phrase in exact_phrases:
                padded_phrase = f" {phrase} "
                if phrase == label:
                    score += 1000000.0
                elif padded_phrase in padded_label:
                    score += 500000.0
                elif phrase in label:
                    score += 100000.0
                elif phrase in description:
                    score += 10000.0

            # Broad Words Matches
            for word in broad_words:
                padded_word = f" {word} "
                if word == label:
                    score += 100000.0
                elif padded_word in padded_label:
                    score += 50000.0
                elif word in label:
                    score += 5000.0
                elif word in description:
                    score += 500.0

            # Fallback Full Query Pattern
            padded_search = f" {search_term} "
            if search_term == label:
                score += 500000.0
            elif padded_search in padded_label:
                score += 100000.0
            elif search_term in label:
                score += 10000.0
            elif search_term in description:
                score += 1000.0

            # Semantic Embeddings Relevancy
            if str(node_id) in semantic_scores:
                score += semantic_scores[str(node_id)] * 5000.0

            if score > 0:
                # Degree boosting: Tie-breaker instead of absolute king. Max ~10k points for giant hubs.
                deg = degree_map.get(str(node_id), 0)
                score += deg * 10.0
                target_nodes[str(node_id)] = score

        highlighted_node_ids = set(target_nodes.keys())

        # 5. Process Edges for Output
        edges = []
        seen_edges = set()
        for edge_item in edges_iter:
            source_raw, target_raw, relation_type, data = edge_item
            source = str(source_raw)
            target = str(target_raw)

            edge_label = str(data.get("description", "")).lower()
            keywords = data.get("keywords", "")
            if isinstance(keywords, str):
                keywords_str = keywords.lower()
                keywords_list = [k.strip() for k in keywords.split(",")] if keywords else []
            else:
                keywords_list = keywords if keywords else []
                keywords_str = ",".join(keywords_list).lower()

            edge_score = 0.0
            for phrase in exact_phrases:
                if phrase in edge_label or phrase in keywords_str:
                    edge_score += 50.0
            for word in broad_words:
                if word in edge_label or word in keywords_str:
                    edge_score += 5.0
            if search_term in edge_label or search_term in keywords_str:
                edge_score += 10.0

            is_edge_match = edge_score > 0

            if is_edge_match:
                if target_nodes.get(source, 0) < edge_score:
                    target_nodes[source] = float(edge_score)
                if target_nodes.get(target, 0) < edge_score:
                    target_nodes[target] = float(edge_score)
                highlighted_node_ids.add(source)
                highlighted_node_ids.add(target)

            sorted_nodes = sorted([source, target])
            desc_label = str(data.get("description", "")).strip()
            edge_key = f"{sorted_nodes[0]}|{sorted_nodes[1]}|{desc_label}"

            if edge_key in seen_edges:
                continue
            seen_edges.add(edge_key)

            is_hl = is_edge_match or (
                source in highlighted_node_ids and target in highlighted_node_ids
            )

            edges.append(
                {
                    "id": f"{source}--{relation_type}--{target}",
                    "source": source,
                    "target": target,
                    "label": data.get("description", ""),
                    "weight": data.get("weight", 1.0),
                    "keywords": keywords_list,
                    "metadata": data,
                    "highlighted": is_hl,
                }
            )

        # 6. Build Ordered Full Graph Nodes Array
        nodes_list = []
        for n_id in node_ids:
            ndata = node_data_map.get(n_id) or {}

            is_hl = str(n_id) in highlighted_node_ids
            score = target_nodes.get(str(n_id), 0.0)

            nodes_list.append(
                {
                    "id": str(n_id),
                    "label": str(n_id),
                    "type": ndata.get("entity_type", "Unknown"),
                    "description": ndata.get("description", ""),
                    "metadata": ndata,
                    "highlighted": is_hl,
                    "score": score,
                }
            )

        nodes_list.sort(key=lambda x: x["score"], reverse=True)
        nodes = [{k: v for k, v in n.items() if k != "score"} for n in nodes_list]

        return ORJSONResponse({"nodes": nodes, "edges": edges})

    except Exception as e:
        raise HTTPException(status_code=500, detail=f"Error querying knowledge graph: {e!s}") from e


@router.get("/", response_class=ORJSONResponse)
async def get_knowledge_graph(
    folder_id: int | None = None,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_active_user),
):
    try:
        import time

        t_start = time.perf_counter()

        namespace = str(folder_id) if folder_id is not None else None
        rag = get_user_rag_instance(db, current_user.id, namespace=namespace)
        # Get the knowledge graph from PathRAG
        knowledge_graph = rag.chunk_entity_relation_graph

        t_rag = time.perf_counter()
        logger.debug(f"[PERF_BACKEND] RAG instance loaded in {t_rag - t_start:.4f}s")

        # Convert NetworkX graph to our schema
        nodes = []
        edges = []

        # Access the underlying NetworkX graph
        import inspect

        # 1. FAST PATH: Fetch entirely from Postgres bypassed queries
        if hasattr(knowledge_graph, "get_all_nodes_data") and hasattr(
            knowledge_graph, "get_all_edges_data"
        ):
            node_data_map = await knowledge_graph.get_all_nodes_data()
            node_ids = list(node_data_map.keys())
            t_nodes_fetched = time.perf_counter()
            logger.debug(
                f"[PERF_BACKEND] Nodes fetched ({len(node_ids)}) in {t_nodes_fetched - t_rag:.4f}s"
            )

            raw_edges_dict = await knowledge_graph.get_all_edges_data()
            edges_iter = [
                (src, tgt, rel, data or {}) for (src, tgt, rel), data in raw_edges_dict.items()
            ]
            t_edges_fetched = time.perf_counter()
            logger.debug(
                f"[PERF_BACKEND] Edges fetched ({len(edges_iter)}) in {t_edges_fetched - t_nodes_fetched:.4f}s"
            )

        # 2. SLOW PATH: Fallback to NetworkX standard querying
        else:
            nx_graph = getattr(knowledge_graph, "_graph", knowledge_graph)
            if not hasattr(nx_graph, "nodes") or not hasattr(nx_graph, "edges"):
                if hasattr(knowledge_graph, "_load_graph"):
                    knowledge_graph._load_graph()
                    nx_graph = knowledge_graph._graph
                else:
                    return ORJSONResponse({"nodes": [], "edges": []})

            nodes_result = nx_graph.nodes()
            node_ids = (
                (await nodes_result) if inspect.isawaitable(nodes_result) else list(nodes_result)
            )

            if hasattr(nx_graph, "get_nodes"):
                data_result = nx_graph.get_nodes(node_ids)
                node_data_list = (
                    (await data_result) if inspect.isawaitable(data_result) else data_result
                )
                node_data_map = {
                    nid: data for nid, data in zip(node_ids, node_data_list, strict=False) if data
                }
            else:
                node_data_map = {nid: nx_graph.nodes[nid] for nid in node_ids}

            t_nodes_fetched = time.perf_counter()
            logger.debug(
                f"[PERF_BACKEND] Nodes fetched ({len(node_ids)}) in {t_nodes_fetched - t_rag:.4f}s"
            )

            edges_source = (
                nx_graph.edges() if hasattr(nx_graph, "get_edges") else nx_graph.edges(data=True)
            )
            edges_source_iter = (
                (await edges_source) if inspect.isawaitable(edges_source) else list(edges_source)
            )

            if hasattr(nx_graph, "get_edges"):
                edge_triples = [(src, tgt, rel) for src, tgt, rel in edges_source_iter]
                e_result = nx_graph.get_edges(edge_triples)
                edge_data_list = (await e_result) if inspect.isawaitable(e_result) else e_result
                edge_data_map = {
                    triple: data
                    for triple, data in zip(edge_triples, edge_data_list, strict=False)
                    if data
                }
                edges_iter = [
                    (src, tgt, rel, edge_data_map.get((src, tgt, rel)) or {})
                    for src, tgt, rel in edge_triples
                ]
            else:
                edges_iter = [
                    (src, tgt, data.get("type", "related"), data)
                    for src, tgt, data in edges_source_iter
                ]

            t_edges_fetched = time.perf_counter()
            logger.debug(
                f"[PERF_BACKEND] Edges fetched ({len(edges_source_iter)}) in {t_edges_fetched - t_nodes_fetched:.4f}s"
            )

        # Process nodes
        for node_id in node_ids:
            node_data = node_data_map.get(node_id) or {}

            # Keep only what GraphFast.tsx actually uses to avoid JSON bloat
            stripped_metadata = {
                "doc_id": node_data.get("doc_id"),
                "topics": node_data.get("topics", []),
                "keywords": node_data.get("keywords", []),
            }

            nodes.append(
                {
                    "id": str(node_id),
                    "label": str(node_id),
                    "type": node_data.get("entity_type", "Unknown"),
                    "description": node_data.get("description", ""),
                    "metadata": stripped_metadata,
                }
            )

        t_nodes_parsed = time.perf_counter()
        logger.debug(f"[PERF_BACKEND] Nodes parsed in {t_nodes_parsed - t_edges_fetched:.4f}s")

        # Process edges
        seen_edges = set()
        for edge_item in edges_iter:
            source, target, relation_type, data = edge_item

            keywords = data.get("keywords", "")
            if isinstance(keywords, str):
                keywords_list = [k.strip() for k in keywords.split(",")] if keywords else []
            else:
                keywords_list = keywords if keywords else []

            edge_id = f"{source}--{relation_type}--{target}"

            # Deduplicate exact identical edges
            sorted_nodes = sorted([str(source), str(target)])
            desc_label = str(data.get("description", "")).strip()
            edge_key = f"{sorted_nodes[0]}|{sorted_nodes[1]}|{desc_label}"

            if edge_key in seen_edges:
                continue
            seen_edges.add(edge_key)

            # Strip heavy edge data
            stripped_edge_metadata = {"description": data.get("description", "")}

            edges.append(
                {
                    "id": edge_id,
                    "source": str(source),
                    "target": str(target),
                    "label": data.get("description", ""),
                    "weight": data.get("weight", 1.0),
                    "keywords": keywords_list,
                    "metadata": stripped_edge_metadata,
                }
            )

        t_edges_parsed = time.perf_counter()
        logger.debug(f"[PERF_BACKEND] Edges parsed in {t_edges_parsed - t_edges_fetched:.4f}s")

        t_model_dump = time.perf_counter()

        import orjson
        from fastapi import Response

        json_bytes = orjson.dumps({"nodes": nodes, "edges": edges})

        t_after_dump = time.perf_counter()
        size_mb = len(json_bytes) / (1024 * 1024)
        logger.debug(
            f"[PERF_BACKEND] orjson.dumps took {t_after_dump - t_model_dump:.4f}s. Payload Size: {size_mb:.2f} MB"
        )

        return Response(content=json_bytes, media_type="application/json")

    except Exception as e:
        import traceback

        traceback.print_exc()
        raise HTTPException(status_code=500, detail=f"Error getting knowledge graph: {e!s}") from e


@router.post("/deduplicate/analyze")
async def analyze_deduplication(
    threshold: float = 0.9,
    mode: str = "hybrid",
    llm_provider: str | None = None,
    llm_model: str | None = None,
    folder_id: int | None = None,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_active_user),
):
    """
    Analyzes the graph for potential duplicates.
    Modes: 'deterministic' (Fast Regex/Rules), 'ai' (Accurate LLM/Embeddings), 'hybrid' (Both).
    Returns a list of proposals.
    """
    try:
        namespace = str(folder_id) if folder_id is not None else None

        llm_override = None
        if llm_provider and llm_model:
            llm_override = {"provider": llm_provider, "model": llm_model}

        rag = get_user_rag_instance(
            db, current_user.id, namespace=namespace, llm_override=llm_override
        )

        # Lazy import to avoid circular dependency
        from pathyderm.db.orm import SystemPrompt as _SystemPrompt
        from pathyderm.kg.resolution.entity_resolution import EntityResolutionPipeline

        _custom = db.query(_SystemPrompt).filter(_SystemPrompt.user_id == current_user.id).all()
        _sys_prompts = {p.name: p.content for p in _custom}

        pipeline = EntityResolutionPipeline(rag, system_prompts=_sys_prompts)
        proposals = await pipeline.analyze_deduplication(threshold=threshold)

        return {"status": "success", "proposals": proposals}

    except Exception as e:
        import traceback

        traceback.print_exc()
        raise HTTPException(
            status_code=500, detail=f"Error during deduplication analysis: {e!s}"
        ) from e


@router.post("/deduplicate/apply")
async def apply_deduplication(
    merges: list[dict[str, Any]],
    folder_id: int | None = None,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_active_user),
):
    """
    Executes the specified merges.
    """
    try:
        namespace = str(folder_id) if folder_id is not None else None
        rag = get_user_rag_instance(db, current_user.id, namespace=namespace)

        from pathyderm.kg.resolution.entity_resolution import EntityResolutionPipeline

        pipeline = EntityResolutionPipeline(rag)
        merged_count = await pipeline.apply_merges(merges)
        return {"status": "success", "merged_count": merged_count}

    except Exception as e:
        import traceback

        traceback.print_exc()
        raise HTTPException(status_code=500, detail=f"Error applying deduplication: {e!s}") from e


# --- TOOL ENDPOINTS ---
@router.post("/tool/search")
async def tool_search(
    req: ToolSearchRequest,
    folder_id: int | None = None,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_active_user),
):
    try:
        namespace = str(folder_id) if folder_id is not None else None
        rag = get_user_rag_instance(db, current_user.id, namespace=namespace)

        result = await rag.aquery(req.query, param=QueryParam(mode="hybrid"))

        response_text = ""
        context_data = []
        if isinstance(result, tuple):
            response_text = result[0]
            if len(result) > 1:
                context_data = result[1]
        elif isinstance(result, str):
            response_text = result
        elif hasattr(result, "response"):
            response_text = result.response
            context_data = getattr(result, "source_nodes", [])
        else:
            response_text = str(result)

        return {
            "status": "success",
            "answer": response_text,
            "context_preview": str(context_data)[:500] if context_data else "No context data",
        }
    except Exception as e:
        raise HTTPException(status_code=500, detail=str(e)) from e


@router.post("/tool/keywords")
async def tool_keywords(
    req: ToolKeywordsRequest,
    folder_id: int | None = None,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_active_user),
):
    try:
        namespace = str(folder_id) if folder_id is not None else None
        rag = get_user_rag_instance(db, current_user.id, namespace=namespace)

        kw = await rag.extract_keywords(req.text)
        return {"text": req.text, "keywords": kw}
    except Exception as e:
        raise HTTPException(status_code=500, detail=str(e)) from e


@router.post("/tool/inspect")
async def tool_inspect(
    req: ToolInspectRequest,
    folder_id: int | None = None,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_active_user),
):
    try:
        namespace = str(folder_id) if folder_id is not None else None
        rag = get_user_rag_instance(db, current_user.id, namespace=namespace)
        from pathyderm.retrieval.context_builder import _build_query_context

        query_param = QueryParam(mode="hybrid", top_k=req.chunks)
        keywords = [req.query, req.query]

        from dataclasses import asdict as _asdict

        context, context_data, retrieval_info = await _build_query_context(
            keywords,
            rag.chunk_entity_relation_graph,
            rag.entities_vdb,
            rag.relationships_vdb,
            rag.text_chunks,
            query_param,
            rag.full_docs,
            rag.chunks_vdb,
            global_config=_asdict(rag),
        )
        return {
            "__pathrag_inspect__": True,
            "query": req.query,
            "context_string": context,
            "context_data": context_data,
            "retrieval_info": retrieval_info,
        }
    except Exception as e:
        import traceback

        return {"error": str(e), "traceback": traceback.format_exc()}
