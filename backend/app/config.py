from pathlib import Path
import os
from urllib.parse import urlsplit

from dotenv import load_dotenv
from .credentials import local_key

ROOT = Path(__file__).resolve().parents[2]
load_dotenv(ROOT / ".env")
(ROOT / "data").mkdir(exist_ok=True)
DB_URL = os.getenv("DB_URL", "sqlite://data/qa.sqlite3")
MODE = os.getenv("SEARCH_MODE", "local")
TASK1_URL = os.getenv("TASK1_URL", "http://127.0.0.1:8010")
TOKEN = os.getenv("TASK1_TOKEN", "local-adapter")
if MODE not in {"mock", "local", "http"}:
    raise RuntimeError("SEARCH_MODE must be mock, local or http")
if MODE == "http":
    url = urlsplit(TASK1_URL)
    if url.hostname not in {"127.0.0.1", "localhost", "::1"} and (
        url.scheme != "https" or TOKEN == "local-adapter" or not TOKEN
    ):
        raise RuntimeError("Remote adapter needs HTTPS and a separate token")
LOCAL_CORPUS = ROOT / "data" / "chunks.json"
EVALUATION_TOKEN = os.getenv("EVALUATION_TOKEN", "").strip()
EVALUATION_KBS = tuple(filter(None, (kb.strip() for kb in os.getenv("EVALUATION_KBS", "fixture").split(","))))
if EVALUATION_TOKEN and (len(EVALUATION_TOKEN) < 24 or not EVALUATION_TOKEN.isascii()
                         or EVALUATION_TOKEN in {TOKEN, os.getenv("DEEPSEEK_API_KEY")}):
    raise RuntimeError("Use a separate evaluation token of at least 24 ASCII characters")
MAX_ROUNDS = 3

GENERATION = os.getenv("GENERATION_MODE", "auto")
if GENERATION not in {"auto", "extract", "deepseek"}:
    raise RuntimeError("Invalid GENERATION_MODE")
API_KEY = "" if GENERATION == "extract" else (os.getenv("DEEPSEEK_API_KEY", "").strip() or local_key())
if EVALUATION_TOKEN and EVALUATION_TOKEN == API_KEY:
    raise RuntimeError("Evaluation and generation credentials must differ")
if GENERATION == "auto":
    GENERATION = "deepseek" if API_KEY else "extract"
MODEL = os.getenv("DEEPSEEK_MODEL", "deepseek-flash")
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
