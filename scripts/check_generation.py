"""显式联网测试，仅发合成题及其测试片段。默认 pytest 永不调用模型。"""
import os
os.environ.update(DB_URL="sqlite://:memory:", SEARCH_MODE="local", GENERATION_MODE="deepseek")
from fastapi.testclient import TestClient
from backend.app.main import app
from backend.app import config


def main():
    if not config.API_KEY:
        raise SystemExit("Configure a DeepSeek key before running this optional test.")
    with TestClient(app, headers={"Authorization": "Bearer demo-alice"}) as client:
        first = client.post("/api/chat", json={
            "question": "年假如何申请？", "kb_id": "fixture"
        }).json()
        if first["status"] != "answered":
            raise SystemExit("Model check failed: " + first["status"] + " / " + first["answer"])
        assert "提交" in first["answer"] and "审批" in first["answer"]
        assert "[1]" in first["answer"] and first["citations"][0]["chunk_id"] == "sample-1"
        second = client.post("/api/chat", json={
            "question": "他们要提前几天申请？", "kb_id": "fixture",
            "session_id": first["session_id"]
        }).json()
        assert second["status"] == "refused" and not second["citations"]
        print(config.MODEL, "OK: grounded citation, follow-up refusal")


if __name__ == "__main__":
    main()
