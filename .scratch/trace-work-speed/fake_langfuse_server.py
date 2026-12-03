"""The tests' fake Langfuse (`tests/fakes/fake_langfuse.py`) served on a local port, so a real
engine's copy reaches it over HTTP. It keeps each span's trace and span id, not the exports
themselves (a backlog's exports are gigabytes), and answers `GET /_stats` with what arrived.

    uv run python .scratch/trace-work-speed/fake_langfuse_server.py <port>"""

import json
import sys
from collections import Counter
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from threading import Lock

import httpx

from tests.fakes.fake_langfuse import FakeLangfuse

fake = FakeLangfuse()
lock = Lock()
spans: Counter[tuple[str, str]] = Counter()
traces: set[str] = set()
received = {"exports": 0, "bytes": 0, "not_ok": 0}


class Handler(BaseHTTPRequestHandler):
    def _answer(self) -> None:
        length = int(self.headers.get("content-length") or 0)
        content = self.rfile.read(length) if length else b""
        if self.path == "/_stats":
            with lock:
                body = json.dumps(
                    {
                        **received,
                        "traces": len(traces),
                        "spans": sum(spans.values()),
                        "spans_sent_twice": sum(1 for n in spans.values() if n > 1),
                    }
                ).encode()
            self._send(200, body)
            return
        request = httpx.Request(
            self.command,
            f"http://langfuse.test{self.path}",
            headers=dict(self.headers.items()),
            content=content,
        )
        with lock:
            answer = fake._handle(request)
            for export in fake.exports:
                received["exports"] += 1
                for resource in export["resourceSpans"]:
                    for scope in resource["scopeSpans"]:
                        for span in scope["spans"]:
                            traces.add(span["traceId"])
                            spans[(span["traceId"], span["spanId"])] += 1
            fake.exports.clear()
            received["bytes"] += len(content)
            if not answer.is_success:
                received["not_ok"] += 1
        self._send(answer.status_code, answer.read())

    def _send(self, status: int, body: bytes) -> None:
        self.send_response(status)
        self.send_header("content-type", "application/json")
        self.send_header("content-length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    do_GET = do_POST = do_DELETE = do_PUT = _answer

    def log_message(self, format: str, *args: object) -> None:
        pass


if __name__ == "__main__":
    ThreadingHTTPServer(("127.0.0.1", int(sys.argv[1])), Handler).serve_forever()
