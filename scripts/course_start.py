"""First-run setup and idempotent Windows launcher. Standard library only."""
import hashlib
import os
from pathlib import Path
import shutil
import subprocess
import sys
import time

from scripts.course_setup import ROOT, prepare

COMPOSE = ["docker", "compose", "--env-file", ".env.course", "-f", "compose.course.yaml"]
PYTHON = ROOT / ".venv" / ("Scripts/python.exe" if os.name == "nt" else "bin/python")


BUNDLED = ROOT / "runtime/python.exe"
if BUNDLED.is_file():
    PYTHON = BUNDLED


def run(*args):
    subprocess.run(args, check=True, cwd=ROOT)


def dependencies():
    if sys.version_info[:2] != (3, 11) or sys.maxsize < 2**32:
        raise SystemExit("请安装 64 位 Python 3.11，并检查项目虚拟环境版本。")
    if PYTHON == BUNDLED:
        return
    stamp = ROOT / ".venv/course-requirements.txt"
    digest = hashlib.sha256(b"".join((ROOT / n).read_bytes()
                                     for n in ("requirements.txt", "requirements-bge.txt"))).hexdigest()
    if PYTHON.exists() and stamp.is_file() and stamp.read_text() == digest:
        return
    print("正在准备 Python 环境，首次安装需要联网，请稍候。", flush=True)
    run(sys.executable, "start.py", "--setup")
    run(PYTHON, "-m", "pip", "install", "-r", "requirements-bge.txt")
    stamp.write_text(digest)


def docker_ready():
    if not shutil.which("docker"):
        raise SystemExit("未检测到 Docker，请安装并启动 Docker Desktop。")
    def ready():
        return subprocess.run(["docker", "info"], stdout=subprocess.DEVNULL,
                              stderr=subprocess.DEVNULL).returncode == 0
    if ready():
        return
    print("正在启动 Docker Desktop…", flush=True)
    run("docker", "desktop", "start", "--detach")
    for _ in range(45):
        time.sleep(2)
        if ready():
            return
    raise SystemExit("Docker 引擎未就绪，请检查 Docker Desktop 的 Linux 容器状态。")


def main():
    os.chdir(ROOT)
    os.environ.update(PYTHONUTF8="1", QA_PROFILE="course")
    os.environ.update(QA_DUAL_BGE="1", QA_AGENTIC="on", LANGSMITH_TRACING="false",
                      LANGCHAIN_TRACING_V2="false", COURSE_ONLINE="0")
    dependencies()
    docker_ready()
    if not (ROOT / ".env.course").exists():
        project = os.getenv("COMPOSE_PROJECT_NAME", "qa-course")
        existing = subprocess.check_output(["docker", "volume", "ls", "-q", "--filter",
                                           "label=com.docker.compose.project=" + project])
        if existing.strip():
            raise SystemExit("发现已有数据库卷，缺少 .env.course。请恢复原配置，未改动现有数据。")
    prepare()
    # Use exactly the file passed to Compose, not unrelated shell credentials.
    for name in ("MYSQL_PASSWORD", "MYSQL_ROOT_PASSWORD", "POSTGRES_PASSWORD", "DB_URL", "VECTOR_DSN",
                 "QA_JWT_SECRET", "QA_COURSE_GENERATION", "SEARCH_MODE", "TASK1_URL", "TASK1_KB_MAP", "VECTOR_STORE", "RETRIEVAL_ENGINE", "QA_AGENTIC",
                 "COURSE_ONLINE", "DASHSCOPE_API_KEY", "DASHSCOPE_WORKSPACE", "EVALUATION_TOKEN", "EVALUATION_KBS"):
        os.environ.pop(name, None)
    os.environ.update(QA_AGENTIC="on", COURSE_ONLINE="0", QA_ALLOW_DEMO="0", ENTITY_REVIEW="rules")
    models = ROOT / "data/models"
    if not all(any(models.glob(name + "/*/model_quantized.onnx"))
               for name in ("bge-small-zh-v1.5", "bge-reranker-base")):
        run(PYTHON, "-m", "scripts.download_bge")
    if not any(models.glob("Qwen2.5-0.5B-Instruct/*/model_q4.onnx")):
        run(PYTHON, "-m", "scripts.download_hyde", "--model-only")
    run(*COMPOSE, "up", "-d", "--wait")
    if (ROOT / ".env.hub").is_file():
        run("docker", "compose", "--env-file", ".env.hub", "-f", "compose.hub.yaml",
            "up", "-d", "--wait", "--wait-timeout", "180", "--pull", "never")
        run(PYTHON, "-m", "scripts.hub_course", "--apply", "--startup")
    run(PYTHON, "-m", "scripts.dual_check")
    if "--check" in sys.argv:
        return
    run(PYTHON, "-m", "scripts.course_admin", "--if-missing")
    serve(open_browser="--no-browser" not in sys.argv)


def serve(*, open_browser):
    port = str(int(os.getenv("COURSE_APP_PORT", "8000")))
    print(f"打开 http://127.0.0.1:{port}/ ，按 Ctrl+C 停止问答服务。", flush=True)
    if open_browser:
        return run(PYTHON, "-m", "scripts.course_server", port)
    run(PYTHON, "-m", "uvicorn", "backend.app.main:app", "--host", "127.0.0.1", "--port", port)


if __name__ == "__main__":
    try:
        main()
    except KeyboardInterrupt:
        pass
    except subprocess.CalledProcessError as exc:
        raise SystemExit(f"启动失败，退出码 {exc.returncode}。请检查上方错误，修正后重新运行。") from None
