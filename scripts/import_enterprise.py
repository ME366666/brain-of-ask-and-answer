"""Build the independent demo library from the four original classroom documents."""
import json
from pathlib import Path
import sys
from backend.app.services.documents import parse_document, MAX_BYTES

NAMES = ("GTE系列故障代码速查表.xlsx", "GTE系列现场安装与维护作业指导书.docx",
         "差旅与费用报销管理制度.docx", "售后服务政策与质量保证条款.pdf")


def build(directory):
    rows = []
    for name in NAMES:
        with (directory/name).open("rb") as f:
            data = f.read(MAX_BYTES+1)
        chunks, warnings = parse_document(name, data, tenant_id="demo", kb_id="enterprise")
        if warnings:
            raise ValueError(f"{name} {warnings}")
        print(name, len(chunks))
        rows.extend(c.model_dump() for c in chunks)
    return rows


if __name__ == "__main__":
    rows = build(Path(sys.argv[1]))
    out = Path(__file__).resolve().parents[1]/"knowledge/enterprise.json"
    out.parent.mkdir(exist_ok=True)
    temp = out.with_suffix(".tmp")
    temp.write_text(json.dumps(rows, ensure_ascii=False, indent=2)+"\n", encoding="utf8")
    temp.replace(out)
