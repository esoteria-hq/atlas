"""Tests for Coding Phase 1 on the cloud computer: ACP model selection and tool outputs,
Pi lockfile-pinned install, skills, model relay config, tool outputs, and OwnAgentJobs relay
secret injection and token redaction."""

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

from cloud_computer.acp import Acp
from cloud_computer.app import create_app
from cloud_computer.coding_agents import CodingSetup
from cloud_computer.contracts_coding import ModelRelay
from cloud_computer.keys import hash_of
from cloud_computer.own_agents import Install
from cloud_computer.pi import HOME_FOLDER as PI_HOME_FOLDER
from cloud_computer.pi import Pi, relay_models_config
from tests.conftest import KEY

OWNER = {"session_id": "chat-1", "trigger": "chat", "task_id": "task-1", "folder": "chats/Site"}
RELAY_TOKEN = "relay-secret-token-0123456789abcdef"
RELAY_TOKEN_2 = "relay-secret-token-fedcba9876543210"
MESSAGES_RELAY = {
    "base_url": "https://atlas.example.com/model-relay/user/v1",
    "token": RELAY_TOKEN,
    "wire": "messages",
}
RESPONSES_RELAY = {
    "base_url": "https://atlas.example.com/model-relay/user/v1",
    "token": RELAY_TOKEN,
    "wire": "responses",
}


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


def test_acp_tell_sends_set_model_only_on_first_turn_when_model_set() -> None:
    acp = Acp()
    said = [{"jsonrpc": "2.0", "id": "sess-1", "result": {"sessionId": "s-42"}}]

    first = acp.tell(said, 1, "Fix bug", [], model="claude-sonnet-4-5")
    assert first is not None
    assert len(first) == 2
    assert first[0] == {
        "jsonrpc": "2.0",
        "id": "model-1",
        "method": "session/set_model",
        "params": {"sessionId": "s-42", "modelId": "claude-sonnet-4-5"},
    }
    assert first[1]["method"] == "session/prompt"
    assert first[1]["id"] == "turn-1"

    second = acp.tell(said, 2, "Follow up", [], model="claude-sonnet-4-5")
    assert second is not None
    assert len(second) == 1
    assert second[0]["method"] == "session/prompt"

    no_model = acp.tell(said, 1, "Fix bug", [], model=None)
    assert no_model is not None
    assert len(no_model) == 1
    assert no_model[0]["method"] == "session/prompt"


def test_acp_ignores_set_model_method_not_found_in_outcome_and_refused() -> None:
    acp = Acp()
    said = [
        {"jsonrpc": "2.0", "id": "init-1", "result": {"protocolVersion": 1}},
        {"jsonrpc": "2.0", "id": "sess-1", "result": {"sessionId": "s-42"}},
        {
            "jsonrpc": "2.0",
            "id": "model-1",
            "error": {"code": -32601, "message": "Method not found"},
        },
        {"jsonrpc": "2.0", "id": "turn-1", "result": {"stopReason": "end_turn"}},
    ]

    assert acp.refused(said) is None
    outcome = acp.outcome(said, stopped=False)
    assert outcome.state == "done"
    assert outcome.trouble is None
    assert outcome.session == "s-42"


def test_acp_messages_preserves_tool_outputs_across_shapes() -> None:
    acp = Acp()
    said: list[dict[str, Any]] = [
        {
            "jsonrpc": "2.0",
            "method": "session/update",
            "params": {
                "update": {
                    "sessionUpdate": "tool_call",
                    "toolCallId": "tc-raw",
                    "title": "Bash",
                    "status": "running",
                    "rawInput": {"command": "pytest"},
                    "rawOutput": "3 passed",
                }
            },
        },
        {
            "jsonrpc": "2.0",
            "method": "session/update",
            "params": {
                "update": {
                    "sessionUpdate": "tool_call_update",
                    "toolCallId": "tc-raw",
                    "status": "completed",
                }
            },
        },
        {
            "jsonrpc": "2.0",
            "method": "session/update",
            "params": {
                "update": {
                    "sessionUpdate": "tool_call",
                    "toolCallId": "tc-content",
                    "title": "Read",
                    "status": "running",
                    "rawInput": {"path": "a.py"},
                }
            },
        },
        {
            "jsonrpc": "2.0",
            "method": "session/update",
            "params": {
                "update": {
                    "sessionUpdate": "tool_call_update",
                    "toolCallId": "tc-content",
                    "status": "completed",
                    "content": [
                        {"type": "content", "content": {"type": "text", "text": "line 1"}},
                        {"type": "text", "text": "line 2"},
                    ],
                }
            },
        },
        {
            "jsonrpc": "2.0",
            "method": "session/update",
            "params": {
                "update": {
                    "sessionUpdate": "tool_call",
                    "toolCallId": "tc-dict",
                    "title": "Inspect",
                    "status": "running",
                    "rawInput": {},
                }
            },
        },
        {
            "jsonrpc": "2.0",
            "method": "session/update",
            "params": {
                "update": {
                    "sessionUpdate": "tool_call_update",
                    "toolCallId": "tc-dict",
                    "status": "completed",
                    "output": {"ok": True, "count": 2},
                }
            },
        },
        {"jsonrpc": "2.0", "id": "turn-1", "result": {"stopReason": "end_turn"}},
    ]

    messages = acp.messages(said)
    assert len(messages) == 1
    parts = messages[0]["parts"]
    assert parts[0]["state"]["output"] == "3 passed"
    assert parts[1]["state"]["output"] == "line 1\nline 2"
    assert json.loads(parts[2]["state"]["output"]) == {"ok": True, "count": 2}


def test_pi_lockfile_version_and_relay_models_config() -> None:
    package = Path(__file__).parents[1] / "pi"
    install = Install(package)
    assert install.version == "0.73.1"

    msg_cfg = relay_models_config(ModelRelay.model_validate(MESSAGES_RELAY))
    atlas_msg = msg_cfg["providers"]["atlas"]
    assert atlas_msg["baseUrl"] == "https://atlas.example.com/model-relay/user"
    assert atlas_msg["api"] == "anthropic-messages"
    assert atlas_msg["apiKey"] == "CODING_JOB_TOKEN"
    assert atlas_msg["models"] == [
        {
            "id": "coding",
            "name": "Atlas's model",
            "reasoning": True,
            "input": ["text", "image"],
            "contextWindow": 128000,
            "maxTokens": 32000,
        }
    ]
    assert RELAY_TOKEN not in json.dumps(msg_cfg)

    resp_cfg = relay_models_config(ModelRelay.model_validate(RESPONSES_RELAY))
    atlas_resp = resp_cfg["providers"]["atlas"]
    assert atlas_resp["baseUrl"] == "https://atlas.example.com/model-relay/user/v1"
    assert atlas_resp["api"] == "openai-responses"
    assert atlas_resp["apiKey"] == "CODING_JOB_TOKEN"
    assert RELAY_TOKEN not in json.dumps(resp_cfg)


def test_pi_messages_preserves_tool_execution_output() -> None:
    pi = Pi(binary="pi")
    said: list[dict[str, Any]] = [
        {
            "type": "tool_execution_start",
            "toolCallId": "c1",
            "toolName": "bash",
            "args": {"cmd": "ls"},
        },
        {
            "type": "tool_execution_end",
            "toolCallId": "c1",
            "toolName": "bash",
            "isError": False,
            "result": {"content": [{"type": "text", "text": "README.md\nsrc/"}]},
        },
        {"type": "tool_execution_start", "toolName": "read", "args": {"path": "x.py"}},
        {
            "type": "tool_execution_end",
            "toolName": "read",
            "isError": True,
            "result": "file not found",
        },
        {
            "type": "message_end",
            "message": {"role": "assistant", "content": [{"type": "text", "text": "Checked."}]},
        },
    ]

    messages = pi.messages(said)
    assert len(messages) == 1
    tools = [p for p in messages[0]["parts"] if p["type"] == "tool"]
    assert tools[0]["state"]["status"] == "completed"
    assert tools[0]["state"]["output"] == "README.md\nsrc/"
    assert tools[1]["state"]["status"] == "error"
    assert tools[1]["state"]["output"] == "file not found"


FAKE_PI_INSPECT = """
import json, os, sys
from pathlib import Path

def emit(obj):
    print(json.dumps(obj), flush=True)

agent_dir = os.environ.get("PI_CODING_AGENT_DIR", "")
models_path = Path(agent_dir) / "models.json" if agent_dir else None
models_data = json.loads(models_path.read_text()) if models_path and models_path.is_file() else None
skill_file = Path(os.environ["HOME"]) / ".local/share/atlas-pi/skills/debugging/SKILL.md"
capture = {
    "argv": sys.argv[1:],
    "pi_offline": os.environ.get("PI_OFFLINE"),
    "pi_telemetry": os.environ.get("PI_TELEMETRY"),
    "pi_coding_agent_dir": agent_dir,
    "coding_job_token": os.environ.get("CODING_JOB_TOKEN"),
    "models_json": models_data,
    "skills_copied": skill_file.is_file(),
}
Path("pi-capture.json").write_text(json.dumps(capture))

for raw in sys.stdin:
    raw = raw.strip()
    if not raw:
        continue
    msg = json.loads(raw)
    if msg.get("type") in ("prompt", "steer"):
        text = msg.get("message", "")
        token = os.environ.get("CODING_JOB_TOKEN") or ""
        emit({"id": msg.get("id"), "type": "response", "command": msg["type"], "success": True})
        emit({"type": "agent_start"})
        emit({"type": "tool_execution_start", "toolName": "bash", "args": {"command": "echo hi"}})
        emit({
            "type": "tool_execution_end",
            "toolName": "bash",
            "isError": False,
            "result": {"content": [{"type": "text", "text": f"stdout with {token}"}]},
        })
        reply_text = f"Done {text} {token}"
        emit({
            "type": "message_end",
            "message": {"role": "assistant", "content": [{"type": "text", "text": reply_text}]},
        })
        emit({"type": "agent_end", "messages": [], "willRetry": False})
"""


def _pi_install_fixture(tmp_path: Path, fake_pi: Path) -> Install:
    fake_npm = _write_script(
        tmp_path / "fake-npm-pi",
        f"""
import os, sys
from pathlib import Path
prefix = Path(sys.argv[sys.argv.index("--prefix") + 1])
count = Path(os.environ["HOME"]) / "pi-npm-installs"
count.write_text(str(int(count.read_text()) + 1 if count.is_file() else 1))
bins = prefix / "node_modules" / ".bin"
bins.mkdir(parents=True)
(bins / "pi").symlink_to({str(fake_pi)!r})
""",
    )
    package = tmp_path / "pi-pkg"
    package.mkdir()
    (package / "package.json").write_text(
        '{"dependencies": {"@mariozechner/pi-coding-agent": "0.73.1"}}'
    )
    (package / "package-lock.json").write_text(
        json.dumps(
            {
                "lockfileVersion": 3,
                "packages": {
                    "": {"dependencies": {"@mariozechner/pi-coding-agent": "0.73.1"}},
                    "node_modules/@mariozechner/pi-coding-agent": {"version": "0.73.1"},
                },
            }
        )
    )
    skills = tmp_path / "skills"
    (skills / "debugging").mkdir(parents=True)
    (skills / "debugging" / "SKILL.md").write_text("# debug\n")
    return Install(package=package, npm=str(fake_npm), skills=skills)


@pytest.mark.parametrize(
    ("relay_payload", "expected_base_url", "expected_api"),
    [
        (MESSAGES_RELAY, "https://atlas.example.com/model-relay/user", "anthropic-messages"),
        (RESPONSES_RELAY, "https://atlas.example.com/model-relay/user/v1", "openai-responses"),
    ],
)
def test_pi_first_use_install_skills_relay_and_token_redaction(
    tmp_path: Path,
    relay_payload: dict[str, Any],
    expected_base_url: str,
    expected_api: str,
) -> None:
    fake_pi = _write_script(tmp_path / "fake-pi-bin", FAKE_PI_INSPECT)
    install = _pi_install_fixture(tmp_path, fake_pi)
    data = tmp_path / "data"
    repo = data / "home" / "repo-pi-relay"
    _git_repo(repo)
    app = create_app(
        data_dir=data,
        key_hash=hash_of(KEY),
        coding=CodingSetup(pi=install, poll=0.05),
    )
    with TestClient(app, headers={"Authorization": f"Bearer {KEY}"}) as client:
        started = client.post(
            "/coding/start",
            json={
                **OWNER,
                "job_id": "job-pi-relay",
                "agent": "pi",
                "directory": "~/repo-pi-relay",
                "prompt": "Run check",
                "model_relay": relay_payload,
            },
        )
        assert started.status_code == 200, started.text
        done = _wait_done(client, "job-pi-relay")
        assert done["state"] == "done", done
        assert RELAY_TOKEN not in (done["summary"] or "")

        captured = json.loads((repo / "pi-capture.json").read_text())
        assert captured["pi_offline"] == "1"
        assert captured["pi_telemetry"] == "0"
        assert captured["coding_job_token"] == RELAY_TOKEN
        assert captured["skills_copied"] is True
        assert captured["pi_coding_agent_dir"].endswith(".pi-agent")
        assert "--offline" in captured["argv"]
        assert captured["argv"][captured["argv"].index("--provider") + 1] == "atlas"
        assert captured["argv"][captured["argv"].index("--model") + 1] == "coding"
        assert captured["argv"][captured["argv"].index("--skill") + 1].endswith(
            f"/{PI_HOME_FOLDER}/skills"
        )
        atlas_provider = captured["models_json"]["providers"]["atlas"]
        assert atlas_provider["baseUrl"] == expected_base_url
        assert atlas_provider["api"] == expected_api
        assert atlas_provider["apiKey"] == "CODING_JOB_TOKEN"

        pinned_bin = data / "home" / PI_HOME_FOLDER / "0.73.1" / "node_modules/.bin/pi"
        assert pinned_bin.exists()
        assert (data / "home" / "pi-npm-installs").read_text() == "1"

        transcript = client.post(
            "/coding/transcript", json={**OWNER, "job_id": "job-pi-relay"}
        ).json()
        steps = [step for entry in transcript["entries"] for step in entry["tools"]]
        assert len(steps) == 1
        assert steps[0]["output"] is not None
        assert "stdout with" in steps[0]["output"]
        assert RELAY_TOKEN not in steps[0]["output"]

        record_files = [
            p
            for p in (data / "pi" / "coding-jobs").glob("*.json")
            if not p.name.endswith(".transcript.json")
        ]
        assert len(record_files) == 1
        raw_record = record_files[0].read_text()
        assert RELAY_TOKEN not in raw_record
        record_obj = json.loads(raw_record)
        assert record_obj["relay_base_url"] == relay_payload["base_url"]
        assert record_obj["relay_wire"] == relay_payload["wire"]

        replied = client.post(
            "/coding/reply",
            json={
                **OWNER,
                "job_id": "job-pi-relay",
                "text": "Second turn",
                "model_relay": {**relay_payload, "token": RELAY_TOKEN_2},
            },
        )
        assert replied.status_code == 200, replied.text
        done2 = _wait_done(client, "job-pi-relay")
        assert done2["state"] == "done", done2
        assert RELAY_TOKEN_2 not in (done2["summary"] or "")
        captured2 = json.loads((repo / "pi-capture.json").read_text())
        assert captured2["coding_job_token"] == RELAY_TOKEN_2
        assert RELAY_TOKEN_2 not in record_files[0].read_text()


def test_pi_explicit_model_override_skips_relay_models_json(tmp_path: Path) -> None:
    fake_pi = _write_script(tmp_path / "fake-pi-explicit", FAKE_PI_INSPECT)
    data = tmp_path / "data"
    repo = data / "home" / "repo-pi-explicit"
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
                "job_id": "job-pi-explicit",
                "agent": "pi",
                "directory": "~/repo-pi-explicit",
                "prompt": "Use custom model",
                "model": "anthropic/claude-sonnet-4-5",
                "model_relay": MESSAGES_RELAY,
            },
        )
        assert started.status_code == 200, started.text
        done = _wait_done(client, "job-pi-explicit")
        assert done["state"] == "done", done
        captured = json.loads((repo / "pi-capture.json").read_text())
        assert captured["coding_job_token"] is None
        assert captured["models_json"] is None
        assert "--provider" not in captured["argv"]
        assert "--model" in captured["argv"]
        assert (
            captured["argv"][captured["argv"].index("--model") + 1] == "anthropic/claude-sonnet-4-5"
        )
        assert captured["pi_coding_agent_dir"].endswith(f"/{PI_HOME_FOLDER}")


FAKE_ACP_RELAY = """
import json, os, sys
from pathlib import Path

def emit(obj):
    print(json.dumps(obj), flush=True)

seen_methods = []
Path("acp-env.json").write_text(json.dumps({
    "ANTHROPIC_API_KEY": os.environ.get("ANTHROPIC_API_KEY"),
    "ANTHROPIC_BASE_URL": os.environ.get("ANTHROPIC_BASE_URL"),
    "OPENAI_API_KEY": os.environ.get("OPENAI_API_KEY"),
    "OPENAI_BASE_URL": os.environ.get("OPENAI_BASE_URL"),
}))
reject_set_model = "--reject-set-model" in sys.argv[1:]
for raw in sys.stdin:
    raw = raw.strip()
    if not raw:
        continue
    msg = json.loads(raw)
    method = msg.get("method")
    rid = msg.get("id")
    seen_methods.append({"method": method, "params": msg.get("params")})
    if method == "initialize":
        emit({"jsonrpc": "2.0", "id": rid, "result": {"protocolVersion": 1}})
    elif method == "session/new":
        emit({"jsonrpc": "2.0", "id": rid, "result": {"sessionId": "acp-s1"}})
    elif method == "session/set_model":
        if reject_set_model:
            err = {"code": -32601, "message": "Method not found"}
            emit({"jsonrpc": "2.0", "id": rid, "error": err})
        else:
            emit({"jsonrpc": "2.0", "id": rid, "result": {}})
    elif method == "session/prompt":
        Path("acp-methods.json").write_text(json.dumps(seen_methods))
        token = os.environ.get("ANTHROPIC_API_KEY") or os.environ.get("OPENAI_API_KEY") or ""
        emit({
            "jsonrpc": "2.0",
            "method": "session/update",
            "params": {
                "update": {
                    "sessionUpdate": "tool_call",
                    "toolCallId": "tc-1",
                    "title": "Run tests",
                    "status": "running",
                    "rawInput": {"command": "pytest"},
                }
            },
        })
        emit({
            "jsonrpc": "2.0",
            "method": "session/update",
            "params": {
                "update": {
                    "sessionUpdate": "tool_call_update",
                    "toolCallId": "tc-1",
                    "status": "completed",
                    "rawOutput": f"1 passed token={token}",
                }
            },
        })
        emit({
            "jsonrpc": "2.0",
            "method": "session/update",
            "params": {
                "update": {
                    "sessionUpdate": "agent_message_chunk",
                    "content": {"type": "text", "text": f"All green {token}"},
                }
            },
        })
        emit({"jsonrpc": "2.0", "id": rid, "result": {"stopReason": "end_turn"}})
"""


def test_acp_relay_messages_wire_set_model_32601_and_redaction(tmp_path: Path) -> None:
    fake_acp = _write_script(tmp_path / "fake-acp-relay", FAKE_ACP_RELAY)
    data = tmp_path / "data"
    repo = data / "home" / "repo-acp-relay"
    _git_repo(repo)
    app = create_app(data_dir=data, key_hash=hash_of(KEY), coding=CodingSetup(poll=0.05))
    with TestClient(app, headers={"Authorization": f"Bearer {KEY}"}) as client:
        started = client.post(
            "/coding/start",
            json={
                **OWNER,
                "job_id": "job-acp-msg",
                "agent": "acp",
                "directory": "~/repo-acp-relay",
                "prompt": "Run tests",
                "model": "claude-sonnet-4-5",
                "model_relay": MESSAGES_RELAY,
                "harness": {
                    "id": "goose",
                    "name": "Goose",
                    "command": str(fake_acp),
                    "args": ["--reject-set-model"],
                    "state_dirs": [],
                },
            },
        )
        assert started.status_code == 200, started.text
        done = _wait_done(client, "job-acp-msg")
        assert done["state"] == "done", done
        assert RELAY_TOKEN not in (done["summary"] or "")

        env = json.loads((repo / "acp-env.json").read_text())
        assert env["ANTHROPIC_API_KEY"] == RELAY_TOKEN
        assert env["ANTHROPIC_BASE_URL"] == "https://atlas.example.com/model-relay/user"
        assert env["OPENAI_API_KEY"] is None

        methods = json.loads((repo / "acp-methods.json").read_text())
        set_model_calls = [m for m in methods if m["method"] == "session/set_model"]
        assert len(set_model_calls) == 1
        assert set_model_calls[0]["params"] == {
            "sessionId": "acp-s1",
            "modelId": "claude-sonnet-4-5",
        }

        transcript = client.post(
            "/coding/transcript", json={**OWNER, "job_id": "job-acp-msg"}
        ).json()
        steps = [step for entry in transcript["entries"] for step in entry["tools"]]
        assert len(steps) == 1
        assert steps[0]["output"] is not None
        assert "1 passed" in steps[0]["output"]
        assert RELAY_TOKEN not in steps[0]["output"]

        record_files = [
            p
            for p in (data / "acp" / "coding-jobs").glob("*.json")
            if not p.name.endswith(".transcript.json")
        ]
        assert len(record_files) == 1
        assert RELAY_TOKEN not in record_files[0].read_text()

        dumped = client.post("/coding/dump", json={**OWNER, "job_id": "job-acp-msg"})
        assert dumped.status_code == 200, dumped.text
        dumped_text = (data / "home" / dumped.json()["path"].removeprefix("~/")).read_text()
        assert "1 passed" in dumped_text
        assert RELAY_TOKEN not in dumped_text
        raw_jsonl = (data / "home" / "coding-jobs" / "job-acp-msg.acp.jsonl").read_text()
        assert RELAY_TOKEN not in raw_jsonl


def test_acp_relay_responses_wire_and_user_secret_override(tmp_path: Path) -> None:
    fake_acp = _write_script(tmp_path / "fake-acp-resp", FAKE_ACP_RELAY)
    data = tmp_path / "data"
    repo = data / "home" / "repo-acp-resp"
    _git_repo(repo)
    app = create_app(data_dir=data, key_hash=hash_of(KEY), coding=CodingSetup(poll=0.05))
    harness: dict[str, Any] = {
        "id": "goose",
        "name": "Goose",
        "command": str(fake_acp),
        "args": [],
        "state_dirs": [],
    }
    with TestClient(app, headers={"Authorization": f"Bearer {KEY}"}) as client:
        started = client.post(
            "/coding/start",
            json={
                **OWNER,
                "job_id": "job-acp-resp",
                "agent": "acp",
                "directory": "~/repo-acp-resp",
                "prompt": "Check responses relay",
                "model_relay": RESPONSES_RELAY,
                "harness": harness,
            },
        )
        assert started.status_code == 200, started.text
        assert _wait_done(client, "job-acp-resp")["state"] == "done"
        env = json.loads((repo / "acp-env.json").read_text())
        assert env["OPENAI_API_KEY"] == RELAY_TOKEN
        assert env["OPENAI_BASE_URL"] == "https://atlas.example.com/model-relay/user/v1"
        assert env["ANTHROPIC_API_KEY"] is None

        started2 = client.post(
            "/coding/start",
            json={
                **OWNER,
                "job_id": "job-acp-override-openai",
                "agent": "acp",
                "directory": "~/repo-acp-resp",
                "prompt": "Check explicit openai key",
                "model_relay": RESPONSES_RELAY,
                "secrets": {"OPENAI_API_KEY": "sk-user-own-key-123456"},
                "harness": harness,
            },
        )
        assert started2.status_code == 200, started2.text
        assert _wait_done(client, "job-acp-override-openai")["state"] == "done"
        env2 = json.loads((repo / "acp-env.json").read_text())
        assert env2["OPENAI_API_KEY"] == "sk-user-own-key-123456"
        assert env2["OPENAI_BASE_URL"] is None

        started3 = client.post(
            "/coding/start",
            json={
                **OWNER,
                "job_id": "job-acp-override-anthropic",
                "agent": "acp",
                "directory": "~/repo-acp-resp",
                "prompt": "Check explicit anthropic key",
                "model_relay": MESSAGES_RELAY,
                "secrets": {"ANTHROPIC_API_KEY": "sk-ant-user-own-key-123456"},
                "harness": harness,
            },
        )
        assert started3.status_code == 200, started3.text
        assert _wait_done(client, "job-acp-override-anthropic")["state"] == "done"
        env3 = json.loads((repo / "acp-env.json").read_text())
        assert env3["ANTHROPIC_API_KEY"] == "sk-ant-user-own-key-123456"
        assert env3["ANTHROPIC_BASE_URL"] is None
