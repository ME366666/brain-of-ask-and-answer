from functools import partial

from backend.app.accounts import Account, Membership


def test_memberships(client):
    def signup(name):
        body = {"username": name, "password": "test-password"}
        uid = client.post("/api/auth/register", json=body).json()["id"]
        token = client.post("/api/auth/login", json=body).json()["access_token"]
        return uid, {"Authorization": "Bearer " + token}

    async def update(uid, **changes):
        await Account.filter(id=uid).update(**changes)

    aid, admin = signup("library-admin")
    uid, reader = signup("library-reader")
    mid, manager = signup("library-manager")
    oid, _ = signup("outside")
    client.portal.call(partial(update, aid, role="admin"))
    client.portal.call(partial(update, oid, tenant="other"))
    base = "/api/knowledge-bases"
    path = base + "/hr/members/"
    read = {"permission": "read"}
    assert client.put(path + uid, headers=reader, json=read).status_code == 403
    assert client.put(path + oid, headers=admin, json=read).status_code == 404
    assert client.put(base + "/sandbox/members/" + uid, headers=admin, json=read).status_code == 404
    assert client.put(path + mid, headers=admin, json={"permission": "manage"}).status_code == 422

    # Old management grants retain read access but cannot substitute for the admin role.
    async def legacy_grant():
        await Membership.create(account_id=mid, tenant="demo", kb_id="hr", permission="manage")

    client.portal.call(legacy_grant)
    assert client.get("/api/chat/access", headers=manager).json()["ready"]
    assert client.get(base + "/hr/documents", headers=manager).status_code == 403
    assert client.post(base + "/hr/documents", headers=manager, files={"file": ("doc.txt", b"test")}).status_code == 403
    assert client.put(path + uid, headers=manager, json=read).status_code == 403
    for _ in range(2):
        assert client.put(path + uid, headers=admin, json=read).status_code == 200
    assert client.get("/api/auth/me", headers=reader).json()["kb_ids"] == ["hr"]
    assert client.get(base, headers=reader).json()[0]["id"] == "hr"
    assert client.delete(path + mid, headers=reader).status_code == 403
    body = {"question": "年假怎么请", "kb_id": "hr"}
    result = client.post("/api/chat", headers=reader, json=body).json()
    history = "/api/sessions/" + result["session_id"] + "/messages"
    cite = "/api/citations/" + result["request_id"] + "/1"
    for url in (history, cite):
        assert client.get(url, headers=reader).status_code == 200
    assert client.delete(path + uid, headers=manager).status_code == 403
    assert client.delete(path + uid, headers=admin).status_code == 204
    assert client.get(base, headers=reader).json() == []
    for url in (history, cite):
        assert client.get(url, headers=reader).status_code == 404
    for url in ("/api/chat", "/api/chat/stream"):
        assert client.post(url, headers=reader, json=body).status_code == 403
