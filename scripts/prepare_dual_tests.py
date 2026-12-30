"""Create isolated, local test volumes without altering the working course profile."""
import os
from pathlib import Path
import shutil
import subprocess

from scripts.course_setup import prepare, ROOT


def main():
    root = ROOT / "data/qa-isolated"
    os.environ.update(COURSE_MYSQL_PORT="13307", COURSE_PG_PORT="15433",
                      COURSE_PG_CONTAINER="qa-v12-verify-pg")
    for key in ("MYSQL_PASSWORD", "MYSQL_ROOT_PASSWORD", "POSTGRES_PASSWORD"):
        os.environ.pop(key, None)
    prepare(root=root, demo=True)
    shutil.copyfile(ROOT / "compose.course.yaml", root / "compose.course.yaml")
    subprocess.run(["docker", "compose", "--env-file", ".env.course", "-f", "compose.course.yaml",
                    "-p", "qa-v12-verify", "up", "-d", "--wait"], cwd=root, check=True)


if __name__ == "__main__":
    main()
