"""Read-only integrity check for the two course databases."""
import asyncio
from pathlib import Path
from dotenv import dotenv_values
import asyncpg
from tortoise import Tortoise, connections


async def check():
    env = dotenv_values(Path(__file__).resolve().parents[1] / ".env.course")
    await Tortoise.init(db_url=env["DB_URL"], modules={"models": ["backend.app.models.knowledge_base"]})
    try:
        db = connections.get("default")
        rows = await db.execute_query_dict(
            "SELECT id,kb_id,document_id,content,chunk_type FROM knowledge_chunk")
        refs = {(c["id"], c["kb_id"], c["document_id"]): c["content"] for c in rows}
        pg = await asyncpg.connect(env["VECTOR_DSN"])
        try:
            hits = await pg.fetch("SELECT chunk_id,kb_id,document_id,content,vector_dims(embedding) AS dims "
                                  "FROM knowledge_chunk_vector")
            if not rows or not hits or any(h["dims"] != 1024 for h in hits):
                raise ValueError("Missing chunks or wrong embedding dimension")
            for h in hits:
                key = h["chunk_id"], h["kb_id"], h["document_id"]
                if refs.get(key) != h["content"]:
                    raise ValueError(f"Chunk mismatch: {key}")
            count = await pg.fetchval("SELECT count(*) FROM (SELECT id FROM knowledge_chunk_vector "
                                     "ORDER BY embedding <=> (SELECT embedding FROM knowledge_chunk_vector "
                                     "LIMIT 1) LIMIT 5) AS nearest")
            print(f"MySQL chunks={len(rows)}, PG vectors={len(hits)}, dimensions=1024, top5={count}")
        finally:
            await pg.close()
    finally:
        await Tortoise.close_connections()


if __name__ == "__main__":
    asyncio.run(check())
