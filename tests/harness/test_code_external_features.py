"""End-to-end tests for ACP interactive approvals, MCP server forwarding, Pi RPC cancellation, and
remote SSH `atlas node` external harness execution."""

from __future__ import annotations

import asyncio
import json
import time
from contextlib import closing
from pathlib import Path
from typing import Any

import pytest

from atlas import config_coding_agents, paths
from atlas.api.card_views import card_viewed
from atlas.api.proposed_cards import load_connected_acp_mcp_servers
from atlas.devices.devices import Devices
from atlas.harness.agent import Agent
from atlas.harness.code_external_drivers import (
    AcpMcpServer,
    AcpPermissionOption,
    PermissionRequestEvent,
    TurnLaunchConfig,
    acp_mcp_servers_payload,
    acp_permission_response,
    build_driver,
)
from atlas.harness.code_external_harness import ExternalTurnDeps, maybe_stream_turn
from atlas.harness.control import RunControl
from atlas.harness.events import MessageComplete, MessageDelta, RunEvent
from atlas.integrations.tokens import Tokens, save_tokens, write_private
from atlas.node.handlers import NodeDispatcher
from atlas.store import approvals, auto_review_blocks, custom_mcp
from atlas.store.db import connect
from tests.harness.external_harness_helpers import (
    NOW,
)
from tests.harness.external_harness_helpers import (
    acp_mock_script as _acp_mock_script,
)
from tests.harness.external_harness_helpers import (
    claude_events as _claude_events,
)
from tests.harness.external_harness_helpers import (
    collect_events as _collect,
)
from tests.harness.external_harness_helpers import (
    init_git_repo as _init_git_repo,
)
from tests.harness.external_harness_helpers import (
    model_config as _model_config,
)
from tests.harness.external_harness_helpers import (
    patch_binary as _patch_binary,
)
from tests.harness.external_harness_helpers import (
    program_session as _program_session,
)
from tests.harness.external_harness_helpers import (
    setup_session as _setup_session,
)
from tests.harness.external_harness_helpers import (
    write_mock_cli as _write_mock_cli,
)

pytestmark = pytest.mark.anyio


class _FakeCardDesk:
    def __init__(self, requested: list[str]) -> None:
        self._requested = requested

    async def apply(self, proposal: Any, output: str, context: Any) -> str:
        return output

    def request_card(self, card_id: str) -> None:
        self._requested.append(card_id)

    def publish_card(self, card_id: str) -> None:
        pass

    async def load_mcp_servers(
        self, database: Any, *, now: float, include_stdio: bool
    ) -> tuple[AcpMcpServer, ...]:
        return await load_connected_acp_mcp_servers(database, now=now, include_stdio=include_stdio)


async def _approve_next_card(conn: Any, session_id: str, *, always: bool) -> str:
    from tests.waits import HANG_GUARD

    deadline = time.monotonic() + HANG_GUARD
    while time.monotonic() < deadline:
        pending = [c for c in approvals.cards_of_session(conn, session_id) if c.status == "pending"]
        if pending:
            card = pending[0]
            assert card_viewed(conn, card, now=NOW.timestamp()).id == card.id
            decision = "always_allowed" if always else "allowed_once"
            auto_review_blocks.decided(conn, card.id, decision, now=NOW.timestamp())
            approvals.start_sending(conn, card.id, card.payload, now=NOW.timestamp())
            return card.id
        await asyncio.sleep(0.02)
    raise AssertionError("Timed out waiting for pending ACP approval card")


def test_acp_permission_event_and_response_builder(tmp_path: Path) -> None:
    desc = config_coding_agents.resolve_code_harness("antigravity")
    assert desc is not None
    _, parser = build_driver(
        TurnLaunchConfig(
            descriptor=desc,
            binary="/bin/agy",
            prompt="hi",
            workspace_root=str(tmp_path),
            approval_mode="ask",
        )
    )
    req_line = json.dumps(
        {
            "jsonrpc": "2.0",
            "id": "p9",
            "method": "session/request_permission",
            "params": {
                "toolCall": {
                    "toolCallId": "tc-9",
                    "kind": "execute",
                    "title": "Bash",
                    "rawInput": {"command": "pytest"},
                },
                "options": [
                    {"optionId": "allow-1", "kind": "allow_once", "name": "Allow once"},
                    {"optionId": "always-1", "kind": "allow_always", "name": "Always"},
                    {"optionId": "deny-1", "kind": "reject_once", "name": "Deny"},
                ],
            },
        }
    )
    parsed = parser.feed_line(req_line)
    assert parsed is not None and len(parsed) == 1
    assert isinstance(parsed[0], PermissionRequestEvent)
    assert parsed[0].tool_name == "CodeShell"
    assert parsed[0].arguments["command"] == "pytest"
    opts = (
        AcpPermissionOption("allow-1", "allow_once"),
        AcpPermissionOption("always-1", "allow_always"),
        AcpPermissionOption("deny-1", "reject_once"),
    )
    assert acp_permission_response("p9", opts, "allow_always")["result"]["outcome"] == {
        "outcome": "selected",
        "optionId": "always-1",
    }
    assert acp_permission_response("p9", (), "cancelled")["result"]["outcome"] == {
        "outcome": "cancelled"
    }


async def test_acp_interactive_approval_allow_once_and_always_allow(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    repo = tmp_path / "repo"
    _init_git_repo(repo)
    perm_log = tmp_path / "acp_interactive.jsonl"
    cli = _write_mock_cli(tmp_path / "mock-agy", _acp_mock_script(perm_log))
    _patch_binary(monkeypatch, "agy", cli)
    requested_cards: list[str] = []

    with closing(connect()) as conn:
        _setup_session(conn, "s-agy", repo, harness="antigravity", approval_mode="ask")
        agent = Agent(
            conn,
            None,
            language_model=_model_config(),
            profile="test",
            clock=lambda: NOW,
            card_desk=_FakeCardDesk(requested_cards),
        )
        t1 = asyncio.create_task(_approve_next_card(conn, "s-agy", always=False))
        turn1 = await _collect(agent, "s-agy", "Run command once")
        assert (await t1) in requested_cards
        assert next(e for e in turn1 if isinstance(e, MessageComplete)).status == "complete"

        t2 = asyncio.create_task(_approve_next_card(conn, "s-agy", always=True))
        turn2 = await _collect(agent, "s-agy", "Always allow command")
        assert (await t2) in requested_cards
        assert next(e for e in turn2 if isinstance(e, MessageComplete)).status == "complete"

        before = len(requested_cards)
        turn3 = await _collect(agent, "s-agy", "Run again with session grant")
        assert next(e for e in turn3 if isinstance(e, MessageComplete)).status == "complete"
        assert len(requested_cards) == before
        await agent.aclose()

    records = [json.loads(ln) for ln in perm_log.read_text(encoding="utf-8").splitlines()]
    perms = [r for r in records if "exec_perm" in r]
    assert [p["exec_perm"]["optionId"] for p in perms] == ["allow-2", "always-2", "always-2"]


async def test_acp_approval_stop_and_timeout_cleanup(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    repo = tmp_path / "repo"
    _init_git_repo(repo)
    perm_log = tmp_path / "acp_timeout.jsonl"
    cli = _write_mock_cli(tmp_path / "mock-agy-wait", _acp_mock_script(perm_log))
    _patch_binary(monkeypatch, "agy", cli)

    with closing(connect()) as conn:
        _setup_session(conn, "s-agy-stop", repo, harness="antigravity", approval_mode="ask")
        agent = Agent(conn, None, language_model=_model_config(), profile="test", clock=lambda: NOW)
        run = agent.run("s-agy-stop", "Wait", trigger="chat", toolset="code", surface="code")

        async def _stop_on_card() -> str:
            from tests.waits import HANG_GUARD

            deadline = time.monotonic() + HANG_GUARD
            while time.monotonic() < deadline:
                pending = [
                    c
                    for c in approvals.cards_of_session(conn, "s-agy-stop")
                    if c.status == "pending"
                ]
                if pending:
                    run.control.stop()
                    return pending[0].id
                await asyncio.sleep(0.02)
            raise AssertionError("Expected pending card before stop")

        stopper = asyncio.create_task(_stop_on_card())
        events = [ev async for ev in run.events]
        card_id = await stopper
        assert next(e for e in events if isinstance(e, MessageComplete)).status == "interrupted"
        card = approvals.find_card(conn, card_id)
        assert card is not None and card.status == "dismissed"

        _setup_session(conn, "s-agy-timeout", repo, harness="antigravity", approval_mode="ask")
        task = agent.admit(
            "s-agy-timeout", "Timeout check", trigger="chat", toolset="code", surface="code"
        )
        stream = maybe_stream_turn(
            conn,
            task,
            RunControl(),
            clock=lambda: NOW,
            deps=ExternalTurnDeps(approval_timeout_s=0.1),
        )
        assert stream is not None
        timeout_events = [ev async for ev in stream]
        assert isinstance(timeout_events[-1], MessageComplete)
        assert timeout_events[-1].status == "complete"
        cards = approvals.cards_of_session(conn, "s-agy-timeout")
        assert len(cards) == 1 and cards[0].status == "dismissed"
        await agent.aclose()

    records = [json.loads(ln) for ln in perm_log.read_text(encoding="utf-8").splitlines()]
    perms = [r for r in records if "exec_perm" in r]
    assert perms[-1]["exec_perm"] == {"outcome": "cancelled"}


def test_acp_mcp_servers_payload_filters_by_agent_capabilities() -> None:
    servers = (
        AcpMcpServer(
            name="Local FS",
            transport="stdio",
            command="/usr/bin/mcp-fs",
            args=("--stdio",),
            env=(("API_KEY", "secret-1"),),
        ),
        AcpMcpServer(
            name="Linear",
            transport="http",
            url="https://mcp.linear.app/mcp",
            headers=(("Authorization", "Bearer lin-tok"),),
        ),
        AcpMcpServer(
            name="Docs SSE",
            transport="sse",
            url="https://docs.example.com/sse",
            headers=(("Authorization", "Bearer sse-tok"),),
        ),
    )
    stdio_only = acp_mcp_servers_payload(servers, {})
    assert stdio_only == [
        {
            "name": "Local FS",
            "command": "/usr/bin/mcp-fs",
            "args": ["--stdio"],
            "env": [{"name": "API_KEY", "value": "secret-1"}],
        }
    ]
    full = acp_mcp_servers_payload(servers, {"mcpCapabilities": {"http": True, "sse": True}})
    assert len(full) == 3
    assert full[1] == {
        "type": "http",
        "name": "Linear",
        "url": "https://mcp.linear.app/mcp",
        "headers": [{"name": "Authorization", "value": "Bearer lin-tok"}],
    }
    assert full[2]["type"] == "sse"


async def test_acp_forwards_connected_custom_mcp_servers_e2e(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    repo = tmp_path / "repo"
    _init_git_repo(repo)
    perm_log = tmp_path / "acp_mcp.jsonl"
    cli = _write_mock_cli(tmp_path / "mock-agy-mcp", _acp_mock_script(perm_log))
    _patch_binary(monkeypatch, "agy", cli)

    with closing(connect()) as conn:
        _setup_session(conn, "s-acp-mcp", repo, harness="antigravity", approval_mode="auto")
        stdio_saved = custom_mcp.save(
            conn,
            name="Chrome MCP",
            url="",
            auth="anonymous",
            tools=[],
            now=NOW.timestamp(),
            transport="stdio",
            command="/usr/local/bin/chrome-mcp",
            args=("--headless",),
            env_keys=("CHROME_TOKEN",),
        )
        write_private(
            paths.credentials_dir() / f"{stdio_saved.credential_id}.json",
            {"secrets": {"CHROME_TOKEN": "chrome-secret"}},
        )
        http_saved = custom_mcp.save(
            conn,
            name="Linear MCP",
            url="https://mcp.linear.app/mcp",
            auth="bearer",
            tools=[],
            now=NOW.timestamp(),
            transport="http",
        )
        save_tokens(
            http_saved.credential_id,
            Tokens(access_token="lin-bearer-99", refresh_token="", expires_at=None, scopes=()),
        )
        agent = Agent(
            conn,
            None,
            language_model=_model_config(),
            profile="test",
            clock=lambda: NOW,
            card_desk=_FakeCardDesk([]),
        )
        events = await _collect(agent, "s-acp-mcp", "Use MCP")
        assert next(e for e in events if isinstance(e, MessageComplete)).status == "complete"
        await agent.aclose()

    records = [json.loads(ln) for ln in perm_log.read_text(encoding="utf-8").splitlines()]
    sess_new = next(r for r in records if r.get("session_method") == "session/new")
    by_name = {srv["name"]: srv for srv in sess_new["params"]["mcpServers"]}
    assert set(by_name) == {"Chrome MCP", "Linear MCP"}
    assert by_name["Chrome MCP"]["env"] == [{"name": "CHROME_TOKEN", "value": "chrome-secret"}]
    assert by_name["Linear MCP"] == {
        "type": "http",
        "name": "Linear MCP",
        "url": "https://mcp.linear.app/mcp",
        "headers": [{"name": "Authorization", "value": "Bearer lin-bearer-99"}],
    }


async def test_pi_rpc_cancel_sends_abort(monkeypatch: pytest.MonkeyPatch, tmp_path: Path) -> None:
    repo = tmp_path / "repo"
    _init_git_repo(repo)
    abort_flag = tmp_path / "pi_abort.txt"
    cli = _write_mock_cli(
        tmp_path / "mock-pi-slow",
        "\n".join(
            [
                "import json, sys",
                "for raw in sys.stdin:",
                "    msg = json.loads(raw)",
                '    if msg.get("type") == "prompt":',
                '        print(json.dumps({"type": "message_update", "assistantMessageEvent":',
                '              {"type": "text_delta", "delta": "Working..."}}), flush=True)',
                '    elif msg.get("type") == "abort":',
                f'        with open({str(abort_flag)!r}, "w", encoding="utf-8") as fh:',
                '            fh.write("aborted")',
                "        break",
            ]
        ),
    )
    _patch_binary(monkeypatch, "pi", cli)

    with closing(connect()) as conn:
        _setup_session(conn, "s-pi-stop", repo, harness="pi")
        agent = Agent(conn, None, language_model=_model_config(), profile="test", clock=lambda: NOW)
        run = agent.run("s-pi-stop", "Do long work", trigger="chat", toolset="code", surface="code")
        seen: list[RunEvent] = []
        async for event in run.events:
            seen.append(event)
            if isinstance(event, MessageDelta):
                run.control.stop()
        assert next(e for e in seen if isinstance(e, MessageComplete)).status == "interrupted"
        assert abort_flag.read_text(encoding="utf-8") == "aborted"
        await agent.aclose()


def _write_remote_mock_binaries(tmp_path: Path) -> tuple[Path, Path, dict[str, Path]]:
    claude_log = tmp_path / "remote_claude.jsonl"
    fresh_json = json.dumps(_claude_events(resumed=False))
    resumed_json = json.dumps(_claude_events(resumed=True))
    claude_cli = _write_mock_cli(
        tmp_path / "mock-remote-claude",
        "\n".join(
            [
                "import json, sys",
                f'with open({str(claude_log)!r}, "a", encoding="utf-8") as fh:',
                '    fh.write(json.dumps(sys.argv[1:]) + "\\n")',
                f"fresh = json.loads({fresh_json!r})",
                f"resumed = json.loads({resumed_json!r})",
                'for ev in (resumed if "--resume" in sys.argv else fresh):',
                "    print(json.dumps(ev), flush=True)",
            ]
        ),
    )
    acp_log = tmp_path / "remote_acp.jsonl"
    acp_cli = _write_mock_cli(tmp_path / "mock-remote-agy", _acp_mock_script(acp_log))
    return claude_log, acp_log, {"claude": claude_cli, "agy": acp_cli}


async def test_remote_node_external_harness_streaming_resume_and_approval(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    repo = tmp_path / "remote-repo"
    _init_git_repo(repo)
    claude_log, acp_log, bins = _write_remote_mock_binaries(tmp_path)

    def _find_remote(cmd: str) -> Path | None:
        return bins.get(cmd)

    monkeypatch.setattr(config_coding_agents, "find_code_harness_binary", _find_remote)
    dispatcher = NodeDispatcher(root=tmp_path)

    class _DirectNodeLine:
        async def ask(self, method: str, params: dict[str, Any]) -> dict[str, Any]:
            return await dispatcher.dispatch(method, params)

    with closing(connect()) as conn:
        devices = Devices(conn, clock=lambda: NOW)
        devices.attach(
            "ssh-node-1",
            name="GPU Box",
            platform="linux",
            connectors=("mac_commands",),
            line=_DirectNodeLine(),
            kind="node",
        )
        _setup_session(
            conn,
            "s-r-claude",
            repo,
            harness="claude_code",
            approval_mode="auto",
            device_id="ssh-node-1",
        )
        _setup_session(
            conn,
            "s-r-agy",
            repo,
            harness="antigravity",
            approval_mode="ask",
            device_id="ssh-node-1",
        )
        agent = Agent(
            conn,
            None,
            language_model=_model_config(),
            profile="test",
            clock=lambda: NOW,
            devices=devices,
        )

        turn1 = await _collect(agent, "s-r-claude", "Fix app.py on remote")
        assert next(e for e in turn1 if isinstance(e, MessageComplete)).text == "Fixed app.py."
        assert _program_session(conn, "s-r-claude") == "claude-sess-42"

        turn2 = await _collect(agent, "s-r-claude", "Follow up on remote")
        assert next(e for e in turn2 if isinstance(e, MessageComplete)).text == "Resumed app.py."

        decider = asyncio.create_task(_approve_next_card(conn, "s-r-agy", always=False))
        acp_events = await _collect(agent, "s-r-agy", "Run command on remote")
        await decider
        assert (
            next(e for e in acp_events if isinstance(e, MessageComplete)).text == "OpenCode reply."
        )
        assert _program_session(conn, "s-r-agy") == "acp-sess-1"
        await agent.aclose()
        await dispatcher.close_all()

    claude_argvs = [json.loads(ln) for ln in claude_log.read_text(encoding="utf-8").splitlines()]
    assert "--resume" not in claude_argvs[0]
    assert "--resume" in claude_argvs[1] and "claude-sess-42" in claude_argvs[1]
    acp_records = [json.loads(ln) for ln in acp_log.read_text(encoding="utf-8").splitlines()]
    assert next(r for r in acp_records if "exec_perm" in r)["exec_perm"]["optionId"] == "allow-2"
