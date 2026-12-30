import json
import re
from pathlib import Path
import os
from urllib.parse import urlsplit
from uuid import UUID

from dotenv import load_dotenv
from .credentials import local_key

ROOT = Path(__file__).resolve().parents[2]
COURSE = os.getenv("QA_PROFILE") == "course"
load_dotenv(ROOT / (".env.course" if COURSE else ".env"))
(ROOT / "data").mkdir(exist_ok=True)
DB_URL = os.getenv("DB_URL", "sqlite://data/qa.sqlite3")
MODE = os.getenv("SEARCH_MODE", "local")
TASK1_URL = os.getenv("TASK1_URL", "http://127.0.0.1:8010")
TASK1_BASES = json.loads(os.getenv("TASK1_KB_MAP", "{}"))
if MODE not in {"mock", "local", "http", "course"}:
    raise RuntimeError("Invalid search mode")
if MODE == "course" and not COURSE:
    raise RuntimeError("Set QA_PROFILE=course before starting the backend")


def validate_hub(url, bases, *, course):
    if not isinstance(bases, dict):
        raise ValueError("TASK1_KB_MAP must be a tenant -> knowledge base -> UUID object")
    if course and not bases:
        return
    target = urlsplit(url)
    if (target.scheme not in {"http", "https"} or not target.hostname or target.port == 0
            or target.username is not None or target.query or target.fragment):
        raise ValueError("Invalid Knowledge Hub URL")
    for tenant, mapping in bases.items():
        if not isinstance(mapping, dict) or (course and tenant != "demo"):
            raise ValueError("Invalid TASK1_KB_MAP tenant or mapping")
        for kb, value in mapping.items():
            if course and (not re.fullmatch(r"[1-9][0-9]{0,9}", kb) or int(kb) > 2147483647):
                raise ValueError("Course mapping keys must be positive MySQL knowledge_base.id values")
            try:
                UUID(value)
            except (ValueError, TypeError, AttributeError):
                raise ValueError("TASK1_KB_MAP requires Knowledge Hub UUIDs") from None


if MODE in {"http", "course"}:
    validate_hub(TASK1_URL, TASK1_BASES, course=COURSE)


def course_hub_id(tenant, kb):
    """Only explicitly mapped course libraries use the remote index."""
    if COURSE and kb in TASK1_BASES.get(tenant, {}):
        return str(UUID(TASK1_BASES[tenant][kb]))
    return None


LOCAL_CORPUS = ROOT / "data" / "chunks.json"
EVALUATION_TOKEN = os.getenv("EVALUATION_TOKEN", "").strip()
EVALUATION_KBS = tuple(filter(None, (kb.strip() for kb in os.getenv("EVALUATION_KBS", "fixture").split(","))))
if EVALUATION_TOKEN and (len(EVALUATION_TOKEN) < 24 or not EVALUATION_TOKEN.isascii()
                         or EVALUATION_TOKEN in {os.getenv("DEEPSEEK_API_KEY")}):
    raise RuntimeError("Use a separate evaluation token of at least 24 ASCII characters")
MAX_ROUNDS = 3
AGENTIC = os.getenv("QA_AGENTIC", "on" if COURSE else "off") == "on"
MAX_CALLS = 6

# Bound to a numeric MySQL ID during course startup. SQLite uses its own ID.
ENTERPRISE_ID = "enterprise"
BGE_COURSE = COURSE and os.getenv("QA_DUAL_BGE") == "1"
DEEPSEEK_KBS = set(filter(None, os.getenv("QA_DEEPSEEK_KBS", "").split(",")))
DEMO_VECTORS = COURSE and os.getenv("COURSE_DEMO_VECTORS") == "1"
DASH_ON = COURSE and not BGE_COURSE and os.getenv("COURSE_ONLINE") == "1"
workspace = os.getenv("DASHSCOPE_WORKSPACE", "").strip() if COURSE else ""
if workspace and not re.fullmatch("[a-zA-Z0-9-]+", workspace):
    raise RuntimeError("Invalid DashScope workspace ID")
DASH_URL = f"https://{workspace}.cn-beijing.maas.aliyuncs.com" if workspace else "https://dashscope.aliyuncs.com"
EMBED_KEY = os.getenv("DASHSCOPE_API_KEY", "").strip() if DASH_ON else ""
if DASH_ON and not EMBED_KEY:
    raise RuntimeError("Set DASHSCOPE_API_KEY before enabling course models")
GENERATION = ("qwen" if DASH_ON else "extract") if COURSE else os.getenv("GENERATION_MODE", "auto")
if BGE_COURSE and DEEPSEEK_KBS:
    GENERATION = "deepseek"
if GENERATION not in {"auto", "extract", "deepseek"} and not DASH_ON:
    raise RuntimeError("Invalid GENERATION_MODE")
API_KEY = EMBED_KEY if DASH_ON else "" if GENERATION == "extract" else (os.getenv("DEEPSEEK_API_KEY", "").strip() or local_key())
if EVALUATION_TOKEN and EVALUATION_TOKEN == API_KEY:
    raise RuntimeError("Evaluation and generation credentials must differ")
if GENERATION == "auto" or (BGE_COURSE and GENERATION == "deepseek" and not API_KEY):
    GENERATION = "deepseek" if API_KEY else "extract"
MODEL = "qwen-plus" if DASH_ON else os.getenv("DEEPSEEK_MODEL", "deepseek-flash")
def online_for(kb):
    if GENERATION == "extract" or not kb:
        return False
    # Only an explicit global opt-in on the dual database profile covers future libraries.
    if BGE_COURSE and DEEPSEEK_KBS == {"*"}:
        return bool(API_KEY)
    if kb == ENTERPRISE_ID:
        return False
    return not BGE_COURSE or (kb in DEEPSEEK_KBS and bool(API_KEY))


ALL_KB = '__all__'


def request_online(state):
    return state.get("mode") != "extract" and all(online_for(k) for k in (state.get("scopes") or [state.get("kb_id")]))


MODEL_TIMEOUT = float(os.getenv("DEEPSEEK_TIMEOUT", "25"))
ROUND_LIMIT = int(os.getenv("QA_MAX_OUTPUT_TOKENS", "512"))
TOTAL_LIMIT = int(os.getenv("QA_TOTAL_TOKENS", "8192"))
if not (0 < MODEL_TIMEOUT <= 120 and 0 < ROUND_LIMIT <= 4096 and TOTAL_LIMIT > 0):
    raise RuntimeError("Invalid generation limits")


def orm_options(models):
    """Pass the pinned MySQL server key as bytes to asyncmy."""
    modules = {"models": models}
    key = os.getenv("MYSQL_SERVER_PUBLIC_KEY_FILE")
    if not key or not DB_URL.startswith("mysql://"):
        return {"db_url": DB_URL, "modules": modules}
    from tortoise.backends.base.config_generator import generate_config
    settings = generate_config(DB_URL, modules)
    settings["connections"]["default"]["credentials"]["server_public_key"] = Path(key).read_bytes()
    return {"config": settings}


RETRIEVAL_ENGINE = "bge" if BGE_COURSE else os.getenv("RETRIEVAL_ENGINE", "baseline")
VECTOR_STORE = os.getenv("VECTOR_STORE", "sqlite")
VECTOR_DSN = os.getenv("VECTOR_DSN", "")
if RETRIEVAL_ENGINE not in {"baseline", "bge"} or VECTOR_STORE not in {"sqlite", "pgvector"}:
    raise RuntimeError("Invalid retrieval configuration")
if VECTOR_STORE == "pgvector" and not VECTOR_DSN:
    raise RuntimeError("Set VECTOR_DSN before enabling pgvector")

HYDE_MODE = "qwen" if BGE_COURSE else os.getenv("HYDE_MODE", "off")
if HYDE_MODE not in {"off", "qwen"}:
    raise RuntimeError("HYDE_MODE must be off or qwen")

ENTITY_REVIEW = os.getenv("ENTITY_REVIEW", "auto")
EVIDENCE_CALIBRATION = os.getenv("EVIDENCE_CALIBRATION", "off") == "on"
ANSWERABILITY_REVIEW = os.getenv("ANSWERABILITY_REVIEW", "off") == "on"
EVIDENCE_SUFFICIENCY = ANSWERABILITY_REVIEW or os.getenv("EVIDENCE_SUFFICIENCY", "off") == "on"
EVIDENCE_CALIBRATION = EVIDENCE_CALIBRATION or EVIDENCE_SUFFICIENCY
if ENTITY_REVIEW not in {"auto", "rules", "neural"}:
    raise RuntimeError("ENTITY_REVIEW must be auto, rules or neural")
