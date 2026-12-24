import csv
from pathlib import Path
import pytest

with Path(__file__).with_name("cases.csv").open(encoding="utf-8-sig") as file:
    examples=list(csv.DictReader(file))

@pytest.mark.parametrize("case",examples,ids=[f"Q{i:02d}" for i in range(1,len(examples)+1)])
def test_example(client,case):
    result=client.post("/api/chat",json={"kb_id":case["kb"],"question":case["question"]})
    assert result.status_code==200
    data=result.json()
    assert data["status"]==case["status"]
    assert case["contains"] in data["answer"]
    assert [c["chunk_id"] for c in data["citations"]]==([case["chunk"]] if case["chunk"] else [])
