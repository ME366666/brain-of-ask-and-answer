"""E: US37 / US39. Exercise the HTTP API and hold real background tasks at each stage."""
import secrets
from concurrent.futures import ThreadPoolExecutor
from threading import Event

import pytest

from backend.app import accounts, config
from backend.app.services import library


@pytest.fixture
def upload_target(client, monkeypatch):
    monkeypatch.setattr(config, "RETRIEVAL_ENGINE", "baseline")
    user = {"username": "upload-" + secrets.token_hex(5), "password": "tests-only-123"}
    uid = client.post("/api/auth/register", json=user).json()["id"]

    async def set_role(role):
        await accounts.Account.filter(id=uid).update(role=role)

    client.portal.call(set_role, "admin")
    auth = {"Authorization": "Bearer " + client.post("/api/auth/login", json=user).json()["access_token"]}
    kb = client.post("/api/knowledge-bases", headers=auth, json={"name": "临时库"}).json()["id"]
    return f"/api/knowledge-bases/{kb}/documents", auth, set_role


def send(client, url, auth, name="培训.md", content="安全培训每年安排三次。"):
    return client.post(url + "?background=true", headers=auth, files={"file": (name, content.encode())})


def test_visible_stages_and_isolation(client, upload_target, monkeypatch):
    url, auth, _ = upload_target
    started, release = [Event(), Event()], [Event(), Event()]

    def hold(func, i):
        def wrapped(*args, **kwargs):
            started[i].set()
            assert release[i].wait(10)
            return func(*args, **kwargs)
        return wrapped

    monkeypatch.setattr(library, "parse_document", hold(library.parse_document, 0))
    monkeypatch.setattr(library, "index_chunks", hold(library.index_chunks, 1))
    with ThreadPoolExecutor(1) as pool:
        response = pool.submit(send, client, url, auth)
        try:
            for i, stage in enumerate(("parsing", "indexing")):
                assert started[i].wait(8)
                item, = client.get(url, headers=auth).json()["items"]
                assert item["status"] == stage and item["chunk_count"] == 0
                detail = url + "/" + item["id"]
                assert client.get(detail, headers=auth).json() == item
                assert client.get("/api/knowledge-bases/hr/documents/" + item["id"], headers=auth).status_code == 404
                assert client.get(detail).status_code in (401, 403)
                assert not client.portal.call(library.rows, "demo", url.split("/")[3])
                release[i].set()
        finally:
            for signal in release:
                signal.set()
        assert response.result().json()["id"] == item["id"]
    assert client.get(detail, headers=auth).json()["status"] == "ready"


@pytest.mark.parametrize("failure", ["index_failed", "invalid_document", "access_revoked"])
def test_failed_jobs_never_publish(client, upload_target, monkeypatch, failure):
    url, auth, set_role = upload_target
    if failure == "index_failed":
        def error(*args):
            raise RuntimeError("private detail")
        monkeypatch.setattr(library, "index_chunks", error)
    if failure == "access_revoked":
        from backend.app.accounts import Membership
        async def revoke():
            await Membership.filter(kb_id=url.split("/")[3]).delete()
            await set_role("employee")
        def finish(*args):
            client.portal.call(revoke)
        monkeypatch.setattr(library, "index_chunks", finish)
    name = "broken.docx" if failure == "invalid_document" else "test.txt"
    reply = send(client, url, auth, name)
    assert reply.status_code == 202 and reply.json()["status"] == "parsing"
    detail = url + "/" + reply.json()["id"]
    if failure == "access_revoked":
        assert client.get(detail, headers=auth).status_code == 403
        client.portal.call(set_role, "admin")
    item = client.get(detail, headers=auth)
    assert item.json()["status"] == "failed" and item.json()["error_code"] == failure
    assert "private detail" not in item.text and "安全培训" not in item.text
    assert not client.portal.call(library.rows, "demo", url.split("/")[3])
    assert client.delete(detail, headers=auth).status_code == 204
    assert client.get(detail, headers=auth).status_code == 404


def test_invalid_upload_has_no_job(client, upload_target):
    url, auth, _ = upload_target
    assert send(client, url, auth, name="a.exe").status_code == 415
    assert send(client, url, auth, content="").status_code == 422
    assert client.get(url, headers=auth).json()["total"] == 0
