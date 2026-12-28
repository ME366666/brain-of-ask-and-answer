"""python -m scripts.contracts"""
import json
from backend.app.main import app
from backend.app.config import ROOT
from mock.task1 import KB, search

from mock.task1 import app as upstream

def write(name, data):
    path = ROOT / "contracts" / name
    path.parent.mkdir(exist_ok=True)
    path.write_text(json.dumps(data, ensure_ascii=False, indent=2)+"\n", encoding="utf8")

if __name__ == "__main__":
    req = dict(query="年休假需要提前几天申请？", knowledge_base_id=KB, top_k=5)
    write("task1.request.json", req)
    write("task1.response.json", search(**req))
    write("task1.openapi.json", upstream.openapi())
    write("qa.openapi.json", app.openapi())
