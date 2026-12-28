import copy
import secrets

import pytest

from backend.app import config
from backend.app.ai.mock_search import CORPUS
from scripts.audit_export import checked_result


def test_export_rejects_untrusted_fields(client, monkeypatch):
    token = secrets.token_urlsafe()
    monkeypatch.setattr(config, "EVALUATION_TOKEN", token)
    monkeypatch.setattr(config, "EVALUATION_KBS", ["hr"])
    req = dict(kb_id="hr", question="年休假需要提前几天申请？", top_k=5)
    reply = client.post("/api/evaluation/query", json=req,
                        headers={"Authorization": "Bearer " + token})
    raw = reply.json()
    sources = {(c.kb_id, c.doc_id, c.chunk_id): c.text for c in CORPUS}
    assert raw["status"] == "answered" and token not in reply.text
    assert checked_result(raw, req, sources) == raw
    for key, value in [("api_key", token), ("draft", "text"), ("kb_id", "sandbox"),
                       ("previous_question", "private"), ("answer", "draft")]:
        with pytest.raises(ValueError):
            checked_result({**raw, key: value}, req, sources)
    for key, value in [("rank", 5), ("doc_id", "foreign")]:
        changed = copy.deepcopy(raw)
        changed["attempts"][0]["retrieved"][0][key] = value
        with pytest.raises((KeyError, ValueError)):
            checked_result(changed, req, sources)
    bad = copy.deepcopy(raw)
    bad["citations"][0]["text"] = "wrong source"
    with pytest.raises(ValueError):
        checked_result(bad, req, sources)
    with pytest.raises(ValueError):
        checked_result({**raw, "status": "refused", "answer": "unverified", "citations": []},
                       req, sources)
