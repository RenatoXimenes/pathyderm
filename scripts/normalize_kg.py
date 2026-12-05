from dotenv import load_dotenv

from pathyderm.db.session import get_engine

load_dotenv()

import json
import re
import unicodedata

from psycopg.errors import UniqueViolation


def normalize_string(text):
    if not text:
        return text
    # Remove accents
    text = "".join(c for c in unicodedata.normalize("NFD", text) if unicodedata.category(c) != "Mn")
    # Replace spaces with underscores and make upper case
    text = re.sub(r"\s+", "_", text.strip()).upper()
    return text


def normalize_database():
    try:
        conn = get_engine().raw_connection()
        cur = conn.cursor()

        print("Starting normalization of graph_edges and graph_nodes...")

        # 1. Normalize graph_edges.relation_type (this will cascade to graph_edge_evidence)
        cur.execute(
            "SELECT namespace, source_id, target_id, relation_type, data FROM graph_edges FOR UPDATE;"
        )
        edges = cur.fetchall()

        edges_updated = 0
        for namespace, source_id, target_id, relation_type, data in edges:
            norm_rel_type = normalize_string(relation_type)
            updated = False

            # Update data if relation_type changed or data contains unnormalized fields
            if data and isinstance(data, dict):
                if "relationship_keywords" in data:
                    norm_keywords = normalize_string(data["relationship_keywords"])
                    if norm_keywords != data["relationship_keywords"]:
                        data["relationship_keywords"] = norm_keywords
                        updated = True

                if "type" in data:
                    norm_type = normalize_string(data.get("type"))
                    if norm_type != data.get("type"):
                        data["type"] = norm_type
                        updated = True

            if norm_rel_type != relation_type:
                # Use savepoint so we don't blow up the main transaction on a unique violation
                try:
                    cur.execute("SAVEPOINT edge_update")
                    cur.execute(
                        """
                        UPDATE graph_edges 
                        SET relation_type = %s, data = %s 
                        WHERE namespace = %s AND source_id = %s AND target_id = %s AND relation_type = %s
                    """,
                        (
                            norm_rel_type,
                            json.dumps(data) if data else None,
                            namespace,
                            source_id,
                            target_id,
                            relation_type,
                        ),
                    )
                    cur.execute("RELEASE SAVEPOINT edge_update")
                    edges_updated += 1
                except UniqueViolation:
                    # If conflict, the normalized version already exists.
                    cur.execute("ROLLBACK TO SAVEPOINT edge_update")
                    cur.execute(
                        "DELETE FROM graph_edges WHERE namespace = %s AND source_id = %s AND target_id = %s AND relation_type = %s",
                        (namespace, source_id, target_id, relation_type),
                    )
                    print(
                        f"Deleted duplicate edge {source_id}->{target_id} ({relation_type}) because {norm_rel_type} already exists."
                    )
                    edges_updated += 1

            elif updated:
                cur.execute(
                    """
                    UPDATE graph_edges 
                    SET data = %s 
                    WHERE namespace = %s AND source_id = %s AND target_id = %s AND relation_type = %s
                """,
                    (json.dumps(data), namespace, source_id, target_id, relation_type),
                )
                edges_updated += 1

        print(f"Edges normalized/updated: {edges_updated}")

        # 2. Normalize graph_nodes type in payload
        cur.execute("SELECT namespace, node_id, data FROM graph_nodes FOR UPDATE;")
        nodes = cur.fetchall()

        nodes_updated = 0
        for namespace, node_id, data in nodes:
            if data and isinstance(data, dict) and "type" in data:
                original_type = data["type"]
                norm_type = normalize_string(original_type)
                if original_type != norm_type:
                    data["type"] = norm_type
                    cur.execute(
                        """
                        UPDATE graph_nodes 
                        SET data = %s 
                        WHERE namespace = %s AND node_id = %s
                    """,
                        (json.dumps(data), namespace, node_id),
                    )
                    nodes_updated += 1

        print(f"Nodes updated (type normalized): {nodes_updated}")

        conn.commit()
        print("Normalization complete!")

    except Exception as e:
        print(f"Error: {e}")
        if "conn" in locals():
            conn.rollback()
    finally:
        if "cur" in locals():
            cur.close()
        if "conn" in locals():
            conn.close()


if __name__ == "__main__":
    normalize_database()
