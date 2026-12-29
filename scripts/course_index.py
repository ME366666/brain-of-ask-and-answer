"""Explicitly embed pending course documents, never parent chunks."""
import argparse
import asyncio
import os

import asyncpg
from tortoise import Tortoise


async def run(kb):
    os.environ["QA_PROFILE"] = "course"
    from backend.app import config
    from backend.app.settings import TORTOISE_ORM
    from backend.app.services import course, course_search

    if not config.EMBED_KEY:
        raise SystemExit("Set COURSE_ONLINE=1 and DASHSCOPE_API_KEY in .env.course")
    await Tortoise.init(**TORTOISE_ORM)
    try:
        pending = await course.rows(
            "SELECT c.id,c.document_id,c.parent_id,c.chunk_type,c.title_path,c.content FROM knowledge_chunk c "
            "JOIN knowledge_document d ON d.id=c.document_id AND d.kb_id=c.kb_id "
            "JOIN knowledge_base b ON b.id=c.kb_id "
            "WHERE c.kb_id=%s AND b.status='正常' AND d.parse_status='解析完成' "
            "AND c.chunk_type<>'父块' AND c.vector_status='待向量化' ORDER BY c.id", kb)
        db = await asyncpg.connect(config.VECTOR_DSN)
        try:
            for row in pending:
                vector = await course_search.embed(row["content"])
                async with db.transaction():
                    # A failed MySQL acknowledgement may leave a valid PG row.
                    await db.execute("SELECT pg_advisory_xact_lock($1::bigint)", row["id"])
                    old = await db.fetch("SELECT kb_id,document_id,content FROM knowledge_chunk_vector "
                                         "WHERE chunk_id=$1", row["id"])
                    if old:
                        if len(old) != 1 or tuple(old[0]) != (kb, row["document_id"], row["content"]):
                            raise ValueError("Conflicting chunk ID in vector store")
                    else:
                        await db.execute(
                            "INSERT INTO knowledge_chunk_vector "
                            "(chunk_id,kb_id,document_id,parent_chunk_id,chunk_type,title_path,content,embedding) "
                            "VALUES($1,$2,$3,$4,$5,$6,$7,$8::text::vector)", row["id"], kb, row["document_id"],
                            row["parent_id"], row["chunk_type"], row["title_path"], row["content"], vector)
                await course.write("UPDATE knowledge_chunk SET vector_status='已完成' WHERE kb_id=%s AND id=%s "
                                   "AND BINARY content=BINARY %s", kb, row["id"], row["content"])
            await course.write(
                "UPDATE knowledge_document d SET d.vector_status='已完成' WHERE d.kb_id=%s "
                "AND d.parse_status='解析完成' AND d.chunk_count>0 AND NOT EXISTS "
                "(SELECT 1 FROM knowledge_chunk c WHERE c.document_id=d.id AND c.chunk_type<>'父块' "
                "AND c.vector_status<>'已完成')", kb)
            print("Processed chunks:", len(pending))
        finally:
            await db.close()
    finally:
        await Tortoise.close_connections()


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--kb", type=int, required=True)
    parser.add_argument("--allow-dashscope", action="store_true", required=True,
                        help="Send pending document text to DashScope. Charges may apply.")
    asyncio.run(run(parser.parse_args().kb))
