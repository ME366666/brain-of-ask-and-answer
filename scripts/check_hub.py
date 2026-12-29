"""Read-only upstream preflight and offline contract smoke test."""
import argparse
import asyncio
import json
import os
import secrets
from unittest.mock import patch

import httpx


class CheckFailed(Exception):
    """Safe operator-facing message, without upstream data."""


async def check(kb=None, question=None, top_k=5):
    from backend.app.services import knowledge_hub as hub
    from backend.app.schemas import SearchIn
    from backend.app.retrieval import validate_hits, rrf

    async with hub.client() as http:
        (await http.get("health")).raise_for_status()
        bases = await hub.catalog(http)
    if not kb:
        for key, name in bases.items():
            print(key, name)
        return
    try:
        selected = hub.mapped("demo", kb)
    except (ValueError, AttributeError, TypeError):
        raise CheckFailed("Missing or invalid UUID in TASK1_KB_MAP for demo tenant")
    if selected not in bases:
        raise CheckFailed("mapped library missing")
    req = SearchIn(request_id="preflight", tenant_id="demo", user_id="preflight",
                   query=question, kb_id=kb, top_k=top_k)
    hits = validate_hits(req, await hub.search(req))
    ranked = rrf(hits)
    if not ranked:
        raise CheckFailed("no candidates for known question")
    source = await hub.source_detail(ranked[0].model_dump())
    return dict(bm25=len(hits.bm25), vector=len(hits.vector), fused=len(ranked),
                parent=bool(source["parent_content"]), version=source["document_version"])


def offline():
    # Configure before importing the application. No production DB or provider.
    token = secrets.token_hex(32)
    os.environ.update(QA_PROFILE="offline", SEARCH_MODE="http", TASK1_URL="http://hub.test",
                      TASK1_KB_MAP='{"demo":{"hr":"00000000-0000-4000-8000-000000000001"}}',
                      DB_URL="sqlite://:memory:", GENERATION_MODE="extract", EVALUATION_TOKEN=token,
                      EVALUATION_KBS="hr", RETRIEVAL_ENGINE="baseline", QA_ALLOW_DEMO="1",
                      QA_JWT_SECRET=secrets.token_hex(32))
    from fastapi.testclient import TestClient
    from mock.task1 import app as upstream
    from backend.app.main import app
    from backend.app.schemas import EvaluationOut
    from backend.app.services import knowledge_hub as hub

    def local_client():
        return httpx.AsyncClient(transport=httpx.ASGITransport(app=upstream), base_url="http://hub.test/")

    question = "年休假需要提前几天申请？"
    with patch.object(hub, "client", local_client), TestClient(app) as api:
        report = asyncio.run(check("hr", question))
        payload = {"question": question, "kb_id": "hr"}
        headers = {"Authorization": "Bearer demo-alice"}
        reply = api.post("/api/chat", headers=headers, json=payload)
        reply.raise_for_status()
        result = reply.json()
        if result["status"] != "answered":
            raise CheckFailed("chat did not answer")
        source = api.get("/api/citations/" + result["request_id"] + "/1", headers=headers)
        source.raise_for_status()
        detail = source.json()
        if not detail.get("parent_content") or detail.get("document_version") != 1:
            raise CheckFailed("missing provenance")
        headers = {"Authorization": "Bearer " + token}
        for enabled in (True, False):
            response = api.post("/api/evaluation/query", headers=headers,
                                json={**payload, "rerank_enabled": enabled, "top_k": 5})
            response.raise_for_status()
            run = EvaluationOut.model_validate(response.json())
            if not run.attempts or not run.attempts[0].retrieved or run.rerank_enabled != enabled:
                raise CheckFailed("evaluation contract mismatch")
            if enabled and (run.answer != result["answer"] or not run.citations or
                            run.citations[0].chunk_id != detail["chunk_id"]):
                raise CheckFailed("evaluation citation mismatch")
        report.update(mode="offline", chat=result["status"], evaluation_variants=2)
        return report


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    profile = parser.add_mutually_exclusive_group()
    profile.add_argument("--offline", action="store_true")
    profile.add_argument("--course", action="store_true", help="Read the course profile (.env.course)")
    parser.add_argument("--kb", help="Local demo tenant library alias")
    parser.add_argument("--question", help="Approved test question sent to Knowledge Hub")
    parser.add_argument("--top-k", type=int, choices=range(1, 21), default=5)
    args = parser.parse_args()
    if args.course:
        os.environ["QA_PROFILE"] = "course"
    if bool(args.kb) != bool(args.question) or (args.offline and args.kb):
        parser.error("Use --offline alone or supply both --kb and --question")
    try:
        report = offline() if args.offline else asyncio.run(check(args.kb, args.question, args.top_k))
        if report is not None:
            print(json.dumps(report, ensure_ascii=False))
    except CheckFailed as exc:
        raise SystemExit(str(exc)) from None
    except httpx.HTTPStatusError as exc:
        raise SystemExit(f"HTTP {exc.response.status_code}: check service and library selection") from None
    except (httpx.HTTPError, TimeoutError, ValueError, KeyError, TypeError) as exc:
        raise SystemExit(f"Check failed ({type(exc).__name__}). Verify URL, mapping, test data and schema.") from None
