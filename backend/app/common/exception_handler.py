"""Course JSON contract. Streaming responses must never be buffered."""
import json
import logging
from starlette.responses import JSONResponse

from .result import Result


def course_api(path):
    return path.startswith("/api/") and path not in ("/api/health", "/api/evaluation/query")


class CourseResponses:
    def __init__(self, app):
        self.app = app

    async def __call__(self, scope, receive, send):
        if scope["type"] != "http" or not course_api(scope["path"]):
            return await self.app(scope, receive, send)

        started = False
        status = None
        buffer = bytearray()

        async def wrap(message):
            nonlocal status, started
            if message["type"] == "http.response.start":
                status = message["status"]
                mime = dict(message["headers"]).get(b"content-type", b"")
                if status == 204 or mime.startswith(b"application/json"):
                    return
                started = True
            if started:
                return await send(message)
            buffer.extend(message.get("body", b""))
            if message.get("more_body"):
                return
            body = json.loads(buffer) if buffer else None
            if status == 422:
                result = Result.error("请求参数错误")
            elif status >= 500:
                result = Result.error("系统错误")
            elif status >= 400:
                detail = body.get("detail") if isinstance(body, dict) else None
                result = Result.error(detail if isinstance(detail, str) else "请求失败", status)
            else:
                result = Result.success(body)
            response = JSONResponse(result.model_dump(), headers={"Cache-Control": "no-store"})
            started = True
            await response(scope, receive, send)

        try:
            await self.app(scope, receive, wrap)
        except Exception as exc:
            if started:
                raise
            logging.getLogger("uvicorn.error").error("course request failed: %s", type(exc).__name__)
            response = JSONResponse(Result.error("系统错误").model_dump(), headers={"Cache-Control": "no-store"})
            await response(scope, receive, send)


def setup_exceptions(app):
    app.add_middleware(CourseResponses)
    original = app.openapi

    def openapi():
        schema = original()
        for path, operations in schema["paths"].items():
            if not course_api(path):
                continue
            for op in operations.values():
                if not isinstance(op, dict) or "responses" not in op:
                    continue
                stream = path == "/api/chat/stream"
                content = {"application/json": {"schema": Result.model_json_schema()}}
                if stream:
                    content["text/event-stream"] = {"schema": {"type": "string"}}
                op["responses"] = {"200": {"description": "检查字符串 code，成功为 200。分页 data 包含 total 和 list。",
                                           "content": content}}
        return schema

    app.openapi = openapi
