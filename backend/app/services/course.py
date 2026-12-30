"""Bridge teacher-owned tables and the app's revocation, ACL and replay records.

All writes use the current Tortoise transaction. The HTTP boundary retains
source IDs as strings. External UUIDs are mapped, never cast to integers.
"""
import json
from datetime import timedelta
from uuid import UUID
from fastapi import HTTPException
from tortoise import connections

from .. import config
from ..common.times import now


async def rows(sql, *params):
    return await connections.get("default").execute_query_dict(sql, list(params))


async def write(sql, *params):
    return await connections.get("default").execute_query(sql, list(params))


async def insert(sql, *params):
    return await connections.get("default").execute_insert(sql, list(params))


async def register(name, digest):
    return str(await insert("INSERT INTO `user` (username,password,name,role,status) "
                            "VALUES (%s,%s,%s,'USER','NORMAL')", name, digest, name))


async def check_account(account):
    data = await rows("SELECT username,password,role,status FROM `user` WHERE id=%s", account.id)
    if (not data or data[0]["status"] != "NORMAL" or data[0]["username"] != account.username
            or data[0]["password"] != account.password_hash or data[0]["role"] not in ("ADMIN", "USER")):
        raise HTTPException(401, "账号已停用或登录信息已变化")
    account.role = "admin" if data[0]["role"] == "ADMIN" else "employee"


async def role(user_id, value):
    await write("UPDATE `user` SET role=%s WHERE id=%s AND status='NORMAL'",
                "ADMIN" if value == "admin" else "USER", user_id)


async def catalog():
    return await rows("SELECT id,name,description,create_user_id FROM knowledge_base WHERE status='正常'")


async def retire_legacy_seed():
    """Hide only the unmodified, registered duplicate. Preserve uploads and history."""
    if await rows("SELECT id FROM knowledge_base WHERE description='虚构演示数据' AND status='正常'"):
        raise RuntimeError("检测到旧演示库，请按 docs/课程双库.md 切换到独立课程卷。")
    if not await rows("SELECT 1 FROM information_schema.tables WHERE table_schema=DATABASE() "
                      "AND table_name='qa_seed_registry'"):
        return
    seeds = await rows("SELECT b.id FROM knowledge_base b JOIN qa_seed_registry r ON r.kb_id=b.id "
                       "WHERE r.seed_name='enterprise-v1' AND b.name='企业实训资料' AND b.status='正常'")
    for seed in seeds:
        kb = str(seed["id"])
        if config.course_hub_id("demo", kb):
            continue
        from ..ai.local import enterprise
        from .course_search import chunks
        expected = sorted((c.title, c.text) for c in enterprise())
        actual = sorted((c.title, c.text) for c in await chunks("demo", kb))
        if actual == expected:
            await write("UPDATE knowledge_base SET status='停用' WHERE id=%s "
                        "AND (SELECT COUNT(*) FROM knowledge_document WHERE kb_id=%s)=4 "
                        "AND (SELECT COUNT(*) FROM knowledge_chunk WHERE kb_id=%s)=125", kb, kb, kb)


async def sync_catalog():
    from ..models.knowledge_base import KnowledgeBase
    await retire_legacy_seed()
    # Only metadata, never provider keys from the teacher export.
    for mid, kind, name, dim, protocol in [
        (1, "对话模型", "qwen-plus", None, "OpenAI兼容"),
        (2, "向量模型", "text-embedding-v4", 1024, "OpenAI兼容"),
        (3, "重排模型", "gte-rerank-v2", None, "DashScope原生"),
    ]:
        if not await rows("SELECT id FROM ai_model_config WHERE id=%s", mid):
            await insert("INSERT INTO ai_model_config (id,name,model_type,provider,protocol,model_name,dimension) "
                         "VALUES (%s,%s,%s,'阿里云百炼',%s,%s,%s)", mid, name, kind, protocol, name, dim)
    enabled = await catalog()
    stale = KnowledgeBase.filter(tenant="demo", retired_at__isnull=True)
    if enabled:
        stale = stale.exclude(id__in=[str(k["id"]) for k in enabled])
    await stale.update(retired_at=now())
    for item in enabled:
        await KnowledgeBase.update_or_create(
            id=str(item["id"]), tenant="demo",
            defaults=dict(name=item["name"], description=item["description"] or "",
                          created_by=str(item["create_user_id"] or 0), retired_at=None))


async def new_base(actor, data):
    kb = await insert("INSERT INTO knowledge_base (name,description,create_user_id,embedding_model_id) VALUES (%s,%s,%s,2)",
                      data["name"], data["description"], actor.id)
    app = await insert("INSERT INTO qa_app (name,app_code,create_user_id,chat_model_id) VALUES (%s,%s,%s,1)",
                       data["name"], f"qa-{kb}", actor.id)
    await insert("INSERT INTO qa_app_kb (app_id,kb_id) VALUES (%s,%s)", app, kb)
    return str(kb)


async def new_session(session):
    if session.kb_id.startswith("all:"):
        await insert("INSERT INTO qa_app (name,app_code,agent_enabled) VALUES "
                     "('全部知识库（智能检索）','qa-all-v12','是') ON DUPLICATE KEY UPDATE id=id")
        apps = await rows("SELECT id FROM qa_app WHERE app_code='qa-all-v12' AND status='正常'")
    else:
        apps = await rows("SELECT a.id FROM qa_app a JOIN qa_app_kb b ON b.app_id=a.id "
                          "JOIN knowledge_base k ON k.id=b.kb_id WHERE b.kb_id=%s "
                          "AND a.status='正常' AND k.status='正常' ORDER BY a.id LIMIT 1", session.kb_id)
    if not apps:
        raise HTTPException(409, "知识库尚未关联启用的问答应用")
    await insert("INSERT INTO chat_session (session_no,app_id,user_id,title) VALUES (%s,%s,%s,%s)",
                 session.id, apps[0]["id"], session.owner, session.title)


async def delete_session(session):
    """The course tables have no cascading foreign keys. Use the caller's transaction."""
    matches = await rows("SELECT id FROM chat_session WHERE session_no=%s AND user_id=%s FOR UPDATE",
                         session.id, session.owner)
    if not matches:
        raise HTTPException(404, "会话不存在或已无权限")
    sid = matches[0]["id"]
    await write("DELETE FROM tool_call_log WHERE run_id IN (SELECT id FROM agent_run WHERE session_id=%s) "
                "OR (run_id IS NULL AND step_id IN (SELECT s.id FROM agent_step s "
                "JOIN agent_run r ON s.run_id=r.id WHERE r.session_id=%s))", sid, sid)
    await write("DELETE FROM agent_step WHERE run_id IN (SELECT id FROM agent_run WHERE session_id=%s)", sid)
    await write("DELETE FROM message_feedback WHERE message_id IN (SELECT id FROM chat_message WHERE session_id=%s)", sid)
    await write("DELETE FROM message_reference WHERE message_id IN (SELECT id FROM chat_message WHERE session_id=%s)", sid)
    await write("DELETE FROM agent_run WHERE session_id=%s", sid)
    await write("DELETE FROM chat_message WHERE session_id=%s", sid)
    await write("DELETE FROM chat_session WHERE id=%s", sid)


async def hub_reference(source, hub_kb):
    """Resolve one cited UUID pair to real course PKs under the caller's KB lock.

    External snapshots are never eligible for local retrieval or embedding.
    The message keeps its original text even if the upstream edits a chunk.
    """
    kb = source["kb_id"]
    if config.course_hub_id(source["tenant_id"], kb) != hub_kb:
        raise ValueError("Knowledge Hub scope changed")
    document = str(UUID(source["doc_id"]))
    chunk = str(UUID(source["chunk_id"]))
    uri = f"hub://{hub_kb}/documents/{document}"
    docs = await rows("SELECT id FROM knowledge_document WHERE kb_id=%s "
                      "AND parse_status='外部引用' AND file_url=%s FOR UPDATE", kb, uri)
    if docs:
        doc_id = docs[0]["id"]
    else:
        doc_id = await insert(
            "INSERT INTO knowledge_document (kb_id,name,file_url,parse_status,vector_status) "
            "VALUES (%s,%s,%s,'外部引用','外部索引')", kb, source["title"][:255], uri)

    meta = json.dumps({"knowledge_base_id": hub_kb, "document_id": document, "chunk_id": chunk})
    matches = await rows("SELECT id,content,title_path FROM knowledge_chunk WHERE document_id=%s "
                         "AND kb_id=%s AND JSON_CONTAINS(IF(JSON_VALID(extra_meta),extra_meta,NULL),%s) "
                         "FOR UPDATE", doc_id, kb, meta)
    text, location = source["text"], source["location"]
    if matches:
        row = matches[0]
        if row["content"] != text or row["title_path"] != location:
            await write("UPDATE knowledge_chunk SET content=%s,char_count=%s,title_path=%s WHERE id=%s",
                        text, len(text), location, row["id"])
        return doc_id, row["id"]
    chunk_id = await insert(
        "INSERT INTO knowledge_chunk (kb_id,document_id,chunk_type,content,char_count,title_path,"
        "extra_meta,vector_status) VALUES (%s,%s,'子块',%s,%s,%s,%s,'外部索引')",
        kb, doc_id, text, len(text), location, meta)
    await write("UPDATE knowledge_document SET chunk_count=chunk_count+1 WHERE id=%s", doc_id)
    return doc_id, chunk_id


async def save_references(mid, result):
    citations = result["citations"]
    if not citations:
        return
    first = citations[0]["kb_id"]
    mappings = result.get("_hub_bases", {first: result.get("_hub_base")})
    for kb in sorted(k for k in mappings if mappings[k]):
        # Serialize creation for this library only, including concurrent first citations.
        if not await rows("SELECT id FROM knowledge_base WHERE id=%s AND status='正常' FOR UPDATE", kb):
            raise ValueError("Inactive course library")
    for rank, c in enumerate(citations, 1):
        if c["kb_id"] not in mappings:
            raise ValueError("Mixed citation libraries")
        hub_kb = mappings.get(c["kb_id"])
        if hub_kb:
            doc_id, chunk_id = await hub_reference(c, hub_kb)
        else:
            doc_id, chunk_id = int(c["doc_id"]), int(c["chunk_id"])
        await insert("INSERT INTO message_reference "
                     "(message_id,chunk_id,document_id,chunk_content,rank_no,retrieval_source) "
                     "VALUES (%s,%s,%s,%s,%s,%s)", mid, chunk_id, doc_id, c["text"], rank,
                     "knowledge_hub" if hub_kb else "course")


async def record(question, result, latency=None):
    sessions = await rows("SELECT id,user_id,app_id FROM chat_session WHERE session_no=%s FOR UPDATE",
                          result["session_id"])
    s = sessions[0]
    sid = s["id"]
    await insert("INSERT INTO chat_message (session_id,role,content) VALUES (%s,'user',%s)", sid, question)
    mid = await insert("INSERT INTO chat_message (session_id,role,content,finish_reason,cost_millis) "
                       "VALUES (%s,'assistant',%s,%s,%s)", sid, result["answer"], result["status"], latency)
    await write("UPDATE chat_session SET message_count=message_count+2,update_time=NOW() WHERE id=%s", sid)
    steps = (result.get("agent") or {}).get("steps") or [{"node": n} for n in result["trace"]]
    count = len(steps)
    end = now().replace(tzinfo=None)
    status = "已完成" if result["status"] in ("answered", "refused") else "运行失败"
    run = await insert(
        "INSERT INTO agent_run (run_no,app_id,session_id,message_id,user_id,run_type,run_status,current_step,"
        "total_step,retrieve_count,rewrite_count,output_summary,start_time,end_time,cost_millis) "
        "VALUES (%s,%s,%s,%s,%s,'Agentic问答',%s,%s,%s,%s,%s,%s,%s,%s,%s)",
        result["request_id"], s["app_id"], sid, mid, s["user_id"], status, count, count,
        sum(x["node"] == "retrieve" for x in steps), sum(x["node"] == "rewrite" for x in steps),
        result["status"], end - timedelta(milliseconds=latency or 0), end, latency)
    await write("UPDATE chat_message SET agent_run_id=%s WHERE id=%s", run, mid)
    for i, step in enumerate(steps, 1):
        await insert("INSERT INTO agent_step (run_id,step_index,step_name,node_name,step_status,cost_millis) "
                     "VALUES (%s,%s,%s,%s,%s,%s)", run, i, step["node"], step["node"],
                     status if i == count else "已完成", step.get("ms"))
    await save_references(mid, result)


async def feedback(rid, uid, body):
    runs = await rows("SELECT message_id FROM agent_run WHERE run_no=%s AND user_id=%s FOR UPDATE", rid, uid)
    if not runs:
        raise HTTPException(404, "运行记录不存在")
    mid = runs[0]["message_id"]
    values = ("点赞" if body.rating == "up" else "点踩", body.comment, mid, uid)
    if await rows("SELECT id FROM message_feedback WHERE message_id=%s AND user_id=%s", mid, uid):
        await write("UPDATE message_feedback SET feedback_type=%s,reason=%s WHERE message_id=%s AND user_id=%s",
                    *values)
    else:
        await insert("INSERT INTO message_feedback (feedback_type,reason,message_id,user_id) VALUES (%s,%s,%s,%s)",
                     *values)
