"""US01/US03: verify the HTTP boundary with offline demo identities."""
import pytest

from backend.app import identity, storage


@pytest.mark.parametrize("path", ["/api/chat", "/api/chat/stream"])
@pytest.mark.parametrize("credential", ["", "Bearer expired", "Basic invalid"])
def test_invalid_credentials_stop_before_session(client, monkeypatch, path, credential):
    async def unexpected(*args, **kwargs):
        pytest.fail("Unauthenticated request reached session preparation")

    monkeypatch.setattr(storage, "prepare", unexpected)
    response = client.post(path, headers={"Authorization": credential},
                           json={"question": "年假怎么请", "kb_id": "hr"})
    assert response.status_code == 401


@pytest.mark.parametrize("case", ["other_owner", "other_tenant", "revoked"])
def test_history_and_citations_require_current_access(client, monkeypatch, case):
    question = {"question": "年假怎么请", "kb_id": "hr"}
    reply = client.post("/api/chat", json=question)
    assert reply.status_code == 200
    result = reply.json()
    sid = result["session_id"]
    messages = f"/api/sessions/{sid}/messages"
    citation = f"/api/citations/{result['request_id']}/1"
    assert client.get(messages).status_code == 200
    assert client.get(citation).status_code == 200

    # Change exactly one permission dimension, keeping the other two identical.
    change = {"other_owner": {"user_id": "bob"},
              "other_tenant": {"tenant_id": "other"},
              "revoked": {"kb_ids": ["fixture"]}}[case]
    actor = identity.DEMO["demo-alice"].model_copy(update=change)
    monkeypatch.setitem(identity.DEMO, "demo-alice", actor)
    assert sid not in {row["id"] for row in client.get("/api/sessions").json()}
    assert client.get(messages).status_code == 404
    assert client.delete(f"/api/sessions/{sid}").status_code == 404
    assert client.portal.call(storage.Session.filter(id=sid).exists)
    assert client.get(citation).status_code == 404
    for path in ("/api/chat", "/api/chat/stream"):
        response = client.post(path, json={**question, "session_id": sid})
        assert response.status_code == (403 if case == "revoked" else 404)
