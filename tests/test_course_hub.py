"""Course routing uses the same UUID wire format as the standalone HTTP adapter."""
import asyncio
from types import SimpleNamespace
from unittest.mock import AsyncMock
from uuid import UUID, uuid4

import httpx
import pytest
from fastapi import HTTPException

from backend.app import agent, config, identity, retrieval, storage
from backend.app.api.documents import local_manager
from backend.app.schemas import Identity, SearchIn, SearchOut
from backend.app.services import course, course_search, knowledge_hub, library
from mock.task1 import KB, app as upstream


@pytest.fixture
def mapped(monkeypatch):
    monkeypatch.setattr(config, "COURSE", True)
    monkeypatch.setattr(config, "MODE", "course")
    monkeypatch.setattr(config, "AGENTIC", True)
    monkeypatch.setattr(config, "TASK1_BASES", {"demo": {"207": KB}})
    monkeypatch.setattr(knowledge_hub, "client", lambda: httpx.AsyncClient(
        transport=httpx.ASGITransport(app=upstream), base_url="http://hub.test/"))
    return Identity(tenant_id="demo", user_id="test", kb_ids=["207", "208"])


@pytest.mark.parametrize("mapping", [
    [], {"demo": []}, {"other": {"207": KB}}, {"demo": {"0207": KB}}, {"demo": {"hr": KB}},
    {"demo": {"207": None}}, {"demo": {"207": "7"}}, {"demo": {"2147483648": KB}},
])
def test_course_rejects_invalid_map(mapping):
    with pytest.raises(ValueError):
        config.validate_hub("http://hub.test", mapping, course=True)


def test_course_url_and_scope(mapped):
    config.validate_hub("http://hub.test:8010", config.TASK1_BASES, course=True)
    for url in ("file:///bad", "http://user@hub.test", "http://hub.test?q=1", "http://hub.test:99999"):
        with pytest.raises(ValueError):
            config.validate_hub(url, config.TASK1_BASES, course=True)
    assert config.course_hub_id("other", "207") is None
    assert config.course_hub_id("demo", "208") is None
    assert config.course_hub_id("demo", "207") == KB


def test_local_and_mapped_routing_never_mix(mapped, monkeypatch):
    local = AsyncMock(return_value=SearchOut(request_id="r", bm25=[], vector=[]))
    monkeypatch.setattr(course_search, "search", local)
    req = SearchIn(request_id="r", user_id="test", tenant_id="demo",
                   kb_id="208", query="年假提前几天申请", top_k=3)
    asyncio.run(retrieval.retrieve(req))
    local.assert_awaited_once_with(req)
    local.reset_mock()
    req = req.model_copy(update={"kb_id": "207"})
    hits = asyncio.run(retrieval.retrieve(req))
    assert hits.vector and hits.bm25
    assert all(h.kb_id == "207" and UUID(h.doc_id) and UUID(h.chunk_id) for h in hits.vector + hits.bm25)
    monkeypatch.setattr(retrieval, "remote_search", AsyncMock(side_effect=httpx.ConnectError("offline")))
    with pytest.raises(httpx.ConnectError):
        asyncio.run(retrieval.retrieve(req))
    local.assert_not_awaited()


def test_exact_table_and_document_management_respect_mapping(mapped, monkeypatch):
    local = AsyncMock(side_effect=AssertionError("local rows must not be read"))
    monkeypatch.setattr(library, "rows", local)
    work = agent.Work({"actor": mapped, "kb_id": "207", "request_id": "r"},
                      online=False, tasks=["ERR-123 红灯闪烁"], pending=[0])
    asyncio.run(agent.retrieve(work))
    assert work.batches[0][0] is not None
    actor = SimpleNamespace(tenant="demo")
    with pytest.raises(HTTPException) as exc:
        asyncio.run(local_manager("207", actor))
    assert exc.value.status_code == 409
    assert asyncio.run(local_manager("208", actor)) is actor


def test_mapped_chat_history_and_evaluation(client, mapped, monkeypatch):
    monkeypatch.setitem(identity.DEMO, "demo-alice", mapped)
    monkeypatch.setattr(course, "new_session", AsyncMock())
    record = AsyncMock()
    monkeypatch.setattr(course, "record", record)
    ask = {"kb_id": "207", "question": "年假提前几天申请？"}
    result = client.post("/api/chat", json=ask).json()
    assert result["status"] == "answered" and result["citations"]
    assert record.await_args.args[1]["_hub_base"] == KB
    sid, rid = result["session_id"], result["request_id"]
    history = client.get(f"/api/sessions/{sid}/messages").json()[0]["result"]
    assert history == result and "_hub_base" not in history
    path = f"/api/citations/{rid}/1"
    detail = client.get(path, params={"context": True}).json()
    assert detail["parent_content"] and detail["document_version"] == 1
    assert client.get(f"/api/requests/{rid}").json()["search"] == "http"
    assert client.portal.call(storage.recent_context, sid, KB)
    assert not client.portal.call(storage.recent_context, sid, None)

    monkeypatch.setattr(config, "EVALUATION_TOKEN", "evaluation-test")
    monkeypatch.setattr(config, "EVALUATION_KBS", ("207",))
    monkeypatch.setattr(course, "catalog", AsyncMock(return_value=[{"id": 207}]))
    headers = {"Authorization": "Bearer evaluation-test"}
    report = client.post("/api/evaluation/query", headers=headers, json=ask).json()
    assert report["search"] == "http"
    assert report["citations"][0]["chunk_id"] == detail["chunk_id"]
    assert any(c["chunk_id"] == detail["chunk_id"] for c in report["attempts"][0]["retrieved"])
    monkeypatch.setattr(course, "catalog", AsyncMock(return_value=[]))
    assert client.post("/api/evaluation/query", headers=headers, json=ask).status_code == 403

    for mapping in ({}, {"demo": {"207": str(uuid4())}}):
        monkeypatch.setattr(config, "TASK1_BASES", mapping)
        assert client.get(path).status_code == 409
        redacted = client.get(f"/api/sessions/{sid}/messages").json()[0]["result"]
        assert redacted["status"] == "refused" and not redacted["citations"]


def test_all_course_scopes_retrieve_from_hub_without_local_reads(mapped, monkeypatch):
    ids = ["206", "207", "208"]
    mapping = {k: str(uuid4()) for k in ids}
    monkeypatch.setattr(config, "BGE_COURSE", True)
    monkeypatch.setattr(config, "TASK1_BASES", {"demo": mapping})
    monkeypatch.setattr(library, "rows", AsyncMock(side_effect=AssertionError("unexpected local retrieval")))
    seen = set()

    async def remote(req):
        seen.add(knowledge_hub.mapped(req.tenant_id, req.kb_id))
        return SearchOut(request_id=req.request_id, bm25=[], vector=[])

    monkeypatch.setattr(retrieval, "remote_search", remote)
    actor = Identity(tenant_id="demo", user_id="test", kb_ids=ids)
    work = agent.Work({"actor": actor, "kb_id": "__all__", "scopes": ids, "request_id": "r"},
                      online=False, tasks=["年假提前几天申请？"], pending=[0])
    asyncio.run(agent.retrieve(work))
    assert seen == set(mapping.values())
