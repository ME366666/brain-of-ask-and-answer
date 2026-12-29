"""Offline end-to-end verification against isolated SQLite. No provider credentials used."""
import csv
import json
import os
import sys
from pathlib import Path
from tempfile import TemporaryDirectory

from fastapi.testclient import TestClient

from scripts.qa50 import cases

ROOT = Path(__file__).resolve().parents[1]


def main():
    neural = "--neural" in sys.argv
    os.environ.update(QA_PROFILE="offline", SEARCH_MODE="local", GENERATION_MODE="extract", QA_ALLOW_DEMO="1",
                      QA_AGENTIC="on", VECTOR_STORE="sqlite", DB_URL="sqlite://:memory:",
                      ENTITY_REVIEW="rules", RETRIEVAL_ENGINE="bge" if neural else "baseline",
                      HYDE_MODE="qwen" if neural else "off", LANGSMITH_TRACING="false",
                      LANGCHAIN_TRACING_V2="false")
    from backend.app import config
    from backend.app.main import app
    assert config.AGENTIC and config.GENERATION == "extract"
    base = cases()
    extra = json.loads((ROOT/"tests/agent30.json").read_text(encoding="utf8"))
    assert len(extra)==30 and len(set(x[1] for x in extra))==30
    rows = []
    with TemporaryDirectory() as tmp, TestClient(app, headers={"Authorization":"Bearer demo-alice"}) as c:
        config.LOCAL_CORPUS = Path(tmp)/"chunks.json"

        def ask(q, kb, sid=None):
            r = c.post("/api/chat", json=dict(question=q, kb_id=kb, session_id=sid))
            r.raise_for_status()
            a = r.json()
            assert not a["agent"]["calls"] and a["rounds"] == a["trace"].count("retrieve") <= 3
            for i, ref in enumerate(a["citations"], 1):
                assert ref == c.get(f"/api/citations/{a['request_id']}/{i}").json()
                assert ref["kb_id"]==kb and ref["text"] in a["answer"]
            return a

        def record(key, category, q, a, expected, ids, valid=True):
            refs = [r["chunk_id"] for r in a["citations"]]
            actual = a["agent"]["outcome"]
            ok = (valid and actual==expected and sorted(refs)==sorted(ids)
                  and (a["status"]=="answered")==bool(ids))
            rows.append(dict(id=key, category=category, question=q, expected=expected,
                             actual=actual, sources=" ".join(refs), rounds=a["rounds"],
                             elapsed_ms=a["agent"]["elapsed_ms"], passed=int(ok)))
            if not ok:
                print(key, q, actual, refs, a["answer"][:100], flush=True)
            if len(rows)%10 == 0:
                print("checked",len(rows),flush=True)

        for case in base:
            a = ask(case["question"], case["kb"])
            record(case["id"], "原题", case["question"], a, case["status"],
                   [case["chunk_id"]] if case["chunk_id"] else [],
                   case["evidence"] in a["answer"] and (not case["doc_id"] or
                   bool(a["citations"]) and a["citations"][0]["doc_id"]==case["doc_id"]))

        corpus = json.loads((ROOT/"mock/chunks.json").read_text(encoding="utf8"))
        for i,(category, q, expected, ids, context) in enumerate(extra, 1):
            sid = None
            if category == "冲突":
                src = next(row for row in corpus if row["chunk_id"]==context)
                import re
                text = re.sub(r"\d+(?= *(?:个工作日|天|个月|日|%))","99",src["text"],count=1)
                assert text != src["text"]
                shadow = dict(src, doc_id="second-policy", chunk_id="second", text=text)
                config.LOCAL_CORPUS.write_text(json.dumps([src,shadow]),encoding="utf8")
            elif context:
                prior = ask(context,"hr")
                assert prior["status"]=="answered"
                sid = prior["session_id"]
            a = ask(q, "hr", sid)
            config.LOCAL_CORPUS.unlink(missing_ok=True)
            valid = (category not in ("补查","冲突") or a["rounds"]>=2)
            if category=="多文档":
                valid = len(set(r["doc_id"] for r in a["citations"])) >= 2
            if category=="澄清":
                valid = a["rounds"]==0
            record(f"A{i:02}",category,q,a,expected,ids.split(),valid)
    report = ROOT/"docs"/("agent80-"+config.RETRIEVAL_ENGINE+".csv")
    with report.open("w",newline="",encoding="utf-8-sig") as f:
        writer = csv.DictWriter(f,fieldnames=list(rows[0]))
        writer.writeheader()
        writer.writerows(rows)
    passed = sum(r["passed"] for r in rows)
    print(passed,"/",len(rows))
    return int(passed!=80)


if __name__ == "__main__":
    sys.exit(main())
