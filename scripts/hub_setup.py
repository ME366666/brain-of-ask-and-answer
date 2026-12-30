"""Prepare the optional local Knowledge Hub on the existing course pgvector."""
import asyncio
from pathlib import Path
import secrets
from urllib.parse import urlsplit

import asyncpg
from dotenv import dotenv_values

ROOT = Path(__file__).resolve().parents[1]
ENV = ROOT / ".env.hub"


async def prepare():
    course = dotenv_values(ROOT / ".env.course")
    dsn = course.get("VECTOR_DSN", "")
    url = urlsplit(dsn)
    if url.hostname not in {"127.0.0.1", "localhost"} or url.path != "/ai_rag_vector":
        raise SystemExit("需要本机课程数据库 ai_rag_vector，请先执行 start.cmd --check")
    if ENV.exists():
        existing = dotenv_values(ENV)
        if not existing.get("HUB_DB_PASSWORD") or not existing.get("HUB_EMBED_TOKEN"):
            raise SystemExit("请核对现有 .env.hub，未覆盖配置")
        return
    pg = await asyncpg.connect(dsn, timeout=8)
    try:
        password = secrets.token_hex(32)
        async with pg.transaction():
            if await pg.fetchval("SELECT to_regnamespace('knowledge_hub') IS NOT NULL OR "
                                 "EXISTS(SELECT 1 FROM pg_roles WHERE rolname='zhilan_hub')"):
                raise SystemExit("专用 schema 或角色已存在，请恢复原 .env.hub，未修改数据库")
            if not await pg.fetchval("SELECT to_regclass('public.qa_bge_chunks') IS NOT NULL "
                                     "AND to_regtype('public.vector') IS NOT NULL"):
                raise SystemExit("课程向量库未就绪")
            # Only locally generated hex can be inserted into this PostgreSQL DDL statement.
            await pg.execute(f"CREATE ROLE zhilan_hub LOGIN PASSWORD '{password}'")
            await pg.execute("CREATE SCHEMA knowledge_hub AUTHORIZATION zhilan_hub")
            await pg.execute("ALTER ROLE zhilan_hub IN DATABASE ai_rag_vector "
                             "SET search_path TO knowledge_hub,public")
            with ENV.open("x", encoding="utf-8", newline="\n") as stream:
                stream.write(f"HUB_DB_PASSWORD={password}\nHUB_EMBED_TOKEN={secrets.token_hex(32)}\n")
    finally:
        await pg.close()
    print("第一组独立 schema 已准备，凭据仅保存在本机 .env.hub。")


if __name__ == "__main__":
    asyncio.run(prepare())
