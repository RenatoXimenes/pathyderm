import asyncio
import os

from dotenv import load_dotenv
from openai import AsyncOpenAI

load_dotenv()


async def main():
    client = AsyncOpenAI(
        api_key=os.getenv("DEEPINFRA_API_KEY"), base_url="https://api.deepinfra.com/v1/openai"
    )

    print("Testing 1 item...")
    res = await client.embeddings.create(input=["test"], model="text-embedding-3-small")
    print("1 item worked!")

    print("Testing 150 items...")
    res = await client.embeddings.create(input=["test"] * 150, model="text-embedding-3-small")
    print("150 items worked!")


if __name__ == "__main__":
    asyncio.run(main())
