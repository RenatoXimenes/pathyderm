# Adapted from BUPT-GAMMA/PathRAG (MIT License).
# See THIRD_PARTY_NOTICES.md for the upstream copyright and permission notice.
import itertools
from collections import defaultdict


def combine_contexts(entities, relationships, sources):
    return f"{entities}\n\n{relationships}\n\n{sources}"


def find_paths_and_edges_with_stats(
    graph,
    target_nodes,
    max_paths=5000,
    max_neighbors=50,
    query: str = "",
    reranker=None,
):
    """
    DFS-based path discovery between all pairs of target nodes.
    Aligned with original BUPT-GAMMA/PathRAG operate.py.

    Performance guard: max_paths caps total discovered paths to prevent
    combinatorial explosion with hub nodes (e.g. 279 edges → billions of
    DFS-3 paths). max_neighbors limits fan-out per node.

    Semantic hub pruning: when `query` + `reranker` are provided and a node
    has > max_neighbors neighbors (hub), instead of arbitrarily truncating to
    the first N, it uses the cross-encoder (query, edge_desc) to rank them and keep
    the top-max_neighbors most relevant to the query. Caching by `current`
    ensures that each hub is scored only once per execution.

    Returns:
        result: dict {(source, target): {"paths": [...], "edges": [...]}}
        path_stats: {"1-hop": N, "2-hop": N, "3-hop": N}
        one_hop_paths, two_hop_paths, three_hop_paths
    """
    result = defaultdict(lambda: {"paths": [], "edges": set()})
    path_stats = {"1-hop": 0, "2-hop": 0, "3-hop": 0}
    one_hop_paths = []
    two_hop_paths = []
    three_hop_paths = []
    _total_paths = [0]

    # Cache: node -> list of neighbors already ordered by reranking
    # (prevents paying cross-encoder twice for the same hub in the same query).
    _pruned_cache: dict[str, list[str]] = {}
    _prune_stats = {"hubs_reranked": 0, "edges_scored": 0}

    use_semantic_prune = bool(query and reranker is not None)

    def _edge_text(u, v) -> str:
        """Builds the text fed to the cross-encoder for the edge (u,v).
        Includes keywords + description (when they exist), with both endpoints
        for the score to consider both the relationship and the entities.
        """
        data = graph.edges[u, v] if graph.has_edge(u, v) else {}
        kw = str(data.get("keywords", "") or "").strip()
        desc = str(data.get("description", "") or "").strip()
        rel = " ".join(data.get("relation_types", []) or []).strip()
        parts = [u, kw or rel or "related", desc, v]
        return " ".join(p for p in parts if p)

    def _get_pruned_neighbors(current: str) -> list[str]:
        if current in _pruned_cache:
            return _pruned_cache[current]

        neighbors = list(graph.neighbors(current))
        if len(neighbors) <= max_neighbors:
            _pruned_cache[current] = neighbors
            return neighbors

        if not use_semantic_prune:
            pruned = neighbors[:max_neighbors]  # old fallback (arbitrary)
            _pruned_cache[current] = pruned
            return pruned

        # Semantic Hub Scoring
        texts = [_edge_text(current, n) for n in neighbors]
        try:
            scores = reranker.score_pairs(query, texts)
            _prune_stats["hubs_reranked"] += 1
            _prune_stats["edges_scored"] += len(texts)
        except Exception:
            _pruned_cache[current] = neighbors[:max_neighbors]
            return _pruned_cache[current]

        scored = sorted(zip(neighbors, scores, strict=False), key=lambda x: x[1], reverse=True)
        pruned = [n for n, _ in scored[:max_neighbors]]
        _pruned_cache[current] = pruned
        return pruned

    def dfs(current, target, path, depth):
        if _total_paths[0] >= max_paths:
            return
        if depth > 3:
            return
        if current == target:
            _total_paths[0] += 1
            result[(path[0], target)]["paths"].append(list(path))
            for u, v in itertools.pairwise(path):
                result[(path[0], target)]["edges"].add(tuple(sorted((u, v))))
            if depth == 1:
                path_stats["1-hop"] += 1
                one_hop_paths.append(list(path))
            elif depth == 2:
                path_stats["2-hop"] += 1
                two_hop_paths.append(list(path))
            elif depth == 3:
                path_stats["3-hop"] += 1
                three_hop_paths.append(list(path))
            return
        for neighbor in _get_pruned_neighbors(current):
            if _total_paths[0] >= max_paths:
                return
            if neighbor not in path:
                dfs(neighbor, target, [*path, neighbor], depth + 1)

    for node1 in target_nodes:
        if _total_paths[0] >= max_paths:
            break
        for node2 in target_nodes:
            if _total_paths[0] >= max_paths:
                break
            if node1 != node2:
                dfs(node1, node2, [node1], 0)

    for key in result:
        result[key]["edges"] = list(result[key]["edges"])

    if use_semantic_prune and _prune_stats["hubs_reranked"]:
        try:
            import logging

            logging.getLogger("PathRAG_Agent").info(
                f"[PathPrune] Cross-encoder pruned {_prune_stats['hubs_reranked']} hub(s) "
                f"({_prune_stats['edges_scored']} edges ranked), each limited to {max_neighbors} neighbors."
            )
        except Exception:
            pass

    return dict(result), path_stats, one_hop_paths, two_hop_paths, three_hop_paths


def bfs_weighted_paths(G, paths, source, target, threshold, alpha):
    """
    Flow-based path pruning using BFS with alpha decay.
    Identical to original BUPT-GAMMA/PathRAG.
    """
    results = []
    edge_weights = defaultdict(float)
    node = source
    follow_dict = {}

    for p in paths:
        for i in range(len(p) - 1):
            current = p[i]
            next_num = p[i + 1]

            if current in follow_dict:
                follow_dict[current].add(next_num)
            else:
                follow_dict[current] = {next_num}

    if node not in follow_dict:
        return []

    for neighbor in follow_dict[node]:
        edge_weights[(node, neighbor)] += 1 / len(follow_dict[node])

        if neighbor == target:
            results.append([node, neighbor])
            continue

        if edge_weights[(node, neighbor)] > threshold:
            if neighbor not in follow_dict:
                continue

            for second_neighbor in follow_dict[neighbor]:
                weight = edge_weights[(node, neighbor)] * alpha / len(follow_dict[neighbor])
                edge_weights[(neighbor, second_neighbor)] += weight

                if second_neighbor == target:
                    results.append([node, neighbor, second_neighbor])
                    continue

                if edge_weights[(neighbor, second_neighbor)] > threshold:
                    if second_neighbor not in follow_dict:
                        continue

                    for third_neighbor in follow_dict[second_neighbor]:
                        weight = (
                            edge_weights[(neighbor, second_neighbor)]
                            * alpha
                            / len(follow_dict[second_neighbor])
                        )
                        edge_weights[(second_neighbor, third_neighbor)] += weight

                        if third_neighbor == target:
                            results.append([node, neighbor, second_neighbor, third_neighbor])
                            continue

    path_weights = []
    for p in paths:
        path_weight = 0
        if len(p) <= 1:
            path_weights.append(0)
            continue
        for i in range(len(p) - 1):
            edge = (p[i], p[i + 1])
            path_weight += edge_weights.get(edge, 0)
        path_weights.append(path_weight / (len(p) - 1))

    combined = [(p, w) for p, w in zip(paths, path_weights, strict=False)]

    return combined
