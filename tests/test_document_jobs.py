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
        async def revoke():
            # Demotion removes document administration even though the library remains readable.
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


def test_admin_document_reader(client, upload_target):
    url, auth, set_role = upload_target
    sample = "开头。" + "培训安排。" * 160 + "登录密码：secret123\n正文末尾。"
    result = send(client, url, auth, "完整文档.txt", sample)
    assert result.status_code == 202
    item, = client.get(url, headers=auth).json()["items"]
    assert item["chunk_count"] > 1
    key = item["id"]
    path = f"{url}/{key}/content"
    reply = client.get(path, headers=auth)
    assert reply.status_code == 200 and reply.headers["cache-control"] == "no-store"
    doc = reply.json()
    assert doc["name"] == "完整文档.txt" and doc["source"] == "chunks" and doc["id"] == key
    assert doc["text"].startswith("开头。") and doc["text"].endswith("正文末尾。")
    assert doc["text"].count("培训安排。") == 160
    assert "secret123" not in doc["text"] and "[已隐藏]" in doc["text"]
    assert client.get(path).status_code in (401, 403)
    assert client.get(f"/api/knowledge-bases/hr/documents/{key}/content", headers=auth).status_code == 404
    client.portal.call(set_role, "employee")
    assert client.get(path, headers=auth).status_code == 403
    client.portal.call(set_role, "admin")
    assert client.delete(f"{url}/{key}", headers=auth).status_code == 204
    assert client.get(path, headers=auth).status_code == 404


def test_course_read_prefers_parsed_text_and_skips_duplicate_parents(client, monkeypatch):
    from backend.app.services import course_search
    parsed = {"name": "制度", "parsed_text": "原文\n登录密码：pass1234"}
    parts = [{"chunk_type": kind, "content": content} for kind, content in
             [("父块", "全文"), ("子块", "开头"), ("子块", "结尾")]]

    async def select(sql, *args):
        assert args in [("207", "129"), ("207", "129", "207", "129")]
        if "parsed_text" in sql:
            return [parsed]
        assert "ORDER BY c.chunk_index,c.id" in sql
        return parts

    monkeypatch.setattr(course_search, "rows", select)
    monkeypatch.setattr(config, "COURSE", True)
    fetch = client.portal.call
    result = fetch(library.document_content, "demo", "207", "129")
    assert result["source"] == "parsed" and result["text"] == "原文\n登录密码：[已隐藏]"
    parsed["parsed_text"] = None
    assert fetch(library.document_content, "demo", "207", "129")["text"] == "开头\n\n结尾"
    assert fetch(course_search.document_text, "other", "207", "129") is None
    assert fetch(course_search.document_text, "demo", "207", "129x") is None


def test_hub_admin_reader_is_scoped_and_read_only(client, upload_target, monkeypatch):
    from uuid import uuid4
    import httpx
    from backend.app.services import knowledge_hub

    url, admin_headers, set_role = upload_target
    local = url.split("/")[3]
    base, key = str(uuid4()), str(uuid4())
    row = dict(id=key, knowledge_base_id=base, title="上游文档", total_chunks=3,
               content="正文。登录密码：abcd1234", status="completed", file_path="PRIVATE_PATH")
    calls = []

    def upstream(request):
        calls.append(request.url.path)
        assert "token" not in request.headers and "authorization" not in request.headers
        if request.url.path == f"/knowledge/bases/{base}/documents":
            return httpx.Response(200, json=[row])
        assert request.url.path == f"/knowledge/documents/{key}"
        return httpx.Response(200, json=row)

    monkeypatch.setattr(config, "course_hub_id", lambda tenant, kb: base if kb == local else None)
    monkeypatch.setattr(knowledge_hub, "client", lambda: httpx.AsyncClient(
        transport=httpx.MockTransport(upstream), base_url="http://hub.test/"))
    info = client.get("/api/knowledge-bases/managed", headers=admin_headers).json()
    assert next(i for i in info if i["id"] == local)["from_hub"]
    index = client.get(url, headers=admin_headers)
    assert index.json()["items"][0]["chunk_count"] == 3
    assert "PRIVATE_PATH" not in index.text and "abcd1234" not in index.text
    path = f"{url}/{key}"
    assert client.get(path, headers=admin_headers).json()["id"] == key
    assert client.get(path + "/content", headers=admin_headers).json()["text"] == "正文。登录密码：[已隐藏]"
    assert client.delete(path, headers=admin_headers).status_code == 409
    assert send(client, url, admin_headers).status_code == 409
    assert client.get(url + "/invalid/content", headers=admin_headers).status_code == 404
    row["knowledge_base_id"] = str(uuid4())
    assert client.get(path + "/content", headers=admin_headers).status_code == 404
    assert client.get(url, headers=admin_headers).status_code == 502
    client.portal.call(set_role, "employee")
    calls.clear()
    assert client.get(path + "/content", headers=admin_headers).status_code == 403
    assert not calls
