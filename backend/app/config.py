from pathlib import Path
import os
from urllib.parse import urlsplit

from dotenv import load_dotenv

ROOT = Path(__file__).resolve().parents[2]
load_dotenv(ROOT / ".env")
(ROOT / "data").mkdir(exist_ok=True)
DB_URL = os.getenv("DB_URL", "sqlite://data/qa.sqlite3")
MODE = os.getenv("SEARCH_MODE", "local")
TASK1_URL = os.getenv("TASK1_URL", "http://127.0.0.1:8010")
TOKEN = os.getenv("TASK1_TOKEN", "local-adapter")
if MODE not in {"local", "http"}:
    raise RuntimeError("SEARCH_MODE must be local or http")
if MODE == "http":
    url = urlsplit(TASK1_URL)
    if url.hostname not in {"127.0.0.1", "localhost", "::1"} and (
        url.scheme != "https" or TOKEN == "local-adapter" or not TOKEN
    ):
        raise RuntimeError("Remote adapter needs HTTPS and a separate token")
MAX_ROUNDS = 3
ROUND_LIMIT = 360
TOTAL_LIMIT = 800
