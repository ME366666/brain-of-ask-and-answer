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
            table = "knowledge_chunk_vector"
            if env.get("COURSE_DEMO_VECTORS") == "1":
                table = "demo_chunk_vector"
            hits = await pg.fetch("SELECT chunk_id,kb_id,document_id,content,vector_dims(embedding) AS dims "
                                  f"FROM {table}")
            if not rows or not hits or any(h["dims"] != 1024 for h in hits):
                raise ValueError("Missing chunks or wrong embedding dimension")
            if table == "demo_chunk_vector":
                print(f"离线演示向量 {len(hits)} 条，独立检查百炼向量。")
                hits = list(hits) + await pg.fetch(
                    "SELECT chunk_id,kb_id,document_id,content,vector_dims(embedding) AS dims "
                    "FROM knowledge_chunk_vector")
            for h in hits:
                key = h["chunk_id"], h["kb_id"], h["document_id"]
                if h["dims"] != 1024 or refs.get(key) != h["content"]:
                    raise ValueError(f"Chunk mismatch: {key}")
            count = await pg.fetchval(f"SELECT count(*) FROM (SELECT chunk_id FROM {table} "
                                     f"ORDER BY embedding <=> (SELECT embedding FROM {table} "
                                     "LIMIT 1) LIMIT 5) AS nearest")
            if count != min(5, len(hits)):
                raise ValueError("Vector search check failed")
            print(f"MySQL chunks={len(rows)}, PG vectors={len(hits)}, dimensions=1024, top5={count}")
        finally:
            await pg.close()
    finally:
        await Tortoise.close_connections()


if __name__ == "__main__":
    asyncio.run(check())
