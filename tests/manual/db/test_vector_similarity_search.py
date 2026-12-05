import asyncio
import os
import sys

# Set up module path
sys.path.append(os.path.join(os.path.dirname(__file__), "src"))

import numpy as np

from pathyderm.lib.utils import cosine_similarity
from pathyderm.llm import openai_embedding

names = [
    "ACME HEALTH INSTITUTE OF THE NORTHERN DISTRICT (AHIND)",
    "ACME HEALTH INSTITUTE OF THE NORTHERN DISTRICT - AHIND",
    "ACME HEALTH INSTITUTE",
    "ACME HEALTH INSTITUTE OF THE NORTHERN DISTRITCT",
]


async def main():
    print("Fetching embeddings...")
    embeddings = await openai_embedding(names)
    print("Computing similarities...")
    for i in range(len(names)):
        for j in range(i + 1, len(names)):
            sim = cosine_similarity(np.array(embeddings[i]), np.array(embeddings[j]))
            print(f"[{i}] vs [{j}]: {sim:.4f}")
            print(f"  {names[i]}")
            print(f"  {names[j]}")


if __name__ == "__main__":
    asyncio.run(main())
