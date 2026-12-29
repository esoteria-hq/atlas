"""Shared subprocess harness for cold-start end-to-end tests."""

from __future__ import annotations

import asyncio
import base64
import json
import os
import signal
import socket
import subprocess
import sys
import threading
from collections.abc import Callable, Generator
from contextlib import contextmanager
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from typing import Any, cast

import httpx
import httpx2
from websockets.sync.client import ClientConnection
from websockets.sync.client import connect as ws_connect
from websockets.typing import Subprotocol

from tests.fakes.fake_model_server import FakeModelServer, Served
from tests.fakes.fake_openai import FakeOpenAI
from tests.waits import HANG_GUARD, until

type Json = dict[str, Any]

VAULT_KEY_A = base64.urlsafe_b64encode(bytes(range(1, 33))).decode()
VAULT_KEY_B = base64.urlsafe_b64encode(bytes(range(33, 65))).decode()


def free_port() -> int:
    with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as sock:
        sock.bind(("127.0.0.1", 0))
        return int(sock.getsockname()[1])


def clean_env(home: Path, *, vault_key: str | None) -> dict[str, str]:
    env = {
        k: v
        for k, v in os.environ.items()
        if not k.startswith("ATLAS_")
        and k
        not in {
            "OPENAI_API_KEY",
            "DEEPSEEK_API_KEY",
            "ANTHROPIC_API_KEY",
            "MOONSHOT_API_KEY",
            "GEMINI_API_KEY",
        }
    }
    env["ATLAS_HOME"] = str(home)
    if vault_key is not None:
        env["ATLAS_VAULT_KEY"] = vault_key
    return env


def atlas_bin() -> str:
    return str(Path(sys.executable).with_name("atlas"))


def run_atlas(
    home: Path, args: list[str], *, vault_key: str | None = VAULT_KEY_A
) -> subprocess.CompletedProcess[str]:
    return subprocess.run(
        [atlas_bin(), *args],
        env=clean_env(home, vault_key=vault_key),
        capture_output=True,
        text=True,
        timeout=HANG_GUARD,
        check=False,
    )


def setup_profile(home: Path, port: int) -> str:
    result = run_atlas(home, ["setup", "--address", f"http://127.0.0.1:{port}"])
    assert result.returncode == 0, f"atlas setup failed: {result.stderr}"
    client = cast(Json, json.loads((home / "client.json").read_text(encoding="utf-8")))
    assert client["self_hosted"] is True
    assert client["server_url"] == f"http://127.0.0.1:{port}"
    return str(client["token"])


class LiveWs:
    """Real WebSocket JSON-RPC client speaking Atlas's `atlas-bearer.<token>` subprotocol."""

    def __init__(self, socket_conn: ClientConnection) -> None:
        self._ws = socket_conn
        self._next_id = 1
        self.events: list[Json] = []

    def call(self, method: str, params: Json | None = None) -> Json:
        req_id = self._next_id
        self._next_id += 1
        self._ws.send(
            json.dumps({"jsonrpc": "2.0", "id": req_id, "method": method, "params": params or {}})
        )
        while True:
            raw = self._ws.recv(timeout=HANG_GUARD)
            frame = cast(Json, json.loads(raw))
            if frame.get("method") == "event":
                self.events.append(cast(Json, frame["params"]))
                continue
            assert frame.get("id") == req_id, f"unexpected frame: {frame}"
            assert "error" not in frame, f"{method} returned error: {frame['error']}"
            return cast(Json, frame["result"])

    def wait_for_event(self, predicate: Callable[[Json], bool]) -> list[Json]:
        for idx, event in enumerate(self.events):
            if predicate(event):
                return self.events[: idx + 1]
        while True:
            raw = self._ws.recv(timeout=HANG_GUARD)
            frame = cast(Json, json.loads(raw))
            if frame.get("method") == "event":
                event = cast(Json, frame["params"])
                self.events.append(event)
                if predicate(event):
                    return list(self.events)


@contextmanager
def live_engine(
    home: Path, port: int, token: str, *, vault_key: str | None = VAULT_KEY_A
) -> Generator[subprocess.Popen[str]]:
    proc = subprocess.Popen(
        [atlas_bin(), "serve", "--host", "127.0.0.1", "--port", str(port)],
        env=clean_env(home, vault_key=vault_key),
        stdout=subprocess.PIPE,
        stderr=subprocess.PIPE,
        text=True,
    )
    headers = {"Authorization": f"Bearer {token}"}

    def _ready() -> bool:
        if proc.poll() is not None:
            out, err = proc.communicate(timeout=HANG_GUARD)
            raise AssertionError(
                f"atlas serve exited early ({proc.returncode})\nstdout:\n{out}\nstderr:\n{err}"
            )
        try:
            resp = httpx.get(f"http://127.0.0.1:{port}/health", headers=headers, timeout=HANG_GUARD)
            return resp.status_code == 200
        except httpx.HTTPError:
            return False

    try:
        until(_ready)
        yield proc
    finally:
        if proc.poll() is None:
            proc.send_signal(signal.SIGTERM)
            try:
                proc.wait(timeout=HANG_GUARD)
            except subprocess.TimeoutExpired:
                proc.kill()
                proc.wait(timeout=HANG_GUARD)


@contextmanager
def live_ws(port: int, token: str) -> Generator[LiveWs]:
    with ws_connect(
        f"ws://127.0.0.1:{port}/ws",
        subprotocols=[Subprotocol(f"atlas-bearer.{token}")],
        open_timeout=10.0,
    ) as sock:
        yield LiveWs(sock)


@contextmanager
def loopback_model_server(fake_openai: FakeOpenAI) -> Generator[str]:
    """Serves `FakeModelServer` over loopback TCP HTTP so subprocess `atlas serve` talks to it."""
    port = free_port()
    host = f"127.0.0.1:{port}"
    fake = FakeModelServer({"qwen3:4b": Served(window=131_072)}, host=host, openai=fake_openai)

    class _Handler(BaseHTTPRequestHandler):
        def do_GET(self) -> None:
            self._forward("GET")

        def do_POST(self) -> None:
            self._forward("POST")

        def _forward(self, method: str) -> None:
            length = int(self.headers.get("Content-Length", "0"))
            body = self.rfile.read(length) if length > 0 else b""
            req = httpx2.Request(
                method,
                f"http://{host}{self.path}",
                headers=dict(self.headers.items()),
                content=body,
            )

            async def _run() -> tuple[int, list[tuple[str, str]], bytes]:
                response = await fake.handle_async_request(req)
                payload = await response.aread()
                return response.status_code, list(response.headers.items()), payload

            status, resp_headers, payload = asyncio.run(_run())
            self.send_response(status)
            for name, value in resp_headers:
                if name.lower() not in {"transfer-encoding", "connection", "content-length"}:
                    self.send_header(name, value)
            self.send_header("Content-Length", str(len(payload)))
            self.end_headers()
            self.wfile.write(payload)

        def log_message(self, format: str, *args: object) -> None:
            return

    server = ThreadingHTTPServer(("127.0.0.1", port), _Handler)
    thread = threading.Thread(target=server.serve_forever, daemon=True)
    thread.start()
    try:
        yield f"http://{host}"
    finally:
        server.shutdown()
        server.server_close()
        thread.join(timeout=HANG_GUARD)
