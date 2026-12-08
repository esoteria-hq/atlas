"""End-to-end tests for Pi (`pi --mode rpc`), generic ACP JSON-RPC 2.0 harnesses, and per-harness
isolated sandbox mounts on the cloud computer."""

from __future__ import annotations

import json
import os
import stat
import subprocess
import sys
import time
from pathlib import Path
from typing import Any

import pytest
from fastapi.testclient import TestClient
from pydantic import ValidationError

from cloud_computer import cli_logins
from cloud_computer.app import create_app
from cloud_computer.coding_agents import CodingSetup
from cloud_computer.contracts_coding import CodingHarnessSpec, CodingJobStart
from cloud_computer.keys import hash_of
from cloud_computer.terminal import coding_job_flag
from cloud_computer.terminal_sandbox import InHome, seen_logins
from tests.conftest import KEY

OWNER = {"session_id": "chat-1", "trigger": "chat", "task_id": "task-1", "folder": "chats/Site"}


def _git_repo(path: Path) -> None:
    path.mkdir(parents=True, exist_ok=True)
    for args in (
        ["git", "init", "-b", "main"],
        ["git", "config", "user.name", "Test"],
        ["git", "config", "user.email", "test@example.com"],
    ):
        subprocess.run(args, cwd=path, check=True, capture_output=True)
    (path / "README.md").write_text("hello\n")
    subprocess.run(["git", "add", "."], cwd=path, check=True, capture_output=True)
    subprocess.run(["git", "commit", "-m", "init"], cwd=path, check=True, capture_output=True)


def _write_script(path: Path, body: str) -> Path:
    path.write_text(f"#!{sys.executable}\n{body}")
    os.chmod(path, os.stat(path).st_mode | stat.S_IXUSR | stat.S_IXGRP | stat.S_IXOTH)
    return path


def _wait_done(client: TestClient, job_id: str, timeout: float = 15.0) -> dict[str, Any]:
    deadline = time.monotonic() + timeout
    while time.monotonic() < deadline:
        body = client.post("/coding/status", json={**OWNER, "job_id": job_id}).json()
        if body["state"] in ("done", "failed", "stopped", "unknown"):
            return body
        time.sleep(0.05)
    raise AssertionError(f"Job {job_id} did not settle in {timeout}s")


FAKE_PI = """
import json, sys
from pathlib import Path

def emit(obj):
    print(json.dumps(obj), flush=True)

continued = "--continue" in sys.argv[1:]
for raw in sys.stdin:
    raw = raw.strip()
    if not raw:
        continue
    msg = json.loads(raw)
    if msg.get("type") in ("prompt", "steer"):
        text = msg.get("message", "")
        emit({"id": msg.get("id"), "type": "response", "command": msg["type"], "success": True})
        emit({"type": "agent_start"})
        emit({"type": "tool_execution_start", "toolName": "write", "args": {"path": "pi.txt"}})
        Path("pi.txt").write_text(("continued:" if continued else "first:") + text + "\\n")
        emit({"type": "tool_execution_end", "toolName": "write", "isError": False})
        reply = f"Pi done ({'resumed' if continued else 'fresh'}): {text}"
        emit({"type": "message_end", "message": {"role": "user", "content": text}})
        emit({
            "type": "message_end",
            "message": {"role": "assistant", "content": [{"type": "text", "text": reply}]},
        })
        emit({"type": "agent_end", "messages": [], "willRetry": False})
"""

FAKE_ACP = """
import json, os, sys
from pathlib import Path

def emit(obj):
    print(json.dumps(obj), flush=True)

mode = "auth_error" if "--auth-error" in sys.argv[1:] else "ok"
session_id = "acp-sess-1"
for raw in sys.stdin:
    raw = raw.strip()
    if not raw:
        continue
    msg = json.loads(raw)
    method = msg.get("method")
    req_id = msg.get("id")
    if method == "initialize":
        emit({
            "jsonrpc": "2.0",
            "id": req_id,
            "result": {"protocolVersion": 1, "agentCapabilities": {"loadSession": True}},
        })
    elif method == "session/new":
        if mode == "auth_error":
            emit({
                "jsonrpc": "2.0",
                "id": req_id,
                "error": {"code": -32000, "message": "Authentication required"},
            })
            continue
        emit({"jsonrpc": "2.0", "id": req_id, "result": {"sessionId": session_id}})
    elif method == "session/load":
        session_id = msg["params"]["sessionId"]
        emit({"jsonrpc": "2.0", "id": req_id, "result": {"sessionId": session_id}})
    elif method == "session/prompt":
        prompt_text = msg["params"]["prompt"][0]["text"]
        emit({
            "jsonrpc": "2.0",
            "id": "perm-1",
            "method": "session/request_permission",
            "params": {
                "sessionId": session_id,
                "title": "Edit acp.txt",
                "options": [
                    {"optionId": "allow-1", "kind": "allow_once", "name": "Allow once"},
                    {"optionId": "deny-1", "kind": "reject_once", "name": "Reject"},
                ],
            },
        })
        perm_reply = json.loads(sys.stdin.readline())
        assert perm_reply["id"] == "perm-1"
        assert perm_reply["result"]["outcome"]["optionId"] == "allow-1"
        emit({
            "jsonrpc": "2.0",
            "method": "session/update",
            "params": {
                "sessionId": session_id,
                "update": {
                    "sessionUpdate": "tool_call",
                    "toolCallId": "tc-1",
                    "title": "Write acp.txt",
                    "kind": "edit",
                    "status": "running",
                    "rawInput": {"path": "acp.txt"},
                },
            },
        })
        Path("acp.txt").write_text(prompt_text + "\\n")
        emit({
            "jsonrpc": "2.0",
            "method": "session/update",
            "params": {
                "sessionId": session_id,
                "update": {
                    "sessionUpdate": "tool_call_update",
                    "toolCallId": "tc-1",
                    "status": "completed",
                },
            },
        })
        emit({
            "jsonrpc": "2.0",
            "method": "session/update",
            "params": {
                "sessionId": session_id,
                "update": {
                    "sessionUpdate": "agent_message_chunk",
                    "content": {"type": "text", "text": f"ACP finished: {prompt_text}"},
                },
            },
        })
        emit({"jsonrpc": "2.0", "id": req_id, "result": {"stopReason": "end_turn"}})
"""


def test_pi_coding_job_start_transcript_and_resume(tmp_path: Path) -> None:
    fake_pi = _write_script(tmp_path / "fake-pi", FAKE_PI)
    data = tmp_path / "data"
    repo = data / "home" / "repo-pi"
    _git_repo(repo)
    app = create_app(
        data_dir=data,
        key_hash=hash_of(KEY),
        coding=CodingSetup(pi_binary=str(fake_pi), poll=0.05),
    )
    with TestClient(app, headers={"Authorization": f"Bearer {KEY}"}) as client:
        started = client.post(
            "/coding/start",
            json={
                **OWNER,
                "job_id": "job-pi-1",
                "agent": "pi",
                "directory": "~/repo-pi",
                "prompt": "Create pi.txt",
                "model": "anthropic/claude-sonnet-4-5",
            },
        )
        assert started.status_code == 200, started.text
        done = _wait_done(client, "job-pi-1")
        assert done["state"] == "done", done
        assert "Pi done (fresh): Create pi.txt" in (done["summary"] or "")
        assert (repo / "pi.txt").read_text() == "first:Create pi.txt\n"

        transcript = client.post("/coding/transcript", json={**OWNER, "job_id": "job-pi-1"}).json()
        assert any(
            step["tool"] == "write" for entry in transcript["entries"] for step in entry["tools"]
        )

        resumed = client.post(
            "/coding/reply",
            json={**OWNER, "job_id": "job-pi-1", "text": "Update pi.txt"},
        )
        assert resumed.status_code == 200
        done2 = _wait_done(client, "job-pi-1")
        assert done2["state"] == "done", done2
        assert (repo / "pi.txt").read_text() == "continued:Update pi.txt\n"


def test_acp_coding_job_handshake_permissions_transcript_and_resume(tmp_path: Path) -> None:
    fake_acp = _write_script(tmp_path / "fake-acp", FAKE_ACP)
    data = tmp_path / "data"
    repo = data / "home" / "repo-acp"
    _git_repo(repo)
    app = create_app(data_dir=data, key_hash=hash_of(KEY), coding=CodingSetup(poll=0.05))
    with TestClient(app, headers={"Authorization": f"Bearer {KEY}"}) as client:
        started = client.post(
            "/coding/start",
            json={
                **OWNER,
                "job_id": "job-acp-1",
                "agent": "acp",
                "directory": "~/repo-acp",
                "prompt": "Build feature",
                "brief": "Follow tests.",
                "harness": {
                    "id": "goose",
                    "name": "Goose",
                    "command": str(fake_acp),
                    "args": ["acp"],
                    "state_dirs": [".config/goose"],
                },
            },
        )
        assert started.status_code == 200, started.text
        done = _wait_done(client, "job-acp-1")
        assert done["state"] == "done", done
        assert "ACP finished:" in (done["summary"] or "")
        assert "Follow tests." in (repo / "acp.txt").read_text()

        transcript = client.post("/coding/transcript", json={**OWNER, "job_id": "job-acp-1"}).json()
        assert any(
            step["tool"] == "Write acp.txt"
            for entry in transcript["entries"]
            for step in entry["tools"]
        )

        resumed = client.post(
            "/coding/reply",
            json={**OWNER, "job_id": "job-acp-1", "text": "Second pass"},
        )
        assert resumed.status_code == 200
        done2 = _wait_done(client, "job-acp-1")
        assert done2["state"] == "done", done2
        assert (repo / "acp.txt").read_text() == "Second pass\n"
        subprocess.run(["git", "add", "acp.txt"], cwd=repo, check=True, capture_output=True)
        subprocess.run(
            ["git", "commit", "-m", "Add acp output"], cwd=repo, check=True, capture_output=True
        )
        diff_resp = client.post("/coding/diff", json={**OWNER, "job_id": "job-acp-1"})
        assert diff_resp.status_code == 200, diff_resp.text
        diff_body = diff_resp.json()
        assert any(each["path"] == "acp.txt" for each in diff_body["files"])
        assert "Second pass" in diff_body["patch"]
        assert diff_body["truncated"] is False


def test_acp_auth_error_reports_not_signed_in(tmp_path: Path) -> None:
    fake_acp = _write_script(tmp_path / "fake-acp-auth", FAKE_ACP)
    data = tmp_path / "data"
    repo = data / "home" / "repo-acp-auth"
    _git_repo(repo)
    app = create_app(data_dir=data, key_hash=hash_of(KEY), coding=CodingSetup(poll=0.05))
    with TestClient(app, headers={"Authorization": f"Bearer {KEY}"}) as client:
        started = client.post(
            "/coding/start",
            json={
                **OWNER,
                "job_id": "job-acp-auth",
                "agent": "acp",
                "directory": "~/repo-acp-auth",
                "prompt": "Do work",
                "harness": {
                    "id": "goose",
                    "name": "Goose",
                    "command": str(fake_acp),
                    "args": ["--auth-error"],
                    "state_dirs": [],
                },
            },
        )
        assert started.status_code == 200
        ended = _wait_done(client, "job-acp-auth")
        assert ended["state"] == "failed"
        assert ended["trouble"] == "not_signed_in"


def test_acp_harness_sandbox_isolation_and_contract_validation(tmp_path: Path) -> None:
    with pytest.raises(ValidationError):
        CodingJobStart.model_validate(
            {
                **OWNER,
                "job_id": "job-missing-harness",
                "agent": "acp",
                "directory": "~/repo",
                "prompt": "Hi",
            }
        )
    with pytest.raises(ValidationError):
        CodingHarnessSpec(id="goose", name="Goose", command="goose", state_dirs=[".ssh"])
    with pytest.raises(ValidationError):
        CodingHarnessSpec(id="goose", name="Goose", command="goose", state_dirs=[".config/gh"])

    assert coding_job_flag("pi") == "pi"
    assert coding_job_flag({"agent": "acp", "id": "goose", "state_dirs": [".config/goose"]}) == {
        "agent": "acp",
        "id": "goose",
        "state_dirs": [".config/goose"],
    }
    assert coding_job_flag({"agent": "acp", "id": "goose", "state_dirs": [".ssh"]}) is False
    assert coding_job_flag({"agent": "acp", "id": "../bad", "state_dirs": []}) is False

    data = tmp_path / "data"
    home = data / "home"
    home.mkdir(parents=True)
    logins_fd = cli_logins.opened(data)
    try:
        goose_dirs = cli_logins.acp_harness_folders(logins_fd, "goose", [".config/goose"])
        cline_dirs = cli_logins.acp_harness_folders(logins_fd, "cline", [".cline"])
        assert [path for _, path in goose_dirs] == [".config/goose"]
        assert [path for _, path in cline_dirs] == [".cline"]
        for fd, _ in (*goose_dirs, *cline_dirs):
            os.close(fd)
    finally:
        os.close(logins_fd)

    # Backing directories live under cli-logins/harnesses/<id>/, never cli-logins/home/.
    assert (data / "cli-logins" / "harnesses" / "goose" / "dir-0").is_dir()
    assert (data / "cli-logins" / "harnesses" / "cline" / "dir-0").is_dir()

    seen = seen_logins(
        data,
        InHome(home, home),
        sandboxed=True,
        coding_job={"agent": "acp", "id": "goose", "state_dirs": [".config/goose"]},
    )
    try:
        assert [path for _, path in seen.folders] == [".config/goose"]
        assert seen.hidden == cli_logins.HOME_FOLDERS
        assert seen.bound is None
    finally:
        for fd in seen.descriptors():
            os.close(fd)


def test_open_source_harnesses_receive_non_github_secrets(tmp_path: Path) -> None:
    env_dumper = _write_script(
        tmp_path / "fake-acp-env",
        """#!/usr/bin/env python3
import json, os, sys
from pathlib import Path
Path("env.json").write_text(json.dumps({
    "openrouter": os.environ.get("OPENROUTER_API_KEY"),
    "gh": os.environ.get("GITHUB_TOKEN"),
}))
for raw in sys.stdin:
    msg = json.loads(raw)
    method = msg.get("method")
    rid = msg.get("id")
    if method == "initialize":
        out = {"jsonrpc": "2.0", "id": rid, "result": {"protocolVersion": 1}}
        print(json.dumps(out), flush=True)
    elif method == "session/new":
        out = {"jsonrpc": "2.0", "id": rid, "result": {"sessionId": "s1"}}
        print(json.dumps(out), flush=True)
    elif method == "session/prompt":
        out = {"jsonrpc": "2.0", "id": rid, "result": {"stopReason": "end_turn"}}
        print(json.dumps(out), flush=True)
""",
    )
    data = tmp_path / "data"
    repo = data / "home" / "repo-secrets"
    _git_repo(repo)
    app = create_app(data_dir=data, key_hash=hash_of(KEY), coding=CodingSetup(poll=0.05))
    with TestClient(app, headers={"Authorization": f"Bearer {KEY}"}) as client:
        started = client.post(
            "/coding/start",
            json={
                **OWNER,
                "job_id": "job-acp-secrets",
                "agent": "acp",
                "directory": "~/repo-secrets",
                "prompt": "Check env",
                "secrets": {"OPENROUTER_API_KEY": "or-live-123", "GITHUB_TOKEN": "ghp-blocked"},
                "harness": {
                    "id": "goose",
                    "name": "Goose",
                    "command": str(env_dumper),
                    "args": [],
                    "state_dirs": [],
                },
            },
        )
        assert started.status_code == 200, started.text
        done = _wait_done(client, "job-acp-secrets")
        assert done["state"] == "done", done
        captured = json.loads((repo / "env.json").read_text())
        assert captured["openrouter"] == "or-live-123"
        assert captured["gh"] is None
