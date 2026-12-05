import asyncio

from pathyderm.engine.rag_manager import get_rag_manager


async def test():
    rag = get_rag_manager()
    res = await rag.search(query="rescisão do solicitante", namespace="default", top_k=5)
    print("KEYS:", res.keys())
    for item in res.get("context", []):
        print(f"ID: {item.get('chunk_id')}")
        print(f"Doc ID: {item.get('document_id')}")
        print(f"Meta: {item.get('metadata')}")


if __name__ == "__main__":
    asyncio.run(test())
