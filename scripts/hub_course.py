"""Mirror reviewed after-sales documents to the optional local Knowledge Hub."""
import asyncio
import hashlib
from uuid import UUID

from dotenv import dotenv_values
import httpx
from tortoise import Tortoise, connections

from scripts.course_setup import ROOT
from backend.app.services.documents import mask_passwords

# Hashes of password-masked course text, excluding locally edited or added documents.
EXPECTED = {
    133: ("售后服务政策与质量保证条款", "3e04c000330d0ffd46e52c0cf8777a125dc680541bb388226855fdca3e94570a"),
    134: ("客户常见问题解答", "0c9f7b8b131507acff7892d96607f43e14704fdcb20f9d89edaaee0ee5a11cd6"),
    135: ("备件供应与退换货说明", "bbc69cd89c2ba2749a59de9d0ea0680d205eaf5d3b1e39d5a8e2f433d1fc96a0"),
}
NAME = "课程 208 · 售后服务知识库"


async def documents():
    env = dotenv_values(ROOT / ".env.course")
    if not (ROOT / ".env.hub").is_file() or env.get("TASK1_URL") != "http://127.0.0.1:8010":
        raise SystemExit("请先配置本机知识中枢，禁止向其他地址复制资料。")
    await Tortoise.init(db_url=env["DB_URL"], modules={"models": ["backend.app.models.knowledge_base"]})
    try:
        rows = await connections.get("default").execute_query_dict(
            "SELECT d.id,d.name,d.parsed_text FROM knowledge_document d JOIN knowledge_base b "
            "ON d.kb_id=b.id WHERE b.id=208 AND b.status='正常' AND d.parse_status='解析完成'")
    finally:
        await Tortoise.close_connections()
    texts = {row["name"]: mask_passwords(row["parsed_text"] or "").strip() for row in rows}
    actual = {r["id"]: (r["name"], hashlib.sha256(texts[r["name"]].encode()).hexdigest()) for r in rows}
    if actual != EXPECTED:
        raise SystemExit("本机 208 与课程原文不一致，未同步。")
    return texts


def mirror(client, texts):
    def request(method, path, **kwargs):
        response = client.request(method, "/knowledge/" + path, **kwargs)
        response.raise_for_status()
        return response.json()

    base = next((b for b in request("GET", "bases") if b["name"] == NAME), None)
    if not base:
        base = request("POST", "bases", json={"name": NAME, "description": "课程双库原文，来源为文档 133 至 135"})
    uid = str(UUID(base["id"]))

    def verify():
        matched = set()
        for item in request("GET", f"bases/{uid}/documents"):
            doc = request("GET", "documents/" + str(UUID(item["id"])))
            title = doc["title"]
            if (doc["knowledge_base_id"] != uid or doc["status"] != "completed"
                    or title in matched or title not in texts or texts[title] != doc["content"]):
                raise SystemExit("第一组同名库中存在不同内容，未覆盖。")
            matched.add(title)
        return matched

    existing = verify()
    pending = [{"title": title, "content": content} for title, content in texts.items() if title not in existing]
    if pending:
        request("POST", "add", params={"knowledge_base_id": uid}, json={"documents": pending})
    if verify() != texts.keys():
        raise SystemExit("资料不完整，暂勿启用映射。")
    return uid


if __name__ == "__main__":
    docs = asyncio.run(documents())
    with httpx.Client(base_url="http://127.0.0.1:8010", trust_env=False, timeout=180) as client:
        print("课程 208 三篇原文核对通过，第一组知识库 UUID", mirror(client, docs))
