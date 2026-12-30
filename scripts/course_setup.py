"""Stage the reviewed 12/28 course exports for new Docker volumes only."""
import argparse
import hashlib
from pathlib import Path
import re
import secrets
import os

ROOT = Path(__file__).resolve().parents[1]
SOURCE = ROOT / "infra/database"
MYSQL = "4e47eb3ad3f9beefe704de03d449fd217b81b744fc3b72f7911fe91cac15412a"
VECTOR = "74d32312a721654c5de9f54fda9ca623f410397639beda6696d1ee61ea7ba57a"


def published_sql():
    return tuple((SOURCE / engine / "01_init.sql").read_text(encoding="utf8").rstrip()
                 for engine in ("mysql", "postgres"))


def reviewed(path, digest):
    raw = path.read_bytes()
    if hashlib.sha256(raw).hexdigest() != digest:
        raise ValueError(f"Unexpected SQL version: {path.name}. Review the schema and seed first.")
    return raw.decode("utf-8-sig").replace("\r\n", "\n")


def source_file(folder, stem):
    canonical = folder / (stem + ".sql")
    if canonical.is_file():
        return canonical
    copies = [p for p in folder.glob(stem + "(*).sql")
              if re.fullmatch(re.escape(stem) + r"\(\d+\)\.sql", p.name)]
    if len(copies) != 1:
        raise SystemExit(f"请在 {folder} 放入唯一的 {stem}.sql（也支持带下载编号的文件名）。")
    return copies[0]


def teacher_sql(folder):
    sql = reviewed(source_file(folder, "ai_rag"), MYSQL)
    pg = reviewed(source_file(folder, "ai_rag_vector"), VECTOR)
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
    # Retain numeric application IDs and relations, without publishing the old sharing codes.
    mysql, changed = re.subn(r"^(INSERT INTO `qa_app` VALUES \((\d+), '[^']+', ')[0-9a-f]{16}'",
                             r"\1course-\2'", mysql, flags=re.M)
    if changed != 3:
        raise ValueError("Unexpected course sharing codes")

    # Keep both copies of the text identical. Do not publish device passwords.
    def clean(text):
        text = re.sub(r"(默认密码\s+)[\w@.-]+", r"\1[已隐藏]", text)
        return "\n".join(line.rstrip() for line in text.splitlines()).rstrip()
    return clean(mysql), clean(pg)


def prepare(folder=None, root=ROOT):
    target = root / "data/course"
    env = root / ".env.course"
    files = [target / filename for filename in ("mysql.sql", "vector.sql")]
    if folder is None and env.is_file() and all(p.is_file() for p in files):
        if "虚构演示数据" in files[0].read_text(encoding="utf8"):
            raise SystemExit("检测到旧演示库。请按 docs/课程双库.md 切换到独立课程卷，已有数据已保留。")
        print("保留本机已有配置与初始化数据。")
        return
    if folder is None:
        if env.exists() or any(p.exists() for p in files):
            raise SystemExit("课程环境缺少部分文件，请先核对 .env.course 与 data/course，未覆盖原数据。")
        source = root / "teacher-data"
        mysql, pg = teacher_sql(source) if source.is_dir() else published_sql()
    else:
        mysql, pg = teacher_sql(folder)
    mysql_port = int(os.getenv("COURSE_MYSQL_PORT", "13306"))
    pg_port = int(os.getenv("COURSE_PG_PORT", "5432"))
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
    if not env.exists():
        db, pgpass, admin, jwt = (secrets.token_hex(32) for _ in range(4))
        with env.open("x", encoding="utf8") as f:
            f.write(f"""MYSQL_PASSWORD={db}
MYSQL_ROOT_PASSWORD={admin}
POSTGRES_PASSWORD={pgpass}
DB_URL=mysql://qa:{db}@127.0.0.1:{mysql_port}/ai_rag
VECTOR_DSN=postgresql://postgres:{pgpass}@127.0.0.1:{pg_port}/ai_rag_vector
QA_JWT_SECRET={jwt}
COURSE_MYSQL_PORT={mysql_port}
COURSE_PG_PORT={pg_port}
QA_ALLOW_DEMO=0
QA_PROFILE=course
QA_AGENTIC=on
GENERATION_MODE=extract
SEARCH_MODE=course
TASK1_URL=http://127.0.0.1:8010
TASK1_KB_MAP={{}}
VECTOR_STORE=pgvector
RETRIEVAL_ENGINE=baseline
EVALUATION_KBS=
EVALUATION_TOKEN=
QA_DUAL_BGE=1
QA_COURSE_GENERATION=auto
COURSE_ONLINE=0
DASHSCOPE_WORKSPACE=
DASHSCOPE_API_KEY=
""")
    print("Course files ready. Existing volumes and credentials unchanged.")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("folder", type=Path, nargs="?")
    prepare(parser.parse_args().folder)
