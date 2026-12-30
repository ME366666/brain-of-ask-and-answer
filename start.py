"""从干净目录自动创建项目级虚拟环境。"""
import argparse
from pathlib import Path
import os
import subprocess
import sys
import venv
import threading
import webbrowser
import time
import urllib.request

ROOT = Path(__file__).resolve().parent
os.chdir(ROOT)
os.environ.setdefault("PYTHONUTF8", "1")
parser = argparse.ArgumentParser()
parser.add_argument("--test", action="store_true")
parser.add_argument("--offline", action="store_true", help="Run the legacy SQLite test environment")
parser.add_argument("--check", action="store_true", help="Initialize and verify the course databases")
parser.add_argument("--setup", action="store_true")
parser.add_argument("--no-browser", action="store_true")
parser.add_argument("--port", type=int, default=int(os.getenv("COURSE_APP_PORT", "8000")))
args = parser.parse_args()
if not (args.test or args.setup or args.offline):
    os.environ["COURSE_APP_PORT"] = str(args.port)
    options = [flag for flag in ("--no-browser", "--check") if flag in sys.argv[1:]]
    raise SystemExit(subprocess.call([sys.executable, "-m", "scripts.course_start", *options]))
if args.check:
    parser.error("--check requires the course profile")
if args.offline:
    os.environ["QA_PROFILE"] = "offline"
if args.test:
    os.environ["QA_AGENTIC"] = "off"
else:
    os.environ.setdefault("QA_AGENTIC", "on")
if sys.version_info[:2] != (3, 11):
    raise SystemExit("Please install 64-bit Python 3.11 and use py -3.11 start.py")
exe = ROOT / ".venv" / ("Scripts/python.exe" if os.name=="nt" else "bin/python")
if not exe.is_file():
    print("Creating .venv ...", flush=True)
    venv.create(ROOT / ".venv", with_pip=True)
cmd = [str(exe), "-m"]
pip = cmd + ["pip", "install", "--disable-pip-version-check", "-r", "requirements.txt"]
if os.name == "nt" and (ROOT / "wheelhouse").is_dir():
    pip.extend(["--no-index", "--find-links", "wheelhouse"])
subprocess.run(pip+["-q"],check=True)
if args.setup:
    raise SystemExit(0)
if args.test:
    raise SystemExit(subprocess.call(cmd+["pytest", "tests", "-q"]))
url = f"http://127.0.0.1:{args.port}"
def open_when_ready():
    for _ in range(60):
        time.sleep(.5)
        try:
            with urllib.request.urlopen(url + "/api/health", timeout=1) as r:
                if r.status == 200:
                    webbrowser.open(url)
                    return
        except OSError:
            pass
if not args.no_browser:
    threading.Thread(target=open_when_ready, daemon=True).start()
print(url, flush=True)
try:
    raise SystemExit(subprocess.call(cmd + ["uvicorn", "backend.app.main:app",
                                             "--host", "127.0.0.1", "--port", str(args.port)]))
except KeyboardInterrupt:
    pass
