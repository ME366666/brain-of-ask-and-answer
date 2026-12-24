"""不读取任何个人凭证；沿用配置中的测试服务令牌。仅用于双方授权的测试库。"""
import asyncio
import json
from backend.app import config, retrieval
from backend.app.schemas import SearchIn

async def run():
    if config.MODE != "http":
        raise SystemExit("Set SEARCH_MODE=http first")
    sample=config.ROOT / "contracts/task1.request.json"
    req=SearchIn.model_validate_json(sample.read_text(encoding="utf8"))
    result=await retrieval.retrieve(req)
    print(json.dumps({"request_id":result.request_id,
                      "bm25":[c.chunk_id for c in result.bm25],
                      "vector":[c.chunk_id for c in result.vector]},ensure_ascii=False))
    if not (result.bm25 or result.vector):
        raise SystemExit("Empty recall; verify test data and scope")

if __name__ == "__main__":
    asyncio.run(run())
