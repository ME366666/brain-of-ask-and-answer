"""交互式检索演示。只使用仓库内置的脱敏语料，不记录问题和生成文本。"""
import os

if __name__ == "__main__":
    os.environ.update(SEARCH_MODE="local", RETRIEVAL_ENGINE="bge", VECTOR_STORE="sqlite",
                      GENERATION_MODE="extract", HYDE_MODE="qwen")

from backend.app import retrieval
from backend.app.ai import hyde, local
from backend.app.schemas import SearchIn


def explain(question):
    req = SearchIn(tenant_id="demo", kb_id="hr", user_id="alice", request_id="local-demo",
                   query=question)
    hint = hyde.hypothesis(req.query)
    print("\n仅用于向量检索的假设段落（不能作为制度依据）")
    print(hint or "无可用假设，使用原问题。")
    # 单独的演示租户避免替换用户导入语料的缓存。
    req.tenant_id = "demo-inspect"
    docs = [c.model_copy(update={"tenant_id": req.tenant_id}) for c in local.CORPUS
            if c.tenant_id == "demo" and c.kb_id == req.kb_id]
    for label, text in [("原问检索", ""), ("加入 HyDE", hint)]:
        hits = retrieval.validate_hits(req, local.search(req, docs, hypothesis=text))
        picks = retrieval.rerank(req.query, hits)
        print("\n" + label)
        print("关键词前五  ", "  ".join(h.chunk_id for h in hits.bm25) or "空")
        print("向量前五    ", "  ".join(f"{h.chunk_id} ({h.score:.3f})" for h in hits.vector) or "空")
        print("融合前五    ", "  ".join(c.chunk_id for c in retrieval.rrf(hits)[:5]) or "空")
        if picks:
            c = picks[0]
            print("精排首选    ", c.chunk_id, c.title, c.location)
            print("证据原文    ", c.text)
        else:
            print("缺少合适的依据，首轮未选中条款。")


if __name__ == "__main__":
    print("本地检索演示 · 内置人事制度样本 · 输入空行退出")
    while True:
        try:
            q = input("\n问题（例如：刚入职想休年假，怎么办？）> ").strip()
        except (EOFError, KeyboardInterrupt):
            break
        if not q:
            break
        if len(q) > 1000:
            print("问题不能超过 1000 字。")
            continue
        explain(q)
