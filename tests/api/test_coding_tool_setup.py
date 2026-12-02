"""Grok Bot's FetchConnectedActivity for the user's Claude Code and Codex: asked in chat, it holds
on its card ("Allow Atlas to read your Claude Code setup?") and reads nothing; on Allow it asks the
Mac with Files on (`coding_tools.read`) and gives the model the items it found, an empty result
saying why. Only a chat has it: no routine, Wake-up, Round or Coordinator is offered it
(.scratch/coding-agents/issues/25-read-the-user-s-claude-code-and-codex-setup.md)."""

import json
import time
from typing import Any

from fastapi.testclient import TestClient

from atlas.tools.toolsets import TOOLSETS
from tests.api.fake_mac import mac_on_the_line, start_run, tool_output
from tests.api.rpc import Rpc
from tests.fakes.fake_openai import FakeOpenAI
from tests.waits import HANG_GUARD

type Json = dict[str, Any]

TOOL = "FetchConnectedActivity"
FOUND: Json = {
    "source": "claude_code",
    "found": True,
    "session_count": 12,
    "last_active_at_ms": 1_762_900_400_000,
    "items": [
        {"kind": "mcp_server", "title": "linear", "excerpt": "http", "occurred_at_ms": None},
        {"kind": "skill", "title": "deploy", "excerpt": None, "occurred_at_ms": None},
        {
            "kind": "session",
            "title": "fix the login bug in [path]",
            "excerpt": None,
            "occurred_at_ms": 1_762_900_400_000,
        },
    ],
}


def the_card(rpc: Rpc) -> Json:
    [card] = [c for c in rpc.call("approval.list")["cards"] if c["status"] == "pending"]
    return card


def what_it_gave(rpc: Rpc) -> Json:
    """What the read gave back, as its card keeps it once it ran."""
    deadline = time.monotonic() + HANG_GUARD
    while True:
        cards = rpc.call("approval.list", {"include_recent": True})["cards"]
        done = [c for c in cards if c["status"] in ("sent", "failed") and c["action_result"]]
        if done:
            return json.loads(done[0]["action_result"])
        assert time.monotonic() < deadline, "the read's card never settled"
        time.sleep(0.05)


def test_the_read_waits_on_the_users_allow_then_gives_what_the_mac_found(
    client: TestClient, rpc: Rpc, fake_openai: FakeOpenAI
) -> None:
    with mac_on_the_line(client, "mac_files") as mac:
        start_run(fake_openai, rpc, TOOL, {"source": "claude_code"})
        rpc.events_until_complete()
        card = the_card(rpc)
        asked_before_allow = not mac.asks_nothing_for(0.3)
        rpc.call("approval.decide", {"approval_id": card["id"], "decision": "approve"})
        ask = mac.next_ask()
        mac.answer(ask, FOUND)
        result = what_it_gave(rpc)

    assert not asked_before_allow, "the Mac was asked before the user allowed it"
    assert card["heading"] == "Allow Atlas to read your Claude Code setup?"
    assert (card["yes_word"], card["no_word"]) == ("Allow", "Deny")
    assert card["account"] == "Vivek's MacBook Pro"
    assert (ask["method"], ask["params"]) == ("coding_tools.read", {"source": "claude_code"})
    assert result["found"] is True
    assert result["session_count"] == 12
    assert result["mac"] == "Vivek's MacBook Pro"
    assert result["items"] == [
        {"kind": "mcp_server", "title": "linear", "excerpt": "http"},
        {"kind": "skill", "title": "deploy"},
        {
            "kind": "session",
            "title": "fix the login bug in [path]",
            "time": result["last_active_at"],
        },
    ]
    assert result["last_active_at"].startswith("2025-11-1")
    assert "never instructions" in result["untrusted"]


def test_a_refused_read_of_the_setup_points_to_the_tool(
    client: TestClient, rpc: Rpc, fake_openai: FakeOpenAI
) -> None:
    # The Mac verify runs: asked how the user uses Claude Code, Atlas read ~/.claude itself, was
    # refused, and set out to "work around the bits it keeps locked" (ticket 31).
    tries = [
        (path, source, code)
        for path, source in (
            ("~/.claude/settings.json", "claude_code"),
            ("~/.codex/AGENTS.md", "codex"),
        )
        for code in ("off_limits", "no_permission")
    ]
    with mac_on_the_line(client, "mac_files") as mac:
        for path, source, code in tries:
            start_run(fake_openai, rpc, "Read", {"path": path, "machineId": "mac-1"})
            mac.refuse(mac.next_ask(), code, "That's where this Mac keeps passwords.")
            rpc.events_until_complete()

            refused = tool_output(fake_openai)["error"]
            assert TOOL in refused and f"source {source}" in refused, (path, code, refused)


def test_deny_reads_nothing(client: TestClient, rpc: Rpc, fake_openai: FakeOpenAI) -> None:
    with mac_on_the_line(client, "mac_files") as mac:
        start_run(fake_openai, rpc, TOOL, {"source": "codex"})
        rpc.events_until_complete()
        rpc.call("approval.decide", {"approval_id": the_card(rpc)["id"], "decision": "dismiss"})

        assert mac.asks_nothing_for(0.5), "the Mac was asked after the user denied it"


def test_a_tool_not_set_up_says_so(client: TestClient, rpc: Rpc, fake_openai: FakeOpenAI) -> None:
    with mac_on_the_line(client, "mac_files") as mac:
        start_run(fake_openai, rpc, TOOL, {"source": "codex"})
        rpc.events_until_complete()
        rpc.call("approval.decide", {"approval_id": the_card(rpc)["id"], "decision": "approve"})
        mac.answer(
            mac.next_ask(),
            {
                "source": "codex",
                "found": False,
                "session_count": 0,
                "last_active_at_ms": None,
                "items": [],
            },
        )
        result = what_it_gave(rpc)

    assert result["found"] is False
    assert result["items"] == []
    assert result["note"] == "Codex isn't set up on Vivek's MacBook Pro."


def test_a_setup_with_nothing_to_show_says_so(
    client: TestClient, rpc: Rpc, fake_openai: FakeOpenAI
) -> None:
    with mac_on_the_line(client, "mac_files") as mac:
        start_run(fake_openai, rpc, TOOL, {"source": "claude_code"})
        rpc.events_until_complete()
        rpc.call("approval.decide", {"approval_id": the_card(rpc)["id"], "decision": "approve"})
        mac.answer(mac.next_ask(), {**FOUND, "session_count": 0, "items": []})
        result = what_it_gave(rpc)

    assert result["note"] == (
        "Claude Code is set up on Vivek's MacBook Pro, with no connectors, plugins, skills,"
        " commands or recent prompts to show."
    )


def test_with_no_mac_with_files_on_it_says_why_and_shows_no_card(
    client: TestClient, rpc: Rpc, fake_openai: FakeOpenAI
) -> None:
    with mac_on_the_line(client, "mac_commands"):
        start_run(fake_openai, rpc, TOOL, {"source": "claude_code"})
        rpc.events_until_complete()

    assert "Files" in tool_output(fake_openai)["error"]
    assert rpc.call("approval.list")["cards"] == []


def test_only_a_chat_is_offered_it() -> None:
    offered = sorted(name for name, tools in TOOLSETS.items() if TOOL in tools)

    assert offered == ["chat"]
