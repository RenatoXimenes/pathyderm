import abc
import logging
from typing import Any

import aiohttp

logger = logging.getLogger(__name__)


class BaseRAGSystem(abc.ABC):
    """Abstract base class for all RAG systems in the benchmark."""

    @abc.abstractmethod
    async def aquery(self, query: str) -> tuple[str, list[dict[str, Any]], dict[str, Any]]:
        """
        Execute a query against the RAG system.
        Returns:
            - response (str): The generated answer.
            - context_data (List[Dict]): Retrieved context/evidence.
            - meta (Dict): Additional metadata (e.g. retrieval scores).
        """
        pass


class MockRAGSystem(BaseRAGSystem):
    def __init__(self, name: str):
        self.name = name

    async def aquery(self, query: str) -> tuple[str, list[dict[str, Any]], dict[str, Any]]:
        return f"Mock answer from {self.name} (Integration Pending)", [], {}


class HttpRAGSystem(BaseRAGSystem):
    """Adapter for systems exposing an HTTP API."""

    def __init__(self, name: str, base_url: str, endpoint: str = "/search"):
        self.name = name
        self.base_url = base_url.rstrip("/")
        self.endpoint = endpoint

    async def aquery(self, query: str) -> tuple[str, list[dict[str, Any]], dict[str, Any]]:
        url = f"{self.base_url}{self.endpoint}"
        try:
            async with aiohttp.ClientSession() as session:
                # Adjust payload format based on system requirements
                payload = {"query": query, "top_k": 5}
                async with session.post(url, json=payload, timeout=30) as resp:
                    if resp.status != 200:
                        logger.error(f"Error querying {self.name}: {resp.status}")
                        return f"Error: {self.name} returned {resp.status}", [], {}

                    data = await resp.json()
                    # Standardization of output needed here based on specific system response
                    answer = data.get("answer") or data.get("response") or str(data)
                    context = data.get("context") or []
                    return answer, context, {}
        except Exception as e:
            logger.error(f"Failed to connect to {self.name} at {url}: {e}")
            return (
                f"Error: Could not connect to {self.name}. Is the server running at {self.base_url}?",
                [],
                {},
            )


class GraphRAGR1Adapter(HttpRAGSystem):
    def __init__(self):
        # Default port from README: 8090
        # Endpoint is /query, NOT /search
        super().__init__("GraphRAG-R1", "http://127.0.0.1:8090", "/query")

    async def aquery(self, query: str) -> tuple[str, list[dict[str, Any]], dict[str, Any]]:
        # Override to match GraphRAG-R1 specific API format
        url = f"{self.base_url}{self.endpoint}"
        try:
            from pathyderm.llm import openai_complete

            async with aiohttp.ClientSession() as session:
                # GraphRAG-R1 expects: {"query": [q], "retrieval_num": k}
                payload = {"query": [query], "retrieval_num": 5}
                async with session.post(url, json=payload, timeout=60) as resp:
                    if resp.status != 200:
                        logger.error(f"Error querying {self.name}: {resp.status}")
                        return f"Error: {self.name} returned {resp.status}", [], {}

                    data = await resp.json()
                    # Response format: {"result": [{"docs": [...], "facts": [...]}]}
                    results = data.get("result", [])
                    if not results:
                        return "No results returned from GraphRAG-R1.", [], {}

                    first_res = results[0]
                    docs = first_res.get("docs", [])

                    # Convert docs to standard context format
                    context = [{"text": d, "score": 1.0} for d in docs]

                    # GENERATION STEP
                    # Since GraphRAG-R1 here is just a retriever, we generate the answer using
                    # the retrieved context and a standard LLM (OpenAI/PathRAG default).
                    # This benchmarks "GraphRAG-R1 Retrieval + GPT-4o-mini Generation"

                    context_text = "\n\n".join(docs)
                    prompt = (
                        "Answer the question based strictly on the context below.\n\n"
                        f"Context:\n{context_text}\n\n"
                        f"Question: {query}\n\n"
                        "Answer:"
                    )

                    # Use openai_complete (ensure API key is set in env)
                    answer = await openai_complete(prompt)

                    return answer, context, {}

        except ImportError:
            logger.error("Could not import openai_complete for GraphRAG-R1 generation.")
            return "Error: Internal configuration error (missing openai_complete).", [], {}
        except Exception as e:
            logger.error(f"Failed to connect to {self.name} at {url}: {e}")
            return (
                f"Error: Could not connect to {self.name} at {url}. Is the server running?",
                [],
                {},
            )


class GlobalRAGAdapter(HttpRAGSystem):
    def __init__(self):
        # Default port from README: 8121 (example)
        super().__init__("GlobalRAG", "http://127.0.0.1:8121", "/retrieve")


class TiresRAGAdapter(HttpRAGSystem):
    def __init__(self):
        # Default port guess or read from script evaluates to be defined by user
        # Placeholder port
        super().__init__("TIRESRAG-R1", "http://127.0.0.1:8000", "/search")


class PathRAGOriginAdapter(BaseRAGSystem):
    def __init__(self):
        self.script_path = "scripts/adapters/pathrag_origin_adapter.py"

    async def aquery(self, query: str) -> tuple[str, list[dict[str, Any]], dict[str, Any]]:
        # This is inefficient for single queries but keeps isolation
        try:
            # We need an adapter script that handles single query mode via CLI
            # or we import it.
            # Given constraints, returning a placeholder.
            return "PathRAG Origin execution not yet implemented via CLI.", [], {}
        except Exception as e:
            return f"Error running PathRAG Origin: {e}", [], {}


def get_rag_system(system_id: str, config: dict[str, Any] | None = None) -> BaseRAGSystem:
    if system_id == "graph_r1":
        return GraphRAGR1Adapter()
    elif system_id == "global_rag":
        return GlobalRAGAdapter()
    elif system_id == "tiresrag_r1":
        return TiresRAGAdapter()
    elif system_id == "pathrag_origin":
        return PathRAGOriginAdapter()
    elif system_id == "pathrag_current":
        # Handled by main script usually, or return wrapper
        return None
    else:
        return MockRAGSystem(system_id)
