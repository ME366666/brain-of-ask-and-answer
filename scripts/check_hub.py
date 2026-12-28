"""Read-only preflight. Only displays library ids and names."""
import asyncio
from backend.app.services.knowledge_hub import client, catalog


async def check():
    async with client() as http:
        (await http.get("health")).raise_for_status()
        for key, name in (await catalog(http)).items():
            print(key, name)


if __name__ == "__main__":
    asyncio.run(check())
