"""Mirror all three reviewed course libraries to the optional local Knowledge Hub."""
import argparse
import asyncio
import json
import os
import re
import tempfile
import hashlib
from pathlib import Path
from uuid import UUID

from dotenv import dotenv_values
import httpx
from tortoise import Tortoise, connections

from scripts.course_setup import ROOT
from backend.app.services.documents import mask_passwords

# Hashes of password-masked course text, excluding locally edited or added documents.
NAMES = {206: "课程 206 · 产品技术知识库", 207: "课程 207 · 公司制度知识库", 208: "课程 208 · 售后服务知识库"}
EXPECTED = {
    125: (206, 'GTE-3000 系列产品技术手册', '1053711ef7e2d2d252148a7cb8d12b3183d838e626729d28cc05e47f9b209c18'),
    126: (206, 'GTE 系列现场安装与维护作业指导书', '78ec65d40cd60166bc0a59d2158cb463a69b01b67379f53cbefa5e7c6ff1053b'),
    127: (206, 'GTE 系列故障代码速查表', 'c852b37084075672515a34f3dcd0079a699e01d3779decf2d819b0dc31c127cd'),
    128: (206, '固件升级与版本发布说明', '844706010fe2938af1c0041b7b452a8e9992e6193b6449ee1099e3fdf3f04e67'),
    129: (207, '员工手册', 'ffcf737fedefba36b7f60b2826ef9ea81a98a72ff706d79eeabf208a84afac3a'),
    130: (207, '差旅与费用报销管理制度', 'd5b91b9de93ce390a62c8ca6491a5e8fe7a3a37189a1068ecb87f9c3f9eae462'),
    131: (207, '考勤与请假管理办法', '2df3d405fc0bbe9c7c33f9e4a148af860df92e876e8915ab9a6676eda51479fc'),
    132: (207, '信息安全与数据保护管理规范', '898a5c74538689c9333f7770a000935355f41290c12056de9b64838d3604c34a'),
    133: (208, '售后服务政策与质量保证条款', '3e04c000330d0ffd46e52c0cf8777a125dc680541bb388226855fdca3e94570a'),
    134: (208, '客户常见问题解答', '0c9f7b8b131507acff7892d96607f43e14704fdcb20f9d89edaaee0ee5a11cd6'),
    135: (208, '备件供应与退换货说明', 'bbc69cd89c2ba2749a59de9d0ea0680d205eaf5d3b1e39d5a8e2f433d1fc96a0'),
}


def reviewed_documents(rows):
    groups = {kb: {} for kb in NAMES}
    seen = set()
    for row in rows:
        doc_id, kb, title = row["id"], row["kb_id"], row["name"]
        text = mask_passwords(row["parsed_text"] or "").strip()
        digest = hashlib.sha256(text.encode()).hexdigest()
        if doc_id in seen or EXPECTED.get(doc_id) != (kb, title, digest):
            raise SystemExit(f"课程库 {kb} 有额外或已修改的资料，未同步。")
        groups[kb][title] = text
        seen.add(doc_id)
    if seen != EXPECTED.keys():
        raise SystemExit("课程文档不完整，未同步。")
    return groups


async def documents(env):
    await Tortoise.init(db_url=env["DB_URL"], modules={"models": ["backend.app.models.knowledge_base"]})
    try:
        rows = await connections.get("default").execute_query_dict(
            "SELECT d.id,d.kb_id,d.name,d.parsed_text FROM knowledge_document d JOIN knowledge_base b "
            "ON d.kb_id=b.id WHERE b.id IN (206,207,208) AND b.status='正常' AND d.parse_status='解析完成'")
        return reviewed_documents(rows)
    finally:
        await Tortoise.close_connections()


def mirror(client, texts, kb, previous=None):
    def request(method, path, **kwargs):
        response = client.request(method, "/knowledge/" + path, **kwargs)
        response.raise_for_status()
        return response.json()

    base = next((b for b in request("GET", "bases") if b["name"] == NAMES[kb]), None)
    if previous and (not base or base["id"] != previous):
        raise SystemExit(f"课程库 {kb} 已指向其他知识库，未替换。")
    if not base:
        base = request("POST", "bases", json={"name": NAMES[kb], "description": f"课程双库原文，来源为知识库 {kb}"})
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


def save_mapping(path, env, mapping):
    """Atomically update just one key after every document has been verified."""
    data = path.read_bytes()
    value = json.dumps(mapping, separators=(",", ":"))
    updated, count = re.subn(rb"(?m)^TASK1_KB_MAP=[^\r\n]*", b"TASK1_KB_MAP=" + value.encode(), data)
    if count != 1 or dotenv_values(path) != env:
        raise SystemExit("本机配置已变化或缺少唯一 TASK1_KB_MAP，未更新。")
    if updated == data:
        return
    with tempfile.TemporaryDirectory(dir=path.parent / "data") as folder:
        pending = Path(folder) / "config"
        pending.write_bytes(updated)
        if dotenv_values(pending) != dict(env, TASK1_KB_MAP=value) or path.read_bytes() != data:
            raise SystemExit("本机配置校验失败，未更新。")
        os.replace(pending, path)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--apply", action="store_true", help="核对成功后写入本机映射")
    parser.add_argument("--startup", action="store_true", help="已完整接入时只检查上游库是否可用")
    args = parser.parse_args()
    path = ROOT / ".env.course"
    env = dotenv_values(path)
    if not (ROOT / ".env.hub").is_file() or env.get("TASK1_URL") != "http://127.0.0.1:8010":
        raise SystemExit("请先配置本机知识中枢，禁止向其他地址复制资料。")
    mappings = json.loads(env.get("TASK1_KB_MAP") or "{}")
    tenant = mappings.setdefault("demo", {})
    with httpx.Client(base_url="http://127.0.0.1:8010", trust_env=False, timeout=180) as client:
        if args.startup and all(str(k) in tenant for k in NAMES):
            bases = client.get("/knowledge/bases").raise_for_status().json()
            available = {b["id"]: b["name"] for b in bases}
            if any(available.get(tenant[str(k)]) != name for k, name in NAMES.items()):
                raise SystemExit("第一组课程库映射失效，请检查本机服务和 .env.course。")
            print("第一组课程库 206、207、208 已接入。")
            return
        groups = asyncio.run(documents(env))
        for kb, texts in groups.items():
            uid = mirror(client, texts, kb, tenant.get(str(kb)))
            tenant[str(kb)] = uid
            print(f"{NAMES[kb]} · {len(texts)} 篇原文核对通过 · {uid}")
    if args.apply:
        save_mapping(path, env, mappings)
        print("已启用三库联调，其他映射保持不变。")


if __name__ == "__main__":
    main()
