import asyncio
import os
import sys

from dotenv import load_dotenv

# Add src to path
sys.path.append(os.path.join(os.path.dirname(__file__), "../src"))

from pathyderm.llm import openai_complete, openai_embedding
from pathyderm.pipelines.pathrag import PathRAG

# Explicitly load .env
load_dotenv(override=True)

print(f"DEBUG: Current working dir: {os.getcwd()}")
print(f"DEBUG: .env exists: {os.path.exists('.env')}")
print(f"DEBUG: OPENAI_API_KEY present: {'OPENAI_API_KEY' in os.environ}")


async def test_global_reasoning():
    working_dir = "./data"

    # Initialize PathRAG
    rag = PathRAG(
        working_dir=working_dir,
        llm_model_func=openai_complete,
        embedding_func=openai_embedding,
    )

    query = (
        "What is the relationship between Jane Example and Acme Health Institute in the documents?"
    )
    print(f"Query: {query}")
    print("-" * 40)

    # Run query in hybrid mode (which uses global graph)
    response = await rag.aquery(
        query,
        param=type(
            "Param",
            (),
            {
                "mode": "hybrid",
                "top_k": 10,
                "max_token_for_local_context": 4000,
                "only_need_context": False,
                "only_need_prompt": False,
                "response_type": "Multiple Paragraphs",
                "stream": False,
                "history_messages": [],
            },
        )(),
    )

    print("\nResponse:")
    print(response)


if __name__ == "__main__":
    asyncio.run(test_global_reasoning())
