"""用已切分 JSON 原子替换本地整份语料。启动中的服务下次检索即可读到。"""
import argparse
from pathlib import Path
from tempfile import NamedTemporaryFile

from backend.app import config
from backend.app.ai.local import parse
from backend.app.identity import DEMO


def install(source: Path, replace: bool):
    data = source.read_bytes()
    rows = parse(data)
    allowed = {(u.tenant_id, kb) for u in DEMO.values() for kb in u.kb_ids}
    if any((c.tenant_id, c.kb_id) not in allowed for c in rows):
        raise ValueError("Unknown tenant or knowledge base for demo identities")
    target = config.LOCAL_CORPUS
    if target.exists() and not replace:
        raise FileExistsError("Back up data/chunks.json first, then use --replace")
    with NamedTemporaryFile(dir=target.parent, delete=False) as tmp:
        tmp.write(data)
    try:
        Path(tmp.name).replace(target)
    finally:
        Path(tmp.name).unlink(missing_ok=True)
    return len(rows)


if __name__ == "__main__":
    cli = argparse.ArgumentParser(description=__doc__)
    cli.add_argument("file", type=Path)
    cli.add_argument("--replace", action="store_true")
    args = cli.parse_args()
    print("Imported chunks:", install(args.file, args.replace))
