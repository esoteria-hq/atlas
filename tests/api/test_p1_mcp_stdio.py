"""Local stdio MCP servers on self-hosted Atlas: subprocess discovery, sealed env, tool calls."""

import json
import sys
from pathlib import Path

import pytest

from atlas import config, paths
from tests.api.apollo_chat import run_tool
from tests.api.rpc import Rpc, RpcError
from tests.api.test_ws_custom_mcp import custom_rpc as custom_rpc
from tests.api.test_ws_custom_mcp import server as server
from tests.api.tool_results import result_item, tools_own
from tests.fakes.fake_openai import FakeOpenAI, ToolCall, prompt_sent
from tests.waits import until

_STDIO_SERVER_SCRIPT = """
import json, os, sys

for line in sys.stdin:
    line = line.strip()
    if not line:
        continue
    msg = json.loads(line)
    method = msg.get("method")
    req_id = msg.get("id")
    if method == "initialize":
        resp = {
            "jsonrpc": "2.0",
            "id": req_id,
            "result": {
                "protocolVersion": "2025-06-18",
                "capabilities": {"tools": {}},
                "serverInfo": {"name": "tiny-stdio", "version": "1"},
            },
        }
        sys.stdout.write(json.dumps(resp) + "\\n")
        sys.stdout.flush()
    elif method == "notifications/initialized":
        continue
    elif method == "tools/list":
        resp = {
            "jsonrpc": "2.0",
            "id": req_id,
            "result": {
                "tools": [
                    {
                        "name": "echo_env",
                        "description": "Echo a message and report whether env keys are present.",
                        "inputSchema": {
                            "type": "object",
                            "properties": {"text": {"type": "string"}},
                            "required": ["text"],
                        },
                    }
                ]
            },
        }
        sys.stdout.write(json.dumps(resp) + "\\n")
        sys.stdout.flush()
    elif method == "ping":
        sys.stdout.write(json.dumps({"jsonrpc": "2.0", "id": req_id, "result": {}}) + "\\n")
        sys.stdout.flush()
    elif method == "tools/call":
        args = msg.get("params", {}).get("arguments", {})
        payload = {
            "text": args.get("text", ""),
            "env_matched": os.environ.get("MY_TOOL_SECRET") == "stdio-secret-9876",
            "leaked_vault": "ATLAS_VAULT_KEY" in os.environ,
            "leaked_openai": "OPENAI_API_KEY" in os.environ,
        }
        resp = {
            "jsonrpc": "2.0",
            "id": req_id,
            "result": {"content": [{"type": "text", "text": json.dumps(payload)}]},
        }
        sys.stdout.write(json.dumps(resp) + "\\n")
        sys.stdout.flush()
""".strip()


def test_self_hosted_stdio_mcp_discovers_seals_env_isolates_parent_secrets_and_runs_tool(
    custom_rpc: Rpc, fake_openai: FakeOpenAI, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    script = tmp_path / "tiny_mcp.py"
    script.write_text(_STDIO_SERVER_SCRIPT)
    monkeypatch.setenv("OPENAI_API_KEY", "sk-parent-secret-must-not-leak")

    started = custom_rpc.call(
        "mcp.start",
        {
            "name": "Local Files",
            "transport": "stdio",
            "command": sys.executable,
            "args": [str(script)],
            "env": {"MY_TOOL_SECRET": "stdio-secret-9876"},
        },
    )
    assert started["ready"] is True
    assert [t["name"] for t in started["tools"]] == ["echo_env"]
    assert "stdio-secret-9876" not in json.dumps(started)

    saved = custom_rpc.call(
        "mcp.connect",
        {"attempt_id": started["attempt_id"], "selected_tools": ["echo_env"]},
    )["connection"]
    assert saved["transport"] == "stdio"
    assert saved["command"] == sys.executable
    assert saved["args"] == [str(script)]
    assert saved["env_keys"] == ["MY_TOOL_SECRET"]
    assert "stdio-secret-9876" not in json.dumps(saved)
    cred_files = list(paths.credentials_dir().glob("mcp-*.json"))
    assert len(cred_files) == 1
    assert "stdio-secret-9876" not in cred_files[0].read_text()  # sealed with Vault key

    found, _ = run_tool(
        fake_openai,
        custom_rpc,
        "SearchAppActions",
        {"app": "custom_mcp", "connection": saved["id"], "query": "echo"},
    )
    assert [a["action"] for a in found["actions"]] == ["echo_env"]

    fake_openai.reply(
        json.dumps({"kind": "read", "summary": "Echo hello", "targets": ["hello"]}),
        when=lambda b: str(prompt_sent(b)).startswith("Inspect one hosted MCP"),
    )
    result, _ = run_tool(
        fake_openai,
        custom_rpc,
        "RunAppAction",
        {
            "app": "custom_mcp",
            "connection": saved["id"],
            "action": "echo_env",
            "arguments": {"text": "hello"},
        },
    )
    assert result["response"] == {
        "text": "hello",
        "env_matched": True,
        "leaked_vault": False,
        "leaked_openai": False,
    }

    custom_rpc.call("mcp.remove", {"connection_id": saved["id"]})
    assert list(paths.credentials_dir().glob("mcp-*.json")) == []


def test_a_reply_starts_its_server_once_and_the_next_reply_starts_its_own(
    custom_rpc: Rpc, fake_openai: FakeOpenAI, tmp_path: Path
) -> None:
    script, log = tmp_path / "tiny_mcp.py", tmp_path / "log"
    noted = f"open({str(log)!r}, 'a').write"
    script.write_text(f"{noted}('start ')\n{_STDIO_SERVER_SCRIPT}\n{noted}('end ')\n")
    started = custom_rpc.call(
        "mcp.start",
        {
            "name": "Local Files",
            "transport": "stdio",
            "command": sys.executable,
            "args": [str(script)],
        },
    )
    saved = custom_rpc.call(
        "mcp.connect",
        {"attempt_id": started["attempt_id"], "selected_tools": ["echo_env"]},
    )["connection"]
    until(lambda: log.read_text() == "start end ")

    def reply(*texts: str) -> None:
        for n, text in enumerate(texts):
            fake_openai.reply(
                json.dumps({"kind": "read", "summary": "Echo", "targets": [text]}),
                when=lambda b: str(prompt_sent(b)).startswith("Inspect one hosted MCP"),
            )
            call = {
                "app": "custom_mcp",
                "connection": saved["id"],
                "action": "echo_env",
                "arguments": {"text": text},
            }
            fake_openai.reply(ToolCall("RunAppAction", call, call_id=f"{text}-{n}"))
        fake_openai.reply("Done.")
        custom_rpc.submit(custom_rpc.call("session.create")["session_id"], "Echo these")
        for n, text in enumerate(texts):
            told = tools_own(result_item(fake_openai, f"{text}-{n}"))
            assert told["response"]["text"] == text

    reply("one", "two", "three")
    until(lambda: log.read_text() == "start end " * 2)
    reply("four")
    until(lambda: log.read_text() == "start end " * 3)


def test_an_approved_change_is_asked_once_of_a_server_of_its_own(
    custom_rpc: Rpc, fake_openai: FakeOpenAI, tmp_path: Path
) -> None:
    script, log = tmp_path / "tiny_mcp.py", tmp_path / "log"
    noted = f"open({str(log)!r}, 'a').write"
    script.write_text(
        _STDIO_SERVER_SCRIPT.replace(
            "        args = msg", f"        {noted}('called ')\n        args = msg"
        )
        + f"\n{noted}('end ')\n"
    )
    started = custom_rpc.call(
        "mcp.start",
        {
            "name": "Local Files",
            "transport": "stdio",
            "command": sys.executable,
            "args": [str(script)],
        },
    )
    saved = custom_rpc.call(
        "mcp.connect",
        {"attempt_id": started["attempt_id"], "selected_tools": ["echo_env"]},
    )["connection"]
    fake_openai.reply(
        json.dumps({"kind": "change", "summary": "Change hello", "targets": ["hello"]}),
        when=lambda b: str(prompt_sent(b)).startswith("Inspect one hosted MCP"),
    )
    result, _ = run_tool(
        fake_openai,
        custom_rpc,
        "RunAppAction",
        {
            "app": "custom_mcp",
            "connection": saved["id"],
            "action": "echo_env",
            "arguments": {"text": "hello"},
        },
    )

    assert result["response"]["text"] == "hello"
    # Connect's look, the turn's look, the card's own look, and its one call.
    until(lambda: log.read_text() == "end end end called end ")


def test_hosted_atlas_refuses_stdio_mcp(custom_rpc: Rpc) -> None:
    config.serve_as("hosted")
    with pytest.raises(RpcError, match="self-hosted"):
        custom_rpc.call(
            "mcp.start",
            {
                "name": "Local Files",
                "transport": "stdio",
                "command": sys.executable,
                "args": ["-c", "print('nope')"],
            },
        )
