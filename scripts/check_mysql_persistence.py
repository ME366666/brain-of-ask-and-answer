"""Run against a fresh local MySQL instance, never the configured business DB."""
import os
import secrets
import shutil
import socket
import subprocess
import sys
import tempfile
import time
from pathlib import Path


def probe():
    from fastapi.testclient import TestClient
    from backend.app.main import app
    from backend.app.accounts import Account

    credentials = {"username": "probe", "password": secrets.token_hex(16)}

    async def promote(uid):
        await Account.filter(id=uid).update(role="admin")

    def login(client):
        response = client.post("/api/auth/login", json=credentials)
        response.raise_for_status()
        client.headers["Authorization"] = "Bearer " + response.json()["access_token"]

    with TestClient(app) as client:
        created = client.post("/api/auth/register", json=credentials)
        created.raise_for_status()
        uid = created.json()["id"]
        client.portal.call(promote, uid)
        login(client)
        catalog = "/api/knowledge-bases"
        created_base = client.post(catalog, json={"name": "Probe"})
        created_base.raise_for_status()
        key = created_base.json()["id"]
        path = catalog + "/" + key
        client.patch(path, json={"name": "Renamed"}).raise_for_status()
        member = "/api/knowledge-bases/hr/members/" + uid
        client.put(member, json={"permission": "read"}).raise_for_status()
        reply = client.post("/api/chat", json={"kb_id": "hr", "question": "年假怎么请"})
        reply.raise_for_status()
        result = reply.json()
        assert result["status"] == "answered"
        history = "/api/sessions/" + result["session_id"] + "/messages"
        citation = "/api/citations/" + result["request_id"] + "/1"

    # Close and reopen the ASGI lifespan and database connection pool.
    with TestClient(app) as client:
        login(client)
        assert set(client.get("/api/auth/me").json()["kb_ids"]) == {"hr", key}
        assert client.get(catalog + "/managed").json() == [
            {"id": key, "name": "Renamed", "description": ""}]
        client.delete(path).raise_for_status()
        assert client.get(history).json()[0]["result"] == result
        assert client.get(citation).json() == result["citations"][0]
        client.delete(member).raise_for_status()

    with TestClient(app) as client:
        login(client)
        assert client.get("/api/knowledge-bases").json() == []
        assert client.get(history).status_code == client.get(citation).status_code == 404
    print("MySQL persistence OK: login, membership, messages, citations, revocation")


def main():
    server = shutil.which("mysqld")
    if not server or not __debug__:
        raise SystemExit("Use normal Python with mysqld on PATH")
    with tempfile.TemporaryDirectory(prefix="qa-mysql-") as tmp:
        root = Path(tmp)
        args = [server, "--no-defaults", f"--datadir={root / 'data'}", "--console"]
        subprocess.run([*args, "--initialize-insecure"], check=True, cwd=root)
        password = secrets.token_hex(24)
        init = root / "init.sql"
        init.write_text(
            f"ALTER USER 'root'@'localhost' IDENTIFIED BY '{secrets.token_hex(24)}';\n"
            "CREATE DATABASE qa CHARACTER SET utf8mb4;\n"
            f"CREATE USER 'qa'@'127.0.0.1' IDENTIFIED BY '{password}';\n"
            "GRANT ALL ON qa.* TO 'qa'@'127.0.0.1';\n", encoding="ascii")
        with socket.socket() as sock:
            sock.bind(("127.0.0.1", 0))
            port = sock.getsockname()[1]
        if os.name == "nt":
            args.append("--no-monitor")
        proc = subprocess.Popen([*args, "--mysqlx=OFF", "--bind-address=127.0.0.1",
                                 f"--port={port}", f"--init-file={init}"], cwd=root)
        try:
            for _ in range(150):
                if proc.poll() is not None:
                    raise RuntimeError("Temporary MySQL failed to start")
                try:
                    with socket.create_connection(("127.0.0.1", port), timeout=.3) as conn:
                        if conn.recv(1):
                            break
                except OSError:
                    pass
                time.sleep(.2)
            else:
                raise TimeoutError("MySQL readiness timeout")
            os.environ["MYSQL_SERVER_PUBLIC_KEY_FILE"] = str(root / "data" / "public_key.pem")
            os.environ.update(DB_URL=f"mysql://qa:{password}@127.0.0.1:{port}/qa",
                              SEARCH_MODE="mock", GENERATION_MODE="extract",
                              QA_ALLOW_DEMO="0", QA_JWT_SECRET=secrets.token_hex(32))
            probe()
        finally:
            proc.terminate()
            proc.wait(timeout=30)


if __name__ == "__main__":
    main()
