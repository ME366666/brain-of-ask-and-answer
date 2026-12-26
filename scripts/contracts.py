"""python -m scripts.contracts"""
import json
from backend.app.main import app
from backend.app.config import ROOT
from backend.app.schemas import SearchIn
from backend.app.ai.mock_search import local_search
from mock.task1 import app as upstream

def write(name, data):
    path = ROOT / "contracts" / name
    path.parent.mkdir(exist_ok=True)
    path.write_text(json.dumps(data, ensure_ascii=False, indent=2)+"\n", encoding="utf8")

if __name__ == "__main__":
    req = SearchIn(request_id="trial-001", tenant_id="demo", user_id="alice", kb_id="hr",
                   query="年休假需要提前几天申请？")
    write("task1.request.json", req.model_dump())
    write("task1.response.json", local_search(req).model_dump())
    write("task1.openapi.json", upstream.openapi())
    write("qa.openapi.json", app.openapi())
