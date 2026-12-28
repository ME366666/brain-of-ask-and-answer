import asyncio
import json
import logging
from contextlib import asynccontextmanager
from fastapi import FastAPI, Depends, HTTPException, Query
from fastapi.responses import StreamingResponse, JSONResponse
from fastapi.exceptions import RequestValidationError
from fastapi.exception_handlers import request_validation_exception_handler
from fastapi.staticfiles import StaticFiles
from tortoise import Tortoise

from . import config, storage
from .graph import events
from .ai import semantic_gate
from .api.diagnostics import router
from .api.auth import router as auth_router
from .api.members import router as members_router
from .api.users import router as users_router
from . import accounts
from .services.observability import Run
from .identity import current, LABELS
from .schemas import Ask, Identity, Result

@asynccontextmanager
async def lifespan(app):
    await Tortoise.init(**config.orm_options(["backend.app.storage", "backend.app.accounts"]))
    await Tortoise.generate_schemas(safe=True)
    try:
        yield
    finally:
        await Tortoise.close_connections()

app = FastAPI(title="问答大脑 · T7-2", version="0.2.0", lifespan=lifespan)
app.include_router(router)
app.include_router(auth_router)
app.include_router(members_router)
app.include_router(users_router)


@app.exception_handler(RequestValidationError)
async def validation_error(request, exc):
    # Do not echo passwords or malformed login bodies in validation errors.
    if request.url.path.startswith("/api/auth/"):
        return JSONResponse({"detail": "Invalid account request"}, status_code=422)
    return await request_validation_exception_handler(request, exc)


@app.get("/api/health")
async def health():
    review = config.MODE == "local" and config.RETRIEVAL_ENGINE == "bge" and semantic_gate.enabled()
    return {"ok": True, "search": config.MODE, "auth": "demo" if accounts.ALLOW_DEMO else "jwt",
            "entity_review": "ner_nli" if review else "rules",
            "evidence_calibration": review and config.EVIDENCE_CALIBRATION,
            "answerability_review": review and config.ANSWERABILITY_REVIEW,
            "evidence_sufficiency": review and config.EVIDENCE_SUFFICIENCY,
            "hyde": config.HYDE_MODE if config.MODE == "local" and config.RETRIEVAL_ENGINE == "bge" else "off",
            "retrieval_engine": config.RETRIEVAL_ENGINE if config.MODE == "local" else config.MODE,
            "vector_store": config.VECTOR_STORE if config.MODE == "local" and config.RETRIEVAL_ENGINE == "bge" else None,
            "store": config.DB_URL.split(":")[0], "generation": config.GENERATION,
            "model": config.MODEL if config.GENERATION == "deepseek" else None}

@app.get("/api/knowledge-bases")
async def bases(actor: Identity = Depends(current)):
    return [{"id": i, "name": LABELS[i]} for i in actor.kb_ids]

@app.get("/api/sessions")
async def sessions(page: int = Query(1, ge=1), size: int = Query(20, ge=1, le=100),
                   actor: Identity = Depends(current)):
    return await storage.owned(actor).order_by("-created", "-id").offset((page-1)*size).limit(size).values(
        "id", "kb_id", "title", "created")

@app.get("/api/sessions/{sid}/messages")
async def messages(sid: str, page: int = Query(1, ge=1), size: int = Query(50, ge=1, le=100),
                   actor: Identity = Depends(current)):
    await storage.load_session(actor, sid)
    return await storage.Turn.filter(session_id=sid).order_by("id").offset((page-1)*size).limit(size).values(
        "question", "result")

@app.get("/api/citations/{request_id}/{index}")
async def citation(request_id: str, index: int, actor: Identity = Depends(current)):
    turn = await storage.Turn.filter(request_id=request_id, session__tenant=actor.tenant_id,
                                     session__owner=actor.user_id, session__kb_id__in=actor.kb_ids).first()
    if turn is None or not 1 <= index <= len(turn.result["citations"]):
        raise HTTPException(404, "未找到可访问的引用")
    return turn.result["citations"][index-1]

@app.post("/api/chat", response_model=Result)
async def chat(ask: Ask, actor: Identity = Depends(current)):
    state = await storage.prepare(actor, ask)
    run = Run()
    async for kind, value in events(state, run):
        if kind == "result":
            await storage.save(ask.question, value, run.summary)
            return value

def packet(kind, data):
    return f"event: {kind}\ndata: {json.dumps(data, ensure_ascii=False)}\n\n"

@app.post("/api/chat/stream", response_class=StreamingResponse,
          responses={200: {"content": {"text/event-stream": {}}}})
async def stream(ask: Ask, actor: Identity = Depends(current)):
    state = await storage.prepare(actor, ask)
    run = Run()
    async def send():
        try:
            async for kind, value in events(state, run):
                if kind == "progress":
                    yield packet(kind, value)
                else:
                    if value.status == "answered":
                        for char in value.answer:
                            yield packet("delta", {"text": char})
                            await asyncio.sleep(.009)
                    await storage.save(ask.question, value, run.summary)
                    yield packet("done", value.model_dump())
        except Exception:
            logging.getLogger("uvicorn.error").exception("stream failed %s", state["request_id"])
            yield packet("error", {"request_id": state["request_id"], "message": "请求失败，请重试"})
    return StreamingResponse(send(), media_type="text/event-stream",
                             headers={"Cache-Control": "no-store", "X-Accel-Buffering": "no"})

web = config.ROOT / "backend/web"
if (web / "index.html").exists():
    app.mount("/", StaticFiles(directory=web, html=True), name="web")
