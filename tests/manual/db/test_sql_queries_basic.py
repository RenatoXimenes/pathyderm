import asyncio
import logging

from pathyderm.agents.agent_tools import _tool_sql_query

# Mute logging to avoid polluting stdout
logging.basicConfig(level=logging.ERROR)


async def test_sql():
    print("TEST 1 - No namespace:")
    print(await _tool_sql_query({"query": "select * from rag_documents"}, "user_namespace_*"))
    print("\nTEST 2 - With namespace:")
    print(
        await _tool_sql_query(
            {"query": "select count(*) from rag_documents where namespace like 'user_namespace_%'"},
            "user_namespace_*",
        )
    )


asyncio.run(test_sql())
