import asyncio
import json
import re

from dotenv import dotenv_values
import pytest

from backend.app import config
from backend.app.schemas import SearchIn, Chunk
from backend.app.services import course_search
from scripts.course_setup import prepare


def test_seed_is_fresh_and_repeatable(tmp_path):
    envs = []
    for name in ["一号 副本", "two"]:
        root = tmp_path / name
        prepare(root=root)
        env = dotenv_values(root / ".env.course")
        assert env["COURSE_ONLINE"] == "0" and not env["DASHSCOPE_API_KEY"]
        assert "COURSE_DEMO_VECTORS" not in env
        assert env["QA_COURSE_GENERATION"] == "auto" and "QA_DEEPSEEK_KBS" not in env
        assert env["SEARCH_MODE"] == "course" and json.loads(env["TASK1_KB_MAP"]) == {}
        assert env["TASK1_URL"] == "http://127.0.0.1:8010"
        envs.append(env)
        before = {p: p.read_bytes() for p in root.rglob("*") if p.is_file()}
        prepare(root=root)
        assert before == {p: p.read_bytes() for p in before}
    for key in ("MYSQL_PASSWORD", "POSTGRES_PASSWORD", "MYSQL_ROOT_PASSWORD", "QA_JWT_SECRET"):
        assert envs[0][key] != envs[1][key]
    business = (root / "data/course/mysql.sql").read_text(encoding="utf8")
    vectors = (root / "data/course/vector.sql").read_text(encoding="utf8")
    assert business.count("CREATE TABLE") == 25
    assert "DROP " not in business + vectors
    assert "INSERT INTO `user`" not in business
    assert set(re.findall(r"^INSERT INTO `(\w+)`", business, re.M)) == {
        "knowledge_base", "knowledge_document", "knowledge_chunk", "qa_app", "qa_app_kb",
        "chunk_strategy", "retrieval_strategy",
    }
    for table, count in (("knowledge_base", 3), ("knowledge_document", 11), ("knowledge_chunk", 121)):
        assert business.count(f"INSERT INTO `{table}` VALUES") == count
    assert all(f"'course-{i}'" in business for i in (182, 183, 184))
    assert "INSERT INTO public.knowledge_chunk_vector " in vectors
    embeddings = re.findall(r"'\[([-+0-9.eE,]+)\]'", vectors)
    assert len(embeddings) == 110 and all(len(v.split(",")) == 1024 for v in embeddings)
    assert "vector(1024)" in vectors and "ivfflat" in vectors
    for sql in (business, vectors):
        assert "@" not in sql and "sk-" not in sql and "[已隐藏]" in sql
        assert "星湾" not in sql and "demo_chunk_vector" not in sql


def test_legacy_demo_files_are_never_silently_reused(tmp_path):
    prepare(root=tmp_path)
    path = tmp_path / "data/course/mysql.sql"
    path.write_text("虚构演示数据", encoding="utf8")
    with pytest.raises(SystemExit, match="旧演示库"):
        prepare(root=tmp_path)
    assert path.read_text(encoding="utf8") == "虚构演示数据"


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


def test_only_compatible_embeddings_query_teacher_vectors(monkeypatch):
    calls = []

    async def chunks(*args):
        return [Chunk(tenant_id="demo", kb_id="207", doc_id="1", chunk_id="1",
                      title="考勤", location="第一条", text="年假提前五天申请")]

    async def nearest(kb, vector, limit, docs):
        calls.append(kb)
        return []

    async def embed(query):
        return str([1.0] * 1024)

    monkeypatch.setattr(course_search, "chunks", chunks)
    monkeypatch.setattr(course_search, "nearest", nearest)
    monkeypatch.setattr(course_search, "embed", embed)
    req = SearchIn(request_id="1", tenant_id="demo", kb_id="207", user_id="1", query="年假")
    for key in ("", "test"):
        monkeypatch.setattr(config, "EMBED_KEY", key)
        asyncio.run(course_search.search(req))
    assert calls == ["207"]


def test_hub_sync_rejects_edits_without_writing():
    import httpx
    from scripts.hub_course import mirror, NAMES

    uid = "00000000-0000-4000-8000-000000000002"

    def handle(request):
        assert request.method == "GET"
        if request.url.path == "/knowledge/bases":
            return httpx.Response(200, json=[{"id": uid, "name": NAMES[208]}])
        if request.url.path.endswith("/documents"):
            return httpx.Response(200, json=[{"id": uid}])
        return httpx.Response(200, json={"knowledge_base_id": uid, "title": "政策",
                                         "content": "已有正文", "status": "completed"})

    with httpx.Client(base_url="http://hub.test", transport=httpx.MockTransport(handle)) as c:
        assert mirror(c, {"政策": "已有正文"}, 208) == uid
        with pytest.raises(SystemExit, match="未覆盖"):
            mirror(c, {"政策": "不同正文"}, 208)


def test_full_mapping_preserves_custom_libraries_and_credentials(tmp_path):
    from scripts.hub_course import save_mapping
    from uuid import uuid4

    prepare(root=tmp_path)
    path = tmp_path / ".env.course"
    env = dotenv_values(path)
    mapping = {"demo": {k: str(uuid4()) for k in ("206", "207", "208", "1659")}}
    save_mapping(path, env, mapping)
    current = dotenv_values(path)
    assert json.loads(current["TASK1_KB_MAP"]) == mapping
    assert current == dict(env, TASK1_KB_MAP=current["TASK1_KB_MAP"])
    with pytest.raises(SystemExit, match="配置"):
        save_mapping(path, env, {"demo": {}})
    assert dotenv_values(path) == current


def test_hub_rejects_partial_changed_or_cross_library_sources(monkeypatch):
    import hashlib
    from scripts import hub_course

    digest = hashlib.sha256("原文".encode()).hexdigest()
    monkeypatch.setattr(hub_course, "EXPECTED", {n: (n, str(n), digest) for n in hub_course.NAMES})
    rows = [dict(id=n, kb_id=n, name=str(n), parsed_text="原文") for n in hub_course.NAMES]
    assert set(hub_course.reviewed_documents(rows)) == {206, 207, 208}
    for bad in (rows[:-1], rows + rows[:1], [dict(rows[0], kb_id=207), *rows[1:]],
                [dict(rows[0], parsed_text="个人资料"), *rows[1:]]):
        with pytest.raises(SystemExit):
            hub_course.reviewed_documents(bad)
