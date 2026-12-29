"""课程环境与离线环境共用的应用配置。"""
import os
from . import config

JWT_ALGORITHM = "HS256"
JWT_EXPIRE_HOURS = 24
PGVECTOR = {"dsn": config.VECTOR_DSN, "dimension": 1024, "model": "text-embedding-v4"}
TORTOISE_ORM = config.orm_options([
    "backend.app.storage", "backend.app.accounts", "backend.app.models.knowledge_base",
    "backend.app.models.document",
])
if config.COURSE:
    TORTOISE_ORM.update(use_tz=False, timezone="Asia/Shanghai")
    if config.BGE_COURSE and (config.VECTOR_STORE != "pgvector" or not config.AGENTIC):
        raise RuntimeError("V1.2 requires pgvector and Agentic mode")
    if not config.DB_URL.startswith("mysql://") or not config.VECTOR_DSN.startswith("postgresql://"):
        raise RuntimeError("Course mode requires MySQL and PostgreSQL")
    if not os.getenv("QA_JWT_SECRET") or config.MODE != "course" or (config.RETRIEVAL_ENGINE != "baseline" and not config.BGE_COURSE):
        raise RuntimeError("Invalid course profile")
