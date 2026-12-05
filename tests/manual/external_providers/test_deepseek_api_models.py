import asyncio

from openai import AsyncOpenAI


async def test():
    client = AsyncOpenAI(api_key="dummy", base_url="https://api.deepseek.com")
    try:
        response = await client.models.list()
        print([m.id for m in response.data])
    except Exception as e:
        print(f"Error: {e}")


asyncio.run(test())
