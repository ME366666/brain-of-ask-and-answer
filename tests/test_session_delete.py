"""Session deletion must also remove replay, feedback and trace data."""
import pytest
from fastapi import HTTPException

from backend.app import storage
from backend.app.models.document import Feedback
from backend.app.schemas import Result, Trace
from backend.app.services.chat import interrupted

QUESTION = {"question": "年假怎么请", "kb_id": "hr"}


def test_delete_only_selected_session(client):
    first = client.post("/api/chat", json=QUESTION).json()
    sid = first["session_id"]
    url = f"/api/sessions/{sid}"
    followup = {**QUESTION, "session_id": sid}
    second = client.post("/api/chat", json=followup).json()
    kept = client.post("/api/chat", json=QUESTION).json()
    ids = [first["request_id"], second["request_id"]]
    for rid in ids + [kept["request_id"]]:
        assert client.put(f"/api/requests/{rid}/feedback", json={"rating": "up"}).status_code == 200

    async def related():
        return (await storage.Turn.filter(request_id__in=ids).count(),
                await Feedback.filter(request_id__in=ids).count(),
                await storage.RunLog.all().count())

    assert client.delete(url, headers={"Authorization": ""}).status_code == 401
    assert client.delete(url, headers={"Authorization": "Bearer demo-bob"}).status_code == 404
    turns, feedback, logs = client.portal.call(related)
    assert turns == feedback == 2
    assert client.delete(url).status_code == 204
    assert client.portal.call(related) == (0, 0, logs - 2)
    assert client.delete(url).status_code == 404
    assert client.get(url + "/messages").status_code == 404
    assert client.post("/api/chat", json=followup).status_code == 404
    for rid in ids:
        assert client.get(f"/api/citations/{rid}/1").status_code == 404
        assert client.get(f"/api/requests/{rid}").status_code == 404
        assert client.put(f"/api/requests/{rid}/feedback", json={"rating": "down"}).status_code == 404
    assert sid not in {s["id"] for s in client.get("/api/sessions").json()}
    other = client.get(f"/api/sessions/{kept['session_id']}/messages").json()
    assert other[0]["rating"] == "up"
    assert client.get(f"/api/citations/{kept['request_id']}/1").status_code == 200


def test_late_write_cannot_restore_deleted_session(client):
    reply = client.post("/api/chat", json=QUESTION).json()
    sid = reply["session_id"]
    result = Result.model_validate(reply)
    trace = Trace.model_validate(client.get(f"/api/requests/{result.request_id}").json())
    assert client.delete(f"/api/sessions/{sid}").status_code == 204
    with pytest.raises(HTTPException) as failure:
        client.portal.call(storage.save, QUESTION["question"], result, trace)
    assert failure.value.status_code == 404
    client.portal.call(interrupted, {**QUESTION, **reply})
    assert client.get(f"/api/sessions/{sid}/messages").status_code == 404


def test_delete_failure_rolls_back_feedback(client, monkeypatch):
    result = client.post("/api/chat", json=QUESTION).json()
    url = "/api/sessions/" + result["session_id"]
    vote = f"/api/requests/{result['request_id']}/feedback"
    assert client.put(vote, json={"rating": "up"}).status_code == 200

    async def fail_delete(self):
        raise HTTPException(409, "删除失败")

    monkeypatch.setattr(storage.Session, "delete", fail_delete)
    assert client.delete(url).status_code == 409
    assert client.get(url + "/messages").json()[0]["rating"] == "up"
