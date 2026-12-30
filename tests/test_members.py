"""The catalog is tenant-wide. Reading never implies administrative privileges."""
from backend.app import accounts, config
from backend.app.main import app


def test_shared_catalog_without_member_routes(client):
    def signup(name):
        body = {"username": name, "password": "test-password"}
        uid = client.post("/api/auth/register", json=body).json()["id"]
        token = client.post("/api/auth/login", json=body).json()["access_token"]
        return uid, {"Authorization": "Bearer " + token}

    aid, admin = signup("catalog-admin")
    uid, employee = signup("catalog-employee")
    oid, other = signup("other-tenant")

    async def setup():
        await accounts.Account.filter(id=aid).update(role="admin")
        await accounts.Account.filter(id=uid).update(kb_ids=["sandbox"])
        await accounts.Account.filter(id=oid).update(tenant="other")

    client.portal.call(setup)
    root = "/api/knowledge-bases"
    assert not any("/members/" in path for path in app.openapi()["paths"])
    assert client.get("/api/auth/me", headers=other).json()["kb_ids"] == ["sandbox"]
    assert client.get("/api/auth/me", headers=employee).json()["kb_ids"] == ["enterprise", "fixture", "hr"]
    assert client.get(root + "/hr/documents", headers=employee).status_code == 403
    assert client.post(root + "/hr/documents", headers=employee, files={"file": ("doc.txt", b"test")}).status_code == 403

    question = dict(kb_id="__all__", mode="extract", question="年假提前几天申请？")
    sid = client.post("/api/chat", json=question, headers=employee).json()["session_id"]
    from backend.app.storage import Session

    async def legacy():
        await Session.filter(id=sid).update(kb_id="all:" + "0" * 64)

    client.portal.call(legacy)
    item = client.post(root, headers=admin, json={"name": "自动共享"}).json()
    kb = item["id"]
    assert kb in client.get("/api/auth/me", headers=employee).json()["kb_ids"]
    assert kb not in client.get("/api/auth/me", headers=other).json()["kb_ids"]
    followup = client.post("/api/chat", json=dict(question, session_id=sid), headers=employee)
    assert followup.json()["session_id"] == sid
    assert client.get("/api/sessions/" + sid + "/messages", headers=admin).status_code == 404
    _, newcomer = signup("catalog-newcomer")
    assert kb in client.get("/api/auth/me", headers=newcomer).json()["kb_ids"]
    path = f"{root}/{kb}"
    assert client.delete(path, headers=employee).status_code == 403
    assert client.delete(path, headers=admin).status_code == 204
    assert kb not in client.get("/api/auth/me", headers=newcomer).json()["kb_ids"]


def test_course_enabled_catalog_intersection(client, monkeypatch):
    from backend.app.models.knowledge_base import KnowledgeBase
    from backend.app.services import course, knowledge_bases

    async def catalog():
        return [{"id": 100}, {"id": 101}, {"id": 103}]

    async def seed():
        for key in ("100", "101", "102", "103"):
            await KnowledgeBase.create(id=key, name=key, tenant="other" if key == "101" else "demo",
                                       description="", created_by="1")
        await KnowledgeBase.filter(id="103").update(retired_at=course.now())

    client.portal.call(seed)
    monkeypatch.setattr(config, "COURSE", True)
    monkeypatch.setattr(knowledge_bases, "BUILTINS", {})
    monkeypatch.setattr(course, "catalog", catalog)
    assert client.portal.call(knowledge_bases.shared_ids, "demo") == ["100"]
