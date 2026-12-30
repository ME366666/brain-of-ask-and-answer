"""Read-only integrity check for the two course databases."""
import asyncio
from pathlib import Path
from dotenv import dotenv_values
import asyncpg
from tortoise import Tortoise, connections


async def check(root=Path(__file__).resolve().parents[1]):
    env = dotenv_values(root / ".env.course")
    await Tortoise.init(db_url=env["DB_URL"], modules={"models": ["backend.app.models.knowledge_base"]})
    try:
        db = connections.get("default")
        rows = await db.execute_query_dict(
            "SELECT c.id,c.kb_id,c.document_id,c.content,c.chunk_type,"
            "(b.status='正常' AND d.parse_status='解析完成') AS active FROM knowledge_chunk c "
            "JOIN knowledge_base b ON b.id=c.kb_id "
            "JOIN knowledge_document d ON d.id=c.document_id AND d.kb_id=c.kb_id")
        refs = {(c["id"], c["kb_id"], c["document_id"]): c["content"] for c in rows}
        pg = await asyncpg.connect(env["VECTOR_DSN"])
        try:
            table = "knowledge_chunk_vector"
            hits = await pg.fetch("SELECT chunk_id,kb_id,document_id,content,vector_dims(embedding) AS dims "
                                  f"FROM {table}")
            if not rows or not hits or any(h["dims"] != 1024 for h in hits):
                raise ValueError("Missing chunks or wrong embedding dimension")
            for h in hits:
                key = h["chunk_id"], h["kb_id"], h["document_id"]
                if h["dims"] != 1024 or refs.get(key) != h["content"]:
                    raise ValueError(f"Chunk mismatch: {key}")
            count = await pg.fetchval(f"SELECT count(*) FROM (SELECT chunk_id FROM {table} "
                                     f"ORDER BY embedding <=> (SELECT embedding FROM {table} "
                                     "LIMIT 1) LIMIT 5) AS nearest")
            if count != min(5, len(hits)):
                raise ValueError("Vector search check failed")
            active = [r for r in rows if r["active"]]
            indexed = {h["chunk_id"] for h in hits}
            course = {r["id"] for r in active if r["kb_id"] in (206, 207, 208)
                      and 125 <= r["document_id"] <= 135 and r["chunk_type"] != "父块"}
            if course - indexed:
                raise ValueError(f"Missing course vectors: {len(course - indexed)}")
            print(f"MySQL 在用片段 {len(active)}，其中父块 {sum(r['chunk_type']=='父块' for r in active)}，"
                  f"另有停用或引用记录 {len(rows) - len(active)}。"
                  f"PG 向量 {len(hits)}，维数 1024，最近邻 {count}。")
        finally:
            await pg.close()
    finally:
        await Tortoise.close_connections()


if __name__ == "__main__":
    asyncio.run(check())
