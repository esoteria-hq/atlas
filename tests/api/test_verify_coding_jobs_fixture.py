"""Integration tests for the verify-atlas `coding-jobs` fixture engine and driver registration."""

from __future__ import annotations

import asyncio
import importlib.util
import json
import socket
import subprocess
import sys
import threading
import time
from collections.abc import Generator
from contextlib import contextmanager
from pathlib import Path
from typing import Any

import httpx
import pytest
import uvicorn
from websockets.sync.client import connect as ws_connect

from atlas import paths
from atlas.api import auth
from tests.waits import HANG_GUARD

type Json = dict[str, Any]

REPO = Path(__file__).resolve().parents[2]
SKILL = REPO / ".claude/skills/verify-atlas"
AUTH_HEADERS = {"Authorization": "Bearer dev"}


def _free_port() -> int:
    with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as sock:
        sock.bind(("127.0.0.1", 0))
        return int(sock.getsockname()[1])


def _load_engine_module() -> Any:
    path = SKILL / "coding-jobs-engine.py"
    assert path.is_file(), f"missing fixture engine at {path}"
    spec = importlib.util.spec_from_file_location("verify_coding_jobs_engine", path)
    assert spec is not None and spec.loader is not None
    module = importlib.util.module_from_spec(spec)
    sys.modules[spec.name] = module
    sys.path.insert(0, str(SKILL))
    try:
        spec.loader.exec_module(module)
    finally:
        if sys.path and sys.path[0] == str(SKILL):
            sys.path.pop(0)
        sys.modules.pop(spec.name, None)
    return module


def _rpc(port: int, method: str, params: Json | None = None) -> Json:
    with ws_connect(
        f"ws://127.0.0.1:{port}/ws",
        additional_headers=AUTH_HEADERS,
        open_timeout=10,
        close_timeout=5,
    ) as sock:
        frame_out = {"jsonrpc": "2.0", "id": "1", "method": method, "params": params or {}}
        sock.send(json.dumps(frame_out))
        deadline = time.monotonic() + 15.0
        while time.monotonic() < deadline:
            raw = sock.recv(timeout=max(0.1, deadline - time.monotonic()))
            frame = json.loads(raw)
            if frame.get("id") == "1":
                assert "error" not in frame, frame
                return frame["result"]
    raise AssertionError(f"timed out waiting for RPC {method}")


def _cards_for(port: int, session_id: str) -> list[Json]:
    return _rpc(port, "coding_job.list", {"session_id": session_id})["cards"]


@contextmanager
def _running_fixture(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Generator[int]:
    verify_home = tmp_path / ".verify" / "test-run" / "home"
    verify_home.mkdir(parents=True)
    monkeypatch.setenv("ATLAS_HOME", str(verify_home))
    monkeypatch.setenv("ATLAS_VERIFY_ROOT", str(tmp_path / ".verify"))
    auth.save_token("dev")

    module = _load_engine_module()
    port = _free_port()
    app = module.app_factory(port)
    config = uvicorn.Config(app, host="127.0.0.1", port=port, access_log=False, log_level="error")
    server = uvicorn.Server(config)
    thread = threading.Thread(target=lambda: asyncio.run(server.serve()), daemon=True)
    thread.start()
    try:
        deadline = time.monotonic() + 15.0
        while time.monotonic() < deadline:
            try:
                resp = httpx.get(f"http://127.0.0.1:{port}/health", headers=AUTH_HEADERS, timeout=1)
                if resp.status_code == 200:
                    break
            except httpx.HTTPError:
                pass
            time.sleep(0.1)
        else:
            raise AssertionError("coding-jobs fixture engine did not become healthy")
        yield port
    finally:
        server.should_exit = True
        thread.join(timeout=10)
        paths.models_file = lambda: REPO / "config" / "models.yaml"


def _post_fixture(base: str, action: str, body: Json | None = None) -> Json:
    resp = httpx.post(
        f"{base}/_fixture/coding-job/{action}",
        headers=AUTH_HEADERS,
        json=body or {},
        timeout=10,
    )
    assert resp.status_code == 200, resp.text
    return resp.json()


def _verify_running_and_stop(port: int, base: str) -> None:
    running = _post_fixture(base, "seed-running")
    assert running["state"] == "working"
    job_id, session_id = running["job_id"], running["session_id"]

    harnesses = _rpc(port, "coding_harness.read")
    assert harnesses["computer_connected"] is True
    assert harnesses["default_agent"] == "pi"
    assert next(p for p in harnesses["presets"] if p["id"] == "goose")["installed"] is True

    listed = _cards_for(port, session_id)
    assert len(listed) == 1 and listed[0]["id"] == job_id
    assert listed[0]["state"] == "working" and listed[0]["changes"]["files"] == 2

    work = _rpc(port, "coding_job.work", {"job_id": job_id})
    assert work["unavailable"] is None and len(work["entries"]) >= 2
    assert any(entry["steps"] for entry in work["entries"])

    diff = _rpc(port, "coding_job.diff", {"job_id": job_id})
    assert diff["unavailable"] is None and len(diff["files"]) == 2 and "@@" in diff["patch"]

    stopped = _rpc(port, "coding_job.stop", {"job_id": job_id, "request_key": "req-stop-1"})["card"]
    assert stopped["state"] == "stopped"


def _verify_diff_and_auth_recovery(port: int, base: str) -> None:
    diff_seeded = _post_fixture(base, "seed-diff")
    diff_card = _cards_for(port, diff_seeded["session_id"])[0]
    assert diff_card["state"] == "done" and diff_card["pull_request"]["state"] == "open"
    diff_view = _rpc(port, "coding_job.diff", {"job_id": diff_seeded["job_id"]})
    assert len(diff_view["files"]) == 2 and "+    return RateLimiter" in diff_view["patch"]

    auth_seeded = _post_fixture(base, "seed-auth-expired")
    auth_card = _cards_for(port, auth_seeded["session_id"])[0]
    assert auth_card["state"] == "failed"
    assert auth_card["error"] is not None and "sign" in auth_card["error"].lower()

    retried = _rpc(
        port,
        "coding_job.reply",
        {
            "job_id": auth_seeded["job_id"],
            "text": "Retry after signing in again.",
            "mode": "steer",
            "request_key": "req-retry-1",
        },
    )["card"]
    assert retried["state"] == "working" and retried["error"] is None

    _post_fixture(base, "advance", {"job_id": auth_seeded["job_id"], "state": "done"})
    now_card: Json = retried
    deadline = time.monotonic() + 5.0
    while time.monotonic() < deadline:
        now_card = _cards_for(port, auth_seeded["session_id"])[0]
        if now_card["state"] == "done":
            break
        time.sleep(0.1)
    assert now_card["state"] == "done"


def test_coding_jobs_fixture_registered_and_isolated_in_driver_modes() -> None:
    modes = (SKILL / "fixture-modes.mjs").as_uri()
    script = f"""
import assert from 'node:assert/strict';
import {{FIXTURES, fixtureEnvironment, fixtureLabel, scriptedFixture}} from {modes!r};
assert.equal(FIXTURES['coding-jobs'], 'coding-jobs-engine.py');
assert.equal(scriptedFixture('coding-jobs'), true);
const env = fixtureEnvironment('coding-jobs', {{
  OPENAI_API_KEY: 'sk-test',
  DEEPSEEK_API_KEY: 'ds-test',
  MOONSHOT_API_KEY: 'ms-test',
}});
assert.equal(env.OPENAI_API_KEY, undefined);
assert.equal(env.DEEPSEEK_API_KEY, undefined);
assert.equal(env.MOONSHOT_API_KEY, undefined);
assert.match(fixtureLabel('coding-jobs'), /scripted coding-jobs fixture: real engine and UI/);
"""
    checked = subprocess.run(
        ["node", "--input-type=module", "-e", script],
        capture_output=True,
        text=True,
        timeout=HANG_GUARD,
        check=False,
    )
    assert checked.returncode == 0, checked.stderr


def test_coding_jobs_fixture_scenarios_rpc_and_evidence(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    with _running_fixture(tmp_path, monkeypatch) as port:
        base = f"http://127.0.0.1:{port}"
        assert httpx.get(f"{base}/_fixture/evidence", timeout=5).status_code == 401
        unauth = httpx.post(f"{base}/_fixture/coding-job/seed-running", json={}, timeout=5)
        assert unauth.status_code == 401

        _verify_running_and_stop(port, base)
        _verify_diff_and_auth_recovery(port, base)

        state = httpx.get(f"{base}/_fixture/coding-job/state", headers=AUTH_HEADERS, timeout=5)
        assert state.status_code == 200 and state.json()["device_connected"] is True

        settle = httpx.post(f"{base}/_fixture/settle", headers=AUTH_HEADERS, json={}, timeout=5)
        assert settle.status_code == 200 and settle.json()["settled"] is True

        evidence = httpx.get(f"{base}/verification/evidence", headers=AUTH_HEADERS, timeout=5)
        assert evidence.status_code == 200
        ev_data = evidence.json()
        assert ev_data["device_connected"] is True
        methods = {r["method"] for r in ev_data["device_requests"]}
        assert {
            "coding.check",
            "coding.transcript",
            "coding.diff",
            "coding.stop",
            "coding.reply",
        } <= methods
