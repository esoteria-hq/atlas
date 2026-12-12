"""Real-process cold-start end-to-end tests: runs `atlas setup` and `atlas serve` as subprocesses
against an empty ATLAS_HOME over real HTTP and WebSocket (no TestClient, no pre-copied DB)."""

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
import time
from collections.abc import Callable, Generator
from contextlib import contextmanager
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from typing import Any, cast

import httpx
import httpx2
import pytest
from websockets.exceptions import InvalidStatus
from websockets.sync.client import ClientConnection
from websockets.sync.client import connect as ws_connect
from websockets.typing import Subprotocol

from atlas.vault_key_needed import NO_VAULT_KEY
from tests.fakes.fake_model_server import FakeModelServer, Served
from tests.fakes.fake_openai import FakeOpenAI, ToolCall
from tests.fakes.side_calls import is_side_call

pytestmark = pytest.mark.no_database

type Json = dict[str, Any]

_VAULT_KEY_A = base64.urlsafe_b64encode(bytes(range(1, 33))).decode()
_VAULT_KEY_B = base64.urlsafe_b64encode(bytes(range(33, 65))).decode()
_START_TIMEOUT = 30.0
_STOP_TIMEOUT = 15.0


def _free_port() -> int:
    with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as sock:
        sock.bind(("127.0.0.1", 0))
        return int(sock.getsockname()[1])


def _clean_env(home: Path, *, vault_key: str | None) -> dict[str, str]:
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


def _atlas_bin() -> str:
    return str(Path(sys.executable).with_name("atlas"))


def _run_atlas(
    home: Path, args: list[str], *, vault_key: str | None = _VAULT_KEY_A
) -> subprocess.CompletedProcess[str]:
    return subprocess.run(
        [_atlas_bin(), *args],
        env=_clean_env(home, vault_key=vault_key),
        capture_output=True,
        text=True,
        timeout=30.0,
        check=False,
    )


def _setup_profile(home: Path, port: int) -> str:
    result = _run_atlas(home, ["setup", "--address", f"http://127.0.0.1:{port}"])
    assert result.returncode == 0, f"atlas setup failed: {result.stderr}"
    client = cast(Json, json.loads((home / "client.json").read_text(encoding="utf-8")))
    assert client["self_hosted"] is True
    assert client["server_url"] == f"http://127.0.0.1:{port}"
    return str(client["token"])


class _LiveWs:
    """Real WebSocket JSON-RPC client speaking Atlas's `atlas-bearer.<token>` subprotocol."""

    def __init__(self, socket_conn: ClientConnection) -> None:
        self._ws = socket_conn
        self._next_id = 1
        self.events: list[Json] = []

    def call(self, method: str, params: Json | None = None, *, timeout: float = 20.0) -> Json:
        req_id = self._next_id
        self._next_id += 1
        self._ws.send(
            json.dumps({"jsonrpc": "2.0", "id": req_id, "method": method, "params": params or {}})
        )
        deadline = time.monotonic() + timeout
        while True:
            remaining = max(0.1, deadline - time.monotonic())
            raw = self._ws.recv(timeout=remaining)
            frame = cast(Json, json.loads(raw))
            if frame.get("method") == "event":
                self.events.append(cast(Json, frame["params"]))
                continue
            assert frame.get("id") == req_id, f"unexpected frame: {frame}"
            assert "error" not in frame, f"{method} returned error: {frame['error']}"
            return cast(Json, frame["result"])

    def wait_for_event(
        self, predicate: Callable[[Json], bool], *, timeout: float = 25.0
    ) -> list[Json]:
        for idx, event in enumerate(self.events):
            if predicate(event):
                return self.events[: idx + 1]
        deadline = time.monotonic() + timeout
        while time.monotonic() < deadline:
            remaining = max(0.1, deadline - time.monotonic())
            try:
                raw = self._ws.recv(timeout=remaining)
            except TimeoutError:
                break
            frame = cast(Json, json.loads(raw))
            if frame.get("method") == "event":
                event = cast(Json, frame["params"])
                self.events.append(event)
                if predicate(event):
                    return list(self.events)
        raise AssertionError(f"timed out waiting for event; received: {self.events}")


@contextmanager
def _live_engine(
    home: Path, port: int, token: str, *, vault_key: str | None = _VAULT_KEY_A
) -> Generator[subprocess.Popen[str]]:
    proc = subprocess.Popen(
        [_atlas_bin(), "serve", "--host", "127.0.0.1", "--port", str(port)],
        env=_clean_env(home, vault_key=vault_key),
        stdout=subprocess.PIPE,
        stderr=subprocess.PIPE,
        text=True,
    )
    deadline = time.monotonic() + _START_TIMEOUT
    headers = {"Authorization": f"Bearer {token}"}
    ready = False
    try:
        while time.monotonic() < deadline:
            if proc.poll() is not None:
                out, err = proc.communicate(timeout=5.0)
                raise AssertionError(
                    f"atlas serve exited early ({proc.returncode})\nstdout:\n{out}\nstderr:\n{err}"
                )
            try:
                resp = httpx.get(f"http://127.0.0.1:{port}/health", headers=headers, timeout=1.0)
                if resp.status_code == 200:
                    ready = True
                    break
            except httpx.HTTPError:
                pass
            time.sleep(0.1)
        assert ready, f"atlas serve did not become ready on port {port} within {_START_TIMEOUT}s"
        yield proc
    finally:
        if proc.poll() is None:
            proc.send_signal(signal.SIGTERM)
            try:
                proc.wait(timeout=_STOP_TIMEOUT)
            except subprocess.TimeoutExpired:
                proc.kill()
                proc.wait(timeout=5.0)


@contextmanager
def _live_ws(port: int, token: str) -> Generator[_LiveWs]:
    with ws_connect(
        f"ws://127.0.0.1:{port}/ws",
        subprotocols=[Subprotocol(f"atlas-bearer.{token}")],
        open_timeout=10.0,
    ) as sock:
        yield _LiveWs(sock)


@contextmanager
def _loopback_model_server(fake_openai: FakeOpenAI) -> Generator[str]:
    """Serves `FakeModelServer` over loopback TCP HTTP so subprocess `atlas serve` talks to it."""
    port = _free_port()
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
        thread.join(timeout=5.0)


def test_cold_boot_creates_database_enforces_auth_and_runs_all_loops(tmp_path: Path) -> None:
    home = tmp_path / "fresh-home"
    port = _free_port()
    token = _setup_profile(home, port)

    assert not (home / "atlas.db").exists()
    with _live_engine(home, port, token):
        assert (home / "atlas.db").is_file()

        unauth = httpx.get(f"http://127.0.0.1:{port}/health", timeout=5.0)
        assert unauth.status_code == 401

        with (
            pytest.raises(InvalidStatus),
            ws_connect(f"ws://127.0.0.1:{port}/ws", open_timeout=5.0),
        ):
            pass

        health = httpx.get(
            f"http://127.0.0.1:{port}/health",
            headers={"Authorization": f"Bearer {token}"},
            timeout=5.0,
        )
        assert health.status_code == 200
        body = cast(Json, health.json())
        assert body["ok"] is True
        loops = cast(list[Json], body["loops"])
        assert len(loops) > 0
        unhealthy = [
            loop
            for loop in loops
            if loop.get("state") != "running"
            or loop.get("failure") is not None
            or loop.get("restarts") != 0
        ]
        assert unhealthy == []


def test_cold_start_first_chat_streams_over_live_websocket(tmp_path: Path) -> None:
    home = tmp_path / "chat-home"
    port = _free_port()
    token = _setup_profile(home, port)
    fake_openai = FakeOpenAI(side_calls=is_side_call)
    fake_openai.reply(
        ToolCall("SendToUser", {"content": "Cold-start chat works.", "end_turn": True})
    )

    with (
        _loopback_model_server(fake_openai) as model_url,
        _live_engine(home, port, token),
        _live_ws(port, token) as ws,
    ):
        saved_model = ws.call(
            "model_key.save",
            {"provider": "model-server", "model": "qwen3:4b", "address": model_url},
        )
        assert saved_model["use"] == "own-key"
        assert saved_model["model"] == "qwen3:4b"

        created = ws.call("session.create")
        session_id = str(created["session_id"])
        submitted = ws.call(
            "prompt.submit",
            {"session_id": session_id, "text": "Hello from cold start"},
        )
        assert submitted["status"] in {"streaming", "queued"}

        ws.wait_for_event(
            lambda event: (
                event.get("type") == "message.complete" and event.get("session_id") == session_id
            )
        )
        history = ws.call("session.history", {"session_id": session_id})
        messages = cast(list[Json], history["messages"])
        assert [msg["role"] for msg in messages] == ["rep", "atlas"], (messages, ws.events)
        atlas_parts = cast(list[Json], messages[1]["parts"])
        shown = [part["content"] for part in atlas_parts if part.get("kind") == "message"]
        assert shown == ["Cold-start chat works."]


def test_cold_start_vault_sealing_and_routine_survive_clean_restart(tmp_path: Path) -> None:
    home = tmp_path / "restart-home"
    port = _free_port()
    token = _setup_profile(home, port)

    with _live_engine(home, port, token) as first_proc:
        with _live_ws(port, token) as ws:
            status_before = ws.call("vault.status")
            assert status_before["available"] is True
            assert status_before["sealed_entries"] == 0

            saved_login = ws.call(
                "vault.save_login",
                {
                    "login": {
                        "sites": ["https://acme.example"],
                        "username": "dana",
                        "password": "correct-horse-9",
                    }
                },
            )
            login_id = str(saved_login["id"])

            status_after = ws.call("vault.status")
            assert status_after["sealed_entries"] == 1

            saved_routine = ws.call(
                "routine.save",
                {
                    "name": "Monday check",
                    "instruction": "Review open renewal deals and summarize changes.",
                    "trigger": {"kind": "schedule", "cron": "0 9 * * 1", "timezone": "UTC"},
                },
            )
            routine_id = str(saved_routine["routine"]["id"])

        first_proc.send_signal(signal.SIGTERM)
        exit_code = first_proc.wait(timeout=_STOP_TIMEOUT)
        assert exit_code in (0, -signal.SIGTERM)

    second_port = _free_port()
    with _live_engine(home, second_port, token), _live_ws(second_port, token) as ws:
        status_restarted = ws.call("vault.status")
        assert status_restarted["available"] is True
        assert status_restarted["sealed_entries"] == 1

        entries = cast(list[Json], ws.call("vault.list")["entries"])
        assert [entry["id"] for entry in entries] == [login_id]
        assert "correct-horse-9" not in json.dumps(entries)

        routines = cast(list[Json], ws.call("routine.list")["routines"])
        assert any(r["id"] == routine_id and r["name"] == "Monday check" for r in routines)


def test_cold_start_refuses_to_boot_when_vault_key_is_missing_or_wrong(tmp_path: Path) -> None:
    home = tmp_path / "vault-guard-home"
    port = _free_port()
    token = _setup_profile(home, port)

    with _live_engine(home, port, token, vault_key=_VAULT_KEY_A), _live_ws(port, token) as ws:
        ws.call(
            "vault.save_login",
            {
                "login": {
                    "sites": ["https://bank.example"],
                    "username": "alex",
                    "password": "sealed-secret-value",
                }
            },
        )

    missing_key = _run_atlas(
        home, ["serve", "--host", "127.0.0.1", "--port", str(_free_port())], vault_key=None
    )
    assert missing_key.returncode == NO_VAULT_KEY
    assert "Vault key is missing" in missing_key.stderr
    assert (home / "engine-cant-start.txt").is_file()

    wrong_key = _run_atlas(
        home, ["serve", "--host", "127.0.0.1", "--port", str(_free_port())], vault_key=_VAULT_KEY_B
    )
    assert wrong_key.returncode == NO_VAULT_KEY
    assert "doesn't match" in wrong_key.stderr
    assert (home / "engine-cant-start.txt").is_file()

    recovered_port = _free_port()
    with _live_engine(home, recovered_port, token, vault_key=_VAULT_KEY_A):
        assert not (home / "engine-cant-start.txt").exists()
        with _live_ws(recovered_port, token) as ws:
            assert ws.call("vault.status")["available"] is True


def test_cold_start_self_hosted_search_and_mcp_settings_work_over_live_ws(tmp_path: Path) -> None:
    home = tmp_path / "settings-home"
    port = _free_port()
    token = _setup_profile(home, port)

    with _live_engine(home, port, token), _live_ws(port, token) as ws:
        search_before = ws.call("web_search.get")
        assert search_before["picked"] is None
        assert any(p["id"] == "free" for p in cast(list[Json], search_before["providers"]))

        search_after = ws.call("web_search.choose", {"provider": "free"})
        assert search_after["picked"] == "free"

        assert ws.call("mcp.list")["connections"] == []
        catalog = cast(list[Json], ws.call("mcp.catalog")["presets"])
        assert len(catalog) > 0
