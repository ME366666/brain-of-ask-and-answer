"""从本地文件构建可交给 scripts.import_chunks 的完整 JSON 数组。"""
import argparse
import json
from pathlib import Path
from uuid import uuid4

from backend.app.services.documents import DocumentError, MAX_BYTES, parse_document


def build(files, target, tenant, kb, limit=420):
    if target.exists():
        raise FileExistsError("请选择未使用的输出文件名")
    if target.suffix.lower() != ".json" or target.name.casefold() == "chunks.json":
        raise ValueError("请先导出独立的 .json 文件，核对后再显式导入")
    ids = set()
    all_rows = []
    for path in files:
        job = uuid4().hex
        def report(status):
            print(json.dumps({"job_id": job, "file": path.name, "status": status}, ensure_ascii=False))
        report("queued")
        try:
            with path.open("rb") as src:
                data = src.read(MAX_BYTES + 1)
            report("parsing")
            rows, warnings = parse_document(path.name, data, tenant_id=tenant, kb_id=kb, limit=limit)
            if rows[0].doc_id in ids:
                raise DocumentError("duplicate_document")
        except (DocumentError, OSError) as error:
            code = str(error) if isinstance(error, DocumentError) else "read_failed"
            print(json.dumps({"job_id": job, "status": "failed", "error_code": code}))
            raise DocumentError(code) from error
        ids.add(rows[0].doc_id)
        print(json.dumps({"job_id": job, "status": "parsed", "doc_id": rows[0].doc_id,
                          "chunks": len(rows), "warnings": warnings}))
        all_rows.extend(c.model_dump() for c in rows)
    target.parent.mkdir(parents=True, exist_ok=True)
    with target.open("x", encoding="utf8") as output:
        json.dump(all_rows, output, ensure_ascii=False, indent=2)
    return len(all_rows)


if __name__ == "__main__":
    cli = argparse.ArgumentParser(description=__doc__)
    cli.add_argument("files", nargs="+", type=Path)
    cli.add_argument("--output", type=Path, required=True)
    cli.add_argument("--tenant", default="demo")
    cli.add_argument("--kb", required=True)
    cli.add_argument("--limit", type=int, default=420)
    args = cli.parse_args()
    try:
        print("chunks:", build(args.files, args.output, args.tenant, args.kb, args.limit))
    except (OSError, ValueError) as exc:
        cli.exit(1, f"导出失败，未导入任何片段。{exc}\n")
