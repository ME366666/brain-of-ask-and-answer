"""Repeated, concurrent SSE checks on explicitly isolated Docker volumes."""
import json
import math
import secrets
import socket
import threading
import time
from concurrent.futures import ThreadPoolExecutor

import httpx
import uvicorn
from fastapi.testclient import TestClient
from scripts.check_dual_qa import accounts, app, config


def main():
    clients = []
    with TestClient(app) as c:
        kb = config.ENTERPRISE_ID
        for i in range(20):
            creds = dict(username="load"+secrets.token_hex(6), password=secrets.token_urlsafe(20))
            uid = c.post("/api/auth/register", json=creds).json()["data"]["id"]
            token = c.post("/api/auth/login", json=creds).json()["data"]["access_token"]

            async def grant():
                await accounts.Membership.create(account_id=uid, tenant="demo", kb_id=kb, permission="read")
                await accounts.Membership.create(account_id=uid, tenant="demo", kb_id="207", permission="read")

            c.portal.call(grant)
            clients.append({"token": token})
        # Check a genuine semantic query in a second scope.
        result = c.post("/api/chat", headers=clients[0],
                        json={"kb_id":"207", "question":"年假提前几天申请？"}).json()["data"]
        assert result["status"] == "answered" and "5" in result["answer"], result["answer"]
        assert all(r["kb_id"] == "207" for r in result["citations"])
        print("Second KB OK", flush=True)

    with socket.socket() as sock:
        sock.bind(("127.0.0.1", 0))
        port = sock.getsockname()[1]
        server = uvicorn.Server(uvicorn.Config(app, log_level="error", access_log=False))
        thread = threading.Thread(target=server.run, kwargs={"sockets":[sock]}, daemon=True)
        thread.start()
        try:
            for _ in range(600):
                if server.started:
                    break
                time.sleep(.1)
            assert server.started
            with httpx.Client(base_url=f"http://127.0.0.1:{port}", trust_env=False, timeout=150) as client:
                sessions = set()
                for n in (1, 5, 10, 20):
                    barrier = threading.Barrier(n, timeout=15)

                    def one(i):
                        q, gold = [
                            ("ERR-3011 如何处理？", "ERR-3011"),
                            ("普通员工去北京出差住宿上限是多少？", "500 元"),
                            ("ERR-3012 的触发条件是什么？", "ERR-3012"),
                            ("整机质保多长时间？", "24 个月"),
                            ("二类城市出差伙食补贴是多少？", "100 元")
                        ][i % 5]
                        barrier.wait()
                        start = time.perf_counter()
                        first = done = None
                        with client.stream("POST", "/api/chat/stream", headers=clients[i],
                                           json=dict(kb_id=kb,question=q)) as response:
                            for line in response.iter_lines():
                                if line.startswith("event: "):
                                    event = line[7:]
                                if line.startswith("data: "):
                                    if event == "delta" and first is None:
                                        first = time.perf_counter()-start
                                    if event == "done":
                                        done = json.loads(line[6:])
                        assert done and first and gold in done["answer"] and done["status"] == "answered", (i, done and done["status"])
                        assert done["citations"] and all(r["kb_id"] == kb for r in done["citations"])
                        return (first, time.perf_counter()-start, done["session_id"], done["request_id"])

                    with ThreadPoolExecutor(max_workers=n) as pool:
                        begin = time.perf_counter()
                        rows = list(pool.map(one, range(n)))
                        elapsed = time.perf_counter()-begin
                    for i, (_, _, sid, rid) in enumerate(rows):
                        assert sid not in sessions
                        sessions.add(sid)
                        assert client.get(f"/api/citations/{rid}/1", headers=clients[(i+1)%20]).json()["code"] == "404"
                    p95 = sorted(r[1] for r in rows)[math.ceil(.95*n)-1]
                    print(f"N={n} meanTTFT={sum(r[0] for r in rows)/n:.3f}s mean={sum(r[1] for r in rows)/n:.3f}s p95={p95:.3f}s QPS={n/elapsed:.2f}", flush=True)
        finally:
            server.should_exit = True
            thread.join(20)


if __name__ == "__main__":
    main()
