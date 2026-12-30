import jwt
from backend.app import accounts


def test_account_lifecycle(client, monkeypatch):
    data = {"username": "TestUser", "password": "test-only-password"}
    post = client.post
    register = "/api/auth/register"
    login = "/api/auth/login"
    me = "/api/auth/me"
    assert post(register, json={**data, "role": "admin"}).status_code == 422
    invalid = post(register, json={**data, "password": "short"})
    assert invalid.status_code == 422 and "short" not in invalid.text
    created = post(register, json=data)
    assert created.status_code == 201
    assert len(created.json()["id"]) == 6 and created.json()["id"].isdecimal()
    assert set(created.json()) == {"id", "username", "role"}
    assert created.json()["role"] == "employee"
    assert post(register, json=data).status_code == 409
    assert post(login, json={**data, "password": "wrong-password"}).status_code == 401

    def signin():
        r = post(login, json=data)
        assert r.status_code == 200, r.text
        return {"Authorization": "Bearer " + r.json()["access_token"]}

    first, second = signin(), signin()
    assert client.get(me, headers=first).json()["id"] == created.json()["id"]
    assert {b["id"] for b in client.get("/api/knowledge-bases", headers=first).json()} == {"hr", "fixture", "enterprise"}
    assert post("/api/chat", headers=first, json={"kb_id": "hr", "question": "申请"}).status_code == 200
    raw = first["Authorization"].split()[1]
    payload = jwt.decode(raw, accounts.SECRET, algorithms=["HS256"])
    expired = jwt.encode({**payload, "exp": 1}, accounts.SECRET, algorithm="HS256")
    assert client.get(me, headers={"Authorization": "Bearer " + expired}).status_code == 401
    assert post("/api/auth/logout", headers=first).status_code == 204
    assert client.get("/api/sessions", headers=first).status_code == 401
    assert client.get(me, headers=second).status_code == 200
    monkeypatch.setattr(accounts, "ALLOW_DEMO", False)
    assert client.get("/api/sessions").status_code == 401
    assert client.get("/api/sessions", headers=second).status_code == 200


def test_course_ids_keep_original_session_key(monkeypatch):
    from backend.app.api.auth import Profile
    monkeypatch.setattr(accounts.config, "COURSE", True)
    for uid, expected in [("4", "000004"), ("100005", "100005")]:
        assert Profile(id=uid, username="staff", role="employee").id == expected


def test_number_collision_retries(client, monkeypatch):
    from backend.app.api import auth
    values = iter([301, 301, 302])
    monkeypatch.setattr(auth.secrets, "randbelow", lambda _: next(values))
    for name, expected in [("first", "100301"), ("second", "100302")]:
        res = client.post("/api/auth/register", json={"username": name, "password": "test-only-password"})
        assert res.json()["id"] == expected
