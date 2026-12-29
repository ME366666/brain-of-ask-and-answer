import asyncio
import threading
import urllib.request

import uvicorn
from fastapi import FastAPI
from scripts import course_server, course_start


def test_browser_receives_live_address_once(monkeypatch):
    app = FastAPI()
    results = []
    done = threading.Event()

    @app.get("/")
    def home():
        return {"ok": True}

    def visit(url):
        try:
            with urllib.request.build_opener(urllib.request.ProxyHandler({})).open(url, timeout=5) as r:
                results.append((url, r.status))
            return True
        finally:
            done.set()

    monkeypatch.setattr(course_server.webbrowser, "open", visit)

    async def check():
        server = course_server.DesktopServer(uvicorn.Config(app, host="127.0.0.1", port=0, log_config=None))
        task = asyncio.create_task(server.serve())
        try:
            assert await asyncio.to_thread(done.wait, 8)
            port = server.servers[0].sockets[0].getsockname()[1]
            assert results == [(f"http://127.0.0.1:{port}/", 200)]
        finally:
            server.should_exit = True
            await task

    asyncio.run(check())


def test_no_browser_when_startup_aborted(monkeypatch):
    async def abort(server, sockets=None):
        server.should_exit = True

    monkeypatch.setattr(uvicorn.Server, "startup", abort)
    calls = []
    monkeypatch.setattr(course_server.threading, "Thread", lambda **kw: calls.append(kw))
    server = course_server.DesktopServer(uvicorn.Config(FastAPI(), log_config=None))
    asyncio.run(server.startup())
    assert calls == []


def test_manual_fallback(monkeypatch, capsys):
    monkeypatch.setattr(course_server.webbrowser, "open", lambda url: False)
    course_server.open_page("http://127.0.0.1:8108/")
    assert "http://127.0.0.1:8108/" in capsys.readouterr().out


def test_launcher_selects_browser_and_headless(monkeypatch):
    commands = []
    monkeypatch.setattr(course_start, "run", lambda *args: commands.append(args))
    monkeypatch.setenv("COURSE_APP_PORT", "8121")
    course_start.serve(open_browser=True)
    course_start.serve(open_browser=False)
    assert commands[0][1:] == ("-m", "scripts.course_server", "8121")
    assert commands[1][2] == "uvicorn" and commands[1][-1] == "8121"
