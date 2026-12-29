"""Produce two UTF-8 initialization scripts from the same fictional corpus."""
import json
from pathlib import Path

from backend.app.ai.demo_vectors import features

SOURCE = Path(__file__).resolve().parents[1] / "infra/database"


def literal(value):
    if "\\" in value or "\x00" in value:
        raise ValueError("Invalid seed text")
    return "'" + value.replace("'", "''") + "'"


def render():
    mysql = [(SOURCE / "mysql/01_init.sql").read_text(encoding="utf8")]
    pg = [(SOURCE / "postgres/01_init.sql").read_text(encoding="utf8")]
    for kb in json.loads((SOURCE / "demo.json").read_text(encoding="utf8")):
        key = int(kb["id"])
        name = literal(kb["name"])
        title = literal(kb["title"])
        count = len(kb["chunks"])
        mysql.extend([
            "INSERT INTO knowledge_base (id,name,description,embedding_model_id,document_count,chunk_count) "
            f"VALUES ({key},{name},'虚构演示数据',2,1,{count});",
            f"INSERT INTO qa_app (id,name,app_code,chat_model_id) VALUES ({key},{name},'demo-{key}',1);",
            f"INSERT INTO qa_app_kb (app_id,kb_id) VALUES ({key},{key});",
            "INSERT INTO knowledge_document (id,kb_id,name,parse_status,chunk_count) "
            f"VALUES ({key},{key},{title},'解析完成',{count});",
        ])
        for pos, text in enumerate(kb["chunks"], 1):
            cid = key * 1000 + pos
            body = literal(text)
            mysql.append("INSERT INTO knowledge_chunk (id,kb_id,document_id,chunk_index,content,char_count,title_path) "
                         f"VALUES ({cid},{key},{key},{pos},{body},{len(text)},'第{pos}条');")
            pg.append("INSERT INTO demo_chunk_vector (chunk_id,kb_id,document_id,content,embedding) "
                      f"VALUES ({cid},{key},{key},{body},'{features(text)}');")
    return "\n".join(mysql), "\n".join(pg)
