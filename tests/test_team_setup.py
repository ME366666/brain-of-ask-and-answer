import asyncio
import json

from dotenv import dotenv_values
import pytest

from backend.app.ai.demo_vectors import features
from backend.app import config
from backend.app.schemas import SearchIn, Chunk
from backend.app.services import course_search
from scripts.course_setup import prepare
from scripts.team_seed import SOURCE


def test_seed_is_fresh_and_repeatable(tmp_path):
    envs = []
    for name in ["一号 副本", "two"]:
        root = tmp_path / name
        prepare(root=root, demo=True)
        env = dotenv_values(root / ".env.course")
        assert env["COURSE_ONLINE"] == "0" and not env["DASHSCOPE_API_KEY"]
        assert env["COURSE_DEMO_VECTORS"] == "1"
        assert env["QA_COURSE_GENERATION"] == "auto" and "QA_DEEPSEEK_KBS" not in env
        assert env["SEARCH_MODE"] == "course" and json.loads(env["TASK1_KB_MAP"]) == {}
        assert env["TASK1_URL"] == "http://127.0.0.1:8010"
        envs.append(env)
        before = {p: p.read_bytes() for p in root.rglob("*") if p.is_file()}
        prepare(root=root, demo=True)
        assert before == {p: p.read_bytes() for p in before}
    for key in ("MYSQL_PASSWORD", "POSTGRES_PASSWORD", "MYSQL_ROOT_PASSWORD", "QA_JWT_SECRET"):
        assert envs[0][key] != envs[1][key]
    business = (root / "data/course/mysql.sql").read_text(encoding="utf8")
    vectors = (root / "data/course/vector.sql").read_text(encoding="utf8")
    assert business.count("CREATE TABLE") == 25
    assert "DROP " not in business + vectors
    assert "INSERT INTO `user`" not in business
    assert "INSERT INTO knowledge_chunk_vector" not in vectors
    examples = json.loads((SOURCE / "demo.json").read_text(encoding="utf8"))
    for item in examples:
        for text in item["chunks"]:
            assert text in business and text in vectors
            assert len(features(text)) == 1024 and any(features(text))


def test_existing_and_incomplete_files_are_protected(tmp_path):
    target = tmp_path / "data/course"
    target.mkdir(parents=True)
    env = tmp_path / ".env.course"
    env.write_text("local", encoding="utf8")
    with pytest.raises(SystemExit):
        prepare(root=tmp_path)
    for name in ("mysql.sql", "vector.sql"):
        (target / name).write_text("teacher", encoding="utf8")
    prepare(root=tmp_path)
    assert env.read_text() == "local"
    assert all(f.read_text() == "teacher" for f in target.iterdir())


def test_demo_and_online_vectors_are_separate(monkeypatch):
    calls = []

    async def chunks(*args):
        return [Chunk(tenant_id="demo", kb_id="207", doc_id="1", chunk_id="1",
                      title="考勤", location="第一条", text="年假提前五天申请")]

    async def nearest(kb, vector, limit, docs, *, demo=False):
        calls.append(demo)
        return []

    async def embed(query):
        return str([1.0] * 1024)

    monkeypatch.setattr(course_search, "chunks", chunks)
    monkeypatch.setattr(course_search, "nearest", nearest)
    monkeypatch.setattr(course_search, "embed", embed)
    req = SearchIn(request_id="1", tenant_id="demo", kb_id="207", user_id="1", query="年假")
    for demo, key in [(False, ""), (True, ""), (True, "test")]:
        monkeypatch.setattr(config, "DEMO_VECTORS", demo)
        monkeypatch.setattr(config, "EMBED_KEY", key)
        asyncio.run(course_search.search(req))
    assert calls == [True, False]
