from backend.app.accounts import Account


def test_us33_roles(client):
    def signup(name):
        data = {"username": name, "password": "test-password"}
        uid = client.post("/api/auth/register", json=data).json()["id"]
        token = client.post("/api/auth/login", json=data).json()["access_token"]
        return uid, {"Authorization": "Bearer " + token}

    aid, admin = signup("role-admin")
    uid, employee = signup("role-worker")
    oid, outside = signup("role-outside")

    async def setup():
        await Account.filter(id=aid).update(role="admin")
        await Account.filter(id=oid).update(role="admin", tenant="other")

    client.portal.call(setup)

    def change(headers, target, role):
        return client.patch(f"/api/users/{target}/role", headers=headers, json={"role": role})

    assert client.get("/api/users").status_code == 401
    assert client.get("/api/users", headers=employee).status_code == 403
    assert change(employee, uid, "admin").status_code == 403
    assert change(admin, oid, "employee").status_code == 404
    assert change(admin, aid, "employee").status_code == 409
    assert change(admin, uid, "root").status_code == 422
    rows = [client.get(f"/api/users?page={p}&size=1", headers=admin).json() for p in (1, 2)]
    assert all(r["total"] == 2 for r in rows)
    assert [r["items"][0]["id"] for r in rows] == [aid, uid]
    assert set(rows[0]["items"][0]) == {"id", "username", "role"}
    assert change(admin, uid, "admin").json()["role"] == "admin"
    assert change(employee, aid, "employee").status_code == 200
    assert client.get("/api/users", headers=admin).status_code == 403
    assert change(employee, uid, "employee").status_code == 409
