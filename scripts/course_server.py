"""Open the local UI only after this server has bound its listening socket."""
import sys
import threading
import webbrowser

import uvicorn


def open_page(url):
    try:
        if webbrowser.open(url):
            return
    except (OSError, webbrowser.Error):
        pass
    print(f"无法自动打开浏览器，请手动访问 {url}", flush=True)


class DesktopServer(uvicorn.Server):
    async def startup(self, sockets=None):
        await super().startup(sockets=sockets)
        if self.started and not self.should_exit:
            port = self.servers[0].sockets[0].getsockname()[1]
            url = f"http://127.0.0.1:{port}/"
            threading.Thread(target=open_page, args=(url,), daemon=True).start()


if __name__ == "__main__":
    DesktopServer(uvicorn.Config("backend.app.main:app", host="127.0.0.1", port=int(sys.argv[1]))).run()
