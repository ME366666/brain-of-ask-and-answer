"""Local fixture server. Python standard library only."""
import json
from pathlib import Path
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer


def key(body):
    return (body["kb_id"], body["question"], body.get("top_k", 5),
            body.get("rerank_enabled", True), body.get("previous_question", ""))


class Handler(BaseHTTPRequestHandler):
    def do_POST(self):
        if self.path != "/api/evaluation/query":
            return self.send_error(404)
        try:
            length = int(self.headers.get("Content-Length", 0))
            if not 0 < length <= 16384:
                raise ValueError()
            data = json.loads(self.rfile.read(length))
            record = records.get(key(data))
        except (ValueError, KeyError, TypeError):
            return self.send_error(422)
        if record is None:
            return self.send_error(404, "Fixture not recorded")
        content = json.dumps(record, ensure_ascii=False).encode()
        self.send_response(200)
        self.send_header("Content-Type", "application/json")
        self.send_header("Content-Length", str(len(content)))
        self.end_headers()
        self.wfile.write(content)


if __name__ == "__main__":
    records = {}
    for line in Path(__file__).with_name("runs.jsonl").read_text(encoding="utf8").splitlines():
        row = json.loads(line)
        records.setdefault(key(row["request"]), row["response"])
    ThreadingHTTPServer(("127.0.0.1", 8765), Handler).serve_forever()
