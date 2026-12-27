import os
import sqlite3
from uuid import uuid4

import numpy as np
import pytest

from backend.app import config
from backend.app.ai import local, neural, vector_store
from backend.app.schemas import SearchIn


def test_persistence(monkeypatch):
    calls = []
    def embed(docs):
        calls.append(len(docs))
        return np.eye(len(docs), neural.DIM, dtype=np.float32)

    monkeypatch.setattr(neural, "passages", embed)
    docs = local.CORPUS[:2]
    scope = ("demo", "hr", neural.VERSION)
    version = vector_store.snapshot(docs)
    for _ in range(2):
        result = vector_store.sqlite_matrix(scope, version, docs)
        assert result.shape == (2, 512)
    assert calls == [2]
    vector_store.sqlite_matrix(("other", "hr", neural.VERSION), version, docs)
    changed = [docs[0].model_copy(update={"text": "新制度"}), docs[1]]
    vector_store.sqlite_matrix(scope, vector_store.snapshot(changed), changed)
    assert len(calls) == 3
    db = sqlite3.connect(config.LOCAL_CORPUS.with_name("bge-vectors.sqlite3"))
    with db:
        db.execute("UPDATE embeddings SET vectors=x'00'")
    db.close()
    vector_store.sqlite_matrix(scope, version, docs)
    assert len(calls) == 4


@pytest.mark.skipif(not os.getenv("QA_TEST_PG"), reason="requires isolated pgvector test DB")
def test_postgres(monkeypatch):
    monkeypatch.setattr(config, "VECTOR_DSN", os.environ["QA_TEST_PG"])
    monkeypatch.setattr(config, "RETRIEVAL_ENGINE", "bge")
    tenant = uuid4().hex
    req = SearchIn(request_id="t", tenant_id=tenant, kb_id="hr", user_id="trial", query="婚假几天")
    docs = [c.model_copy(update={"tenant_id": tenant}) for c in local.CORPUS]
    monkeypatch.setattr(config, "VECTOR_STORE", "sqlite")
    expected = local.search(req, docs).vector
    monkeypatch.setattr(config, "VECTOR_STORE", "pgvector")
    for _ in range(2):
        hits = local.search(req, docs).vector
        assert hits[0].chunk_id == "hr-12"
        assert [h.chunk_id for h in hits] == [h.chunk_id for h in expected]
        assert np.allclose([h.score for h in hits], [h.score for h in expected], atol=1e-5)
    kept = [c for c in docs if c.chunk_id != "hr-12"]
    assert all(h.chunk_id != "hr-12" for h in local.search(req, kept).vector)

def test_extra_cases_end_to_end(client):
    import csv
    with (config.ROOT / "tests/retrieval_extra.csv").open(encoding="utf8") as f:
        for case in csv.DictReader(f):
            if config.RETRIEVAL_ENGINE != "bge" and case["chunk"]:
                continue
            result = client.post("/api/chat", json={"question": case["question"], "kb_id": "hr"}).json()
            assert result["status"] == ("answered" if case["chunk"] else "refused"), case
            assert [c["chunk_id"] for c in result["citations"]] == (
                [case["chunk"]] if case["chunk"] else []), case
