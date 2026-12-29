from contextlib import asynccontextmanager
from fastapi import FastAPI
from fastapi.responses import JSONResponse
from fastapi.exceptions import RequestValidationError
from fastapi.exception_handlers import request_validation_exception_handler
from fastapi.staticfiles import StaticFiles
from tortoise import Tortoise

from . import config
from .models.document import DocumentJob
from .api.documents import router as documents_router
from .ai import semantic_gate
from .api.diagnostics import router
from .api.auth import router as auth_router
from .api.members import router as members_router
from .api.users import router as users_router
from . import accounts
from .api.chat import router as chat_router
from .api.knowledge_bases import router as catalog_router

@asynccontextmanager
async def lifespan(app):
    from .settings import TORTOISE_ORM
    await Tortoise.init(**TORTOISE_ORM)
    try:
        await Tortoise.generate_schemas(safe=True)
        if config.COURSE:
            from .services.course import sync_catalog
            await sync_catalog()
        # A previous worker cannot resume its in-memory upload.
        await DocumentJob.filter(status__in=["parsing", "indexing"]).update(status="failed", error_code="interrupted")
        yield
    finally:
        await Tortoise.close_connections()

app = FastAPI(title="问答大脑 · T7-2", version="1.2.0", lifespan=lifespan)
app.include_router(router)
app.include_router(auth_router)
app.include_router(members_router)
app.include_router(users_router)
app.include_router(catalog_router)
app.include_router(chat_router)
app.include_router(documents_router)


@app.exception_handler(RequestValidationError)
async def validation_error(request, exc):
    # Do not echo passwords or malformed login bodies in validation errors.
    if request.url.path.startswith("/api/auth/"):
        return JSONResponse({"detail": "Invalid account request"}, status_code=422)
    return await request_validation_exception_handler(request, exc)


@app.get("/api/health")
async def health():
    review = config.MODE == "local" and config.RETRIEVAL_ENGINE == "bge" and semantic_gate.enabled()
    return {"ok": True, "version": app.version, "agentic": config.AGENTIC, "search": config.MODE, "auth": "demo" if accounts.ALLOW_DEMO else "jwt",
            "entity_review": "ner_nli" if review else "rules",
            "evidence_calibration": review and config.EVIDENCE_CALIBRATION,
            "answerability_review": review and config.ANSWERABILITY_REVIEW,
            "evidence_sufficiency": review and config.EVIDENCE_SUFFICIENCY,
            "hyde": config.HYDE_MODE if config.MODE == "local" and config.RETRIEVAL_ENGINE == "bge" else "off",
            "retrieval_engine": config.RETRIEVAL_ENGINE if config.MODE == "local" else config.MODE,
            "vector_store": config.VECTOR_STORE if config.COURSE or (config.MODE == "local" and config.RETRIEVAL_ENGINE == "bge") else None,
            "embedding": ("text-embedding-v4" if config.EMBED_KEY else "bm25-only") if config.COURSE else None,
            "store": config.DB_URL.split(":")[0], "generation": config.GENERATION,
            "model": config.MODEL if config.GENERATION == "deepseek" else None}

web = config.ROOT / "backend/web"
if (web / "index.html").exists():
    app.mount("/", StaticFiles(directory=web, html=True), name="web")
