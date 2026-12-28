from backend.app import storage


def test_resume_after_repeated_disconnects(client):
    async def scenario():
        sid = "a" * 32
        await storage.Session.create(id=sid, tenant="demo", owner="alice", kb_id="hr", title="历史")
        async def add(i, status):
            await storage.Turn.create(session_id=sid, request_id=f"{i:032x}",
                                      question="年休假如何申请？" if not i else "残缺问题",
                                      result={"status": status})
        await add(0, "answered")
        for i in range(1, 12):
            await add(i, "interrupted")
        assert await storage.recent_context(sid) == "年休假如何申请？"
        await add(12, "refused")
        assert await storage.recent_context(sid) == ""
    client.portal.call(scenario)
