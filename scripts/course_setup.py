"""Stage the reviewed 12/28 course exports for new Docker volumes only."""
import argparse
import hashlib
from pathlib import Path
import re
import secrets

ROOT = Path(__file__).resolve().parents[1]
MYSQL = "4e47eb3ad3f9beefe704de03d449fd217b81b744fc3b72f7911fe91cac15412a"
VECTOR = "74d32312a721654c5de9f54fda9ca623f410397639beda6696d1ee61ea7ba57a"


def reviewed(path, digest):
    raw = path.read_bytes()
    if hashlib.sha256(raw).hexdigest() != digest:
        raise ValueError(f"Unexpected SQL version: {path.name}. Review the schema and seed first.")
    return raw.decode("utf-8-sig").replace("\r\n", "\n")


def prepare(folder, root=ROOT):
    sql = reviewed(folder / "ai_rag.sql", MYSQL)
    pg = reviewed(folder / "ai_rag_vector.sql", VECTOR)
    # Do not import personal accounts, log history, endpoints or provider secrets.
    tables = re.findall(r"^CREATE TABLE .*?^\) ENGINE[^\n]+;", sql, re.M | re.S)
    if len(tables) != 25:
        raise ValueError("Incomplete MySQL schema")
    seed = re.findall(r"^INSERT INTO `(?:knowledge_base|knowledge_document|knowledge_chunk|"
                      r"qa_app|qa_app_kb|chunk_strategy|retrieval_strategy)` VALUES .*?;$", sql, re.M)
    if sum(s.startswith("INSERT INTO `knowledge_chunk`") for s in seed) != 121:
        raise ValueError("Incomplete seed")
    mysql = "\n".join(["SET NAMES utf8mb4;", *tables, *seed])
    pg = re.sub(r"^DROP (?:TABLE|SEQUENCE) IF EXISTS public\.knowledge_chunk_vector[^\n]*;", "", pg, flags=re.M)
    target = root / "data/course"
    target.mkdir(parents=True, exist_ok=True)
    for filename, text in [("mysql.sql", mysql), ("vector.sql", pg)]:
        if re.search(r"^DROP ", text, re.M):
            raise ValueError("Destructive SQL")
        path = target / filename
        if not path.exists():
            with path.open("x", encoding="utf8", newline="\n") as f:
                f.write(text + "\n")
        elif path.read_text(encoding="utf8") != text + "\n":
            raise ValueError(f"Staged file changed: {filename}")
    env = root / ".env.course"
    if not env.exists():
        db, pgpass, admin, jwt = (secrets.token_hex(32) for _ in range(4))
        with env.open("x", encoding="utf8") as f:
            f.write(f"""MYSQL_PASSWORD={db}
MYSQL_ROOT_PASSWORD={admin}
POSTGRES_PASSWORD={pgpass}
DB_URL=mysql://qa:{db}@127.0.0.1:13306/ai_rag
VECTOR_DSN=postgresql://postgres:{pgpass}@127.0.0.1:5432/ai_rag_vector
QA_JWT_SECRET={jwt}
QA_ALLOW_DEMO=0
QA_PROFILE=course
QA_AGENTIC=on
GENERATION_MODE=extract
SEARCH_MODE=course
VECTOR_STORE=pgvector
RETRIEVAL_ENGINE=baseline
EVALUATION_KBS=
EVALUATION_TOKEN=
COURSE_ONLINE=0
DASHSCOPE_WORKSPACE=
DASHSCOPE_API_KEY=
""")
    print("Course files ready. Existing volumes and credentials unchanged.")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("folder", type=Path)
    prepare(parser.parse_args().folder)
