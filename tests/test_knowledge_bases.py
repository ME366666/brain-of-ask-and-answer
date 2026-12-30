from backend.app.accounts import Account
from backend.app.models.knowledge_base import KnowledgeBase

BASE = "/api/knowledge-bases"


def test_catalog_lifecycle(client):
    def signup(name):
        body = {"username": name, "password": "offline-test-only"}
        uid = client.post("/api/auth/register", json=body).json()["id"]
        token = client.post("/api/auth/login", json=body).json()["access_token"]
        return uid, {"Authorization": "Bearer " + token}

    aid, admin = signup("kb-owner")
    _, employee = signup("kb-reader")
    oid, outside = signup("kb-outside")

    async def setup():
        await Account.filter(id=aid).update(role="admin")
        await Account.filter(id=oid).update(role="admin", tenant="other")

    client.portal.call(setup)
    data = {"name": " 项目资料 ", "description": "第一版"}
    assert client.post(BASE, headers=employee, json=data).status_code == 403
    assert client.get(BASE + "/managed", headers=employee).status_code == 403
    assert client.post(BASE, headers=admin, json={"name": " "}).status_code == 422
    created = client.post(BASE, headers=admin, json=data)
    assert created.status_code == 201, created.text
    row = created.json()
    assert row["name"] == "项目资料"
    def catalog(headers):
        return {item["id"]: item for item in client.get(BASE, headers=headers).json()}

    assert catalog(admin)[row["id"]] == catalog(employee)[row["id"]] == row
    assert row["id"] not in catalog(outside)
    assert client.get(BASE + "/managed", headers=outside).json() == []
    url = BASE + "/" + row["id"]
    body = {"question": "年假怎么请", "kb_id": row["id"]}
    assert client.post("/api/chat", headers=employee, json=body).status_code == 200
    assert client.post("/api/chat", headers=outside, json=body).status_code == 403
    for bad in ({}, {"name": None}, {"tenant": "other"}, {"name": " "}):
        assert client.patch(url, headers=admin, json=bad).status_code == 422
    assert client.patch(url, headers=outside, json=data).status_code == 404
    edited = client.patch(url, headers=admin, json={"name": "制度库"}).json()
    assert edited == {**row, "name": "制度库"}
    assert catalog(employee)[row["id"]] == edited
    assert client.delete(url, headers=outside).status_code == 404
    assert client.delete(url, headers=employee).status_code == 403
    assert client.delete(BASE + "/hr", headers=admin).status_code == 404
    assert client.delete(url, headers=admin).status_code == 204
    assert client.get(BASE + "/managed", headers=admin).json() == []
    for headers in (admin, employee):
        assert row["id"] not in catalog(headers)
        for path in ("/api/chat", "/api/chat/stream"):
            assert client.post(path, headers=headers, json=body).status_code == 403

    async def pending():
        return await KnowledgeBase.filter(id=row["id"], cleanup_pending=True).exists()

    assert client.portal.call(pending)
