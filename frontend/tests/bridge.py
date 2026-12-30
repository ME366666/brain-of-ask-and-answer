"""Serve the compiled UI test via stdin using an isolated in-memory database."""
import os
import sys
import json
from pathlib import Path

sys.stdin.reconfigure(encoding="utf8")
sys.stdout.reconfigure(encoding="utf8")
sys.path.insert(0, str(Path(__file__).resolve().parents[2]))
os.environ.update(QA_PROFILE="offline", DB_URL="sqlite://:memory:", QA_ALLOW_DEMO="1", QA_AGENTIC="on", SEARCH_MODE="local",
                  GENERATION_MODE="extract", RETRIEVAL_ENGINE="baseline")
from fastapi.testclient import TestClient
from backend.app.main import app
from backend.app import config
import tempfile

with tempfile.TemporaryDirectory() as temp, TestClient(app) as client:
    config.LOCAL_CORPUS = Path(temp)/"chunks.json"
    from backend.app.accounts import Account, Membership

    async def make_admin(uid):
        await Account.filter(id=uid).update(role="admin")

    async def make_employee(uid):
        await Account.filter(id=uid).update(role="employee")

    async def grant(uid):
        await Membership.create(account_id=uid, tenant="demo", kb_id="hr", permission="manage")

    async def revoke(uid):
        await Membership.filter(account_id=uid).delete()

    for line in sys.stdin:
        req = json.loads(line)
        if req["url"] == "fixture-online-scope":
            # Test an all-online policy only after replacing the provider with the local stub.
            assert config.API_KEY == "mock"
            config.online_for = lambda kb: True
            print(json.dumps(dict(id=req["id"], status=204, body="")), flush=True)
            continue
        if req["url"] == "fixture-model":
            # All provider calls fail locally. Exercise the actual failure and recovery UI.
            from backend.app import deepseek
            async def unavailable(*args, **kwargs):
                raise deepseek.ModelFailure("model_unavailable")
            deepseek.complete = unavailable
            config.GENERATION = "deepseek"
            config.API_KEY = "mock"
            print(json.dumps(dict(id=req["id"], status=204, body="")), flush=True)
            continue
        fixtures = {"fixture-grant": grant, "fixture-revoke": revoke, "fixture-admin": make_admin,
                    "fixture-employee": make_employee}
        if req["url"] in fixtures:
            client.portal.call(fixtures[req["url"]], req["uid"])
            print(json.dumps(dict(id=req["id"], status=204, body="")), flush=True)
            continue
        files = {"file": (req["file"]["name"], req["file"]["text"].encode("utf8"))} if "file" in req else None
        res = client.request(req.get("method", "GET"), req["url"], headers=req["headers"],
                             content=req.get("body"), files=files)
        print(json.dumps(dict(id=req["id"], status=res.status_code, body=res.text)), flush=True)
