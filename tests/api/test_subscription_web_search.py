"""End-to-end API tests for native in-turn Claude/ChatGPT subscription web search and fallback."""

from __future__ import annotations

import json
from typing import Any

import pytest

from atlas import config
from atlas.harness import codex_program
from tests.api.rpc import Rpc
from tests.fakes.fake_claude import FakeClaude, Use
from tests.fakes.fake_claude import Step as ClaudeStep
from tests.fakes.fake_codex import Call, FakeCodex, Own
from tests.fakes.fake_codex import Step as CodexStep

type Json = dict[str, Any]

_SAMPLE_RESULTS = json.dumps(
    {
        "results": [
            {
                "title": "Acme Q4 Release Notes",
                "url": "https://acme.example/q4",
                "snippet": "Acme shipped faster search in Q4.",
                "published": "2026-12-10",
            }
        ]
    }
)


def _claude_atlas(name: str, arguments: Json, call_id: str) -> Use:
    return Use(f"mcp__atlas__{name}", arguments, call_id)


def _claude_said(content: str, call_id: str = "toolu_send") -> Use:
    return _claude_atlas("SendToUser", {"content": content, "end_turn": True}, call_id)


def _codex_said(content: str, call_id: str = "call_send") -> Call:
    return Call("SendToUser", {"content": content, "end_turn": True}, call_id)


def test_claude_subscription_chat_uses_native_in_turn_web_search_without_subprocess(
    rpc: Rpc, fake_claude: FakeClaude
) -> None:
    fake_claude.turn(
        ClaudeStep(Use("WebSearch", {"query": "acme q4 release"}, "toolu_ws")),
        ClaudeStep(_claude_said("Acme shipped faster search in Q4.", "toolu_send")),
    )
    session = rpc.call("session.create")["session_id"]

    events = rpc.submit(session, "What did Acme ship in Q4?")

    assert [e["payload"]["content"] for e in events if e["type"] == "message.sent"] == [
        "Acme shipped faster search in Q4."
    ]
    [chat] = fake_claude.sessions
    assert chat.options.tools == ["WebSearch"]
    assert "WebSearch" not in chat.tools
    assert "GetWeather" in chat.tools
    assert chat.refused == []
    assert [c for c in fake_claude.calls if c.options.tools == ["WebSearch"]] == []


def test_claude_native_web_search_refuses_secrets_and_blocks_other_builtin_tools(
    rpc: Rpc, fake_claude: FakeClaude
) -> None:
    fake_claude.turn(
        ClaudeStep(
            Use(
                "WebSearch",
                {"query": "verify sk-ant-api03-AbCdEfGhIjKlMnOpQrStUvWxYz123456"},
                "toolu_ws",
            ),
            Use("Bash", {"command": "id"}, "toolu_bash"),
        ),
        ClaudeStep(_claude_said("I cannot send keys or run Bash.", "toolu_send")),
    )
    session = rpc.call("session.create")["session_id"]

    rpc.submit(session, "Search this key")

    [chat] = fake_claude.sessions
    assert "Refused:" in chat.answers["toolu_ws"]
    assert "WebSearch" in chat.refused
    assert "Bash" in chat.refused


def test_codex_subscription_chat_uses_native_in_turn_web_search_while_local_tools_stay_off(
    rpc: Rpc, fake_codex: FakeCodex
) -> None:
    fake_codex.turn(
        CodexStep(
            Own("webSearch", {"query": "acme q4 release"}),
            _codex_said("Acme shipped faster search in Q4.", "call_send"),
        ),
    )
    session = rpc.call("session.create")["session_id"]

    events = rpc.submit(session, "What did Acme ship in Q4?")

    assert [e["payload"]["content"] for e in events if e["type"] == "message.sent"] == [
        "Acme shipped faster search in Q4."
    ]
    [chat] = fake_codex.runs
    assert 'web_search="live"' in chat.argv
    assert chat.switched_off == set(codex_program.SWITCHED_OFF)
    assert chat.models is not None
    assert chat.models["models"][0]["supports_search_tool"] is True
    assert chat.models["models"][0]["shell_type"] == "disabled"
    assert "WebSearch" not in chat.tools
    assert "GetWeather" in chat.tools
    assert [c for c in fake_codex.calls if 'web_search="live"' in c.argv] == []


def test_codex_native_web_search_still_rejects_local_codex_tools(
    rpc: Rpc, fake_codex: FakeCodex
) -> None:
    fake_codex.turn(CodexStep(Own("commandExecution", {"command": "ls"})))
    session = rpc.call("session.create")["session_id"]

    events = rpc.submit(session, "Run a command")

    completed = [e["payload"] for e in events if e["type"] == "message.complete"]
    assert completed and completed[-1]["status"] == "error"


def test_explicit_free_search_disables_native_subscription_search_on_claude_and_codex(
    rpc: Rpc, fake_claude: FakeClaude, monkeypatch: Any
) -> None:
    from atlas.tools import research, web_in_the_browser

    async def fake_ddg(
        query: str,
        limit: int,
        time_range: str | None,
        context: Any,
    ) -> list[web_in_the_browser.Result]:
        del query, limit, time_range, context
        return [
            web_in_the_browser.Result(
                title="DDG Result",
                url="https://ddg.example/hit",
                snippet="Found by DuckDuckGo.",
            )
        ]

    monkeypatch.setattr(research, "_has_atlas_chrome", lambda: True)
    monkeypatch.setattr(web_in_the_browser, "search", fake_ddg)
    config.save_line("web_search", "free")

    fake_claude.turn(
        ClaudeStep(_claude_atlas("WebSearch", {"search_term": "explicit free"}, "toolu_ws")),
        ClaudeStep(_claude_said("Used free directly.", "toolu_send")),
    )
    session = rpc.call("session.create")["session_id"]
    rpc.submit(session, "Use explicit free")

    [chat] = fake_claude.sessions
    assert chat.options.tools == []
    assert "WebSearch" in chat.tools
    assert "https://ddg.example/hit" in chat.answers["toolu_ws"]
    assert [c for c in fake_claude.calls if c.options.tools == ["WebSearch"]] == []


def test_explicit_free_search_disables_native_search_on_codex(
    rpc: Rpc, fake_codex: FakeCodex, monkeypatch: Any
) -> None:
    from atlas.tools import research, web_in_the_browser

    async def fake_ddg(
        query: str,
        limit: int,
        time_range: str | None,
        context: Any,
    ) -> list[web_in_the_browser.Result]:
        del query, limit, time_range, context
        return [
            web_in_the_browser.Result(
                title="DDG Result",
                url="https://ddg.example/hit",
                snippet="Found by DuckDuckGo.",
            )
        ]

    monkeypatch.setattr(research, "_has_atlas_chrome", lambda: True)
    monkeypatch.setattr(web_in_the_browser, "search", fake_ddg)
    config.save_line("web_search", "free")

    fake_codex.turn(
        CodexStep(Call("WebSearch", {"search_term": "explicit free"}, "call_ws")),
        CodexStep(_codex_said("Used free directly.", "call_send")),
    )
    session = rpc.call("session.create")["session_id"]
    rpc.submit(session, "Use explicit free")

    [chat] = fake_codex.runs
    assert 'web_search="disabled"' in chat.argv
    assert chat.models is not None and chat.models["models"][0]["supports_search_tool"] is False
    assert "WebSearch" in chat.tools
    assert "https://ddg.example/hit" in str(chat.answers["call_ws"]["contentItems"][0]["text"])


def test_claude_direct_chat_separates_text_around_native_web_search(
    rpc: Rpc, fake_claude: FakeClaude
) -> None:
    fake_claude.turn(
        ClaudeStep("Let me look that up.", Use("WebSearch", {"query": "acme q4"}, "toolu_ws")),
        ClaudeStep("Acme grew 40% in Q4."),
    )
    session = rpc.call("session.create", {"chat_mode": "direct"})["session_id"]

    events = rpc.submit(session, "How did Acme do in Q4?")

    completed = [e["payload"] for e in events if e["type"] == "message.complete"]
    assert completed[-1]["text"] == "Let me look that up.\n\nAcme grew 40% in Q4."
    history = rpc.call("session.history", {"session_id": session})["messages"]
    assert [m["text"] for m in history if m["role"] == "atlas"] == [
        "Let me look that up.\n\nAcme grew 40% in Q4."
    ]


def test_claude_direct_chat_joins_adjacent_text_and_separates_searches_before_atlas_tool(
    rpc: Rpc, fake_claude: FakeClaude
) -> None:
    fake_claude.turn(
        ClaudeStep(Use("WebSearch", {"query": "acme overview"}, "toolu_ws_0")),
        ClaudeStep(
            "Checking ",
            "Acme's report.",
            Use("WebSearch", {"query": "acme q4 revenue"}, "toolu_ws_1"),
            Use("WebSearch", {"query": "acme q4 margin"}, "toolu_ws_2"),
        ),
        ClaudeStep(
            "Revenue rose 40%.",
            _claude_atlas("GetWeather", {}, "toolu_weather"),
        ),
        ClaudeStep("Forecast checked too."),
    )
    session = rpc.call("session.create", {"chat_mode": "direct"})["session_id"]

    events = rpc.submit(session, "Check Acme and weather")

    completed = [e["payload"] for e in events if e["type"] == "message.complete"]
    assert completed[-1]["text"] == "Forecast checked too."
    history = rpc.call("session.history", {"session_id": session})["messages"]
    [atlas_msg] = [m for m in history if m["role"] == "atlas"]
    assert [p["text"] for p in atlas_msg["parts"] if p["kind"] == "text"] == [
        "Checking Acme's report.\n\nRevenue rose 40%.",
        "Forecast checked too.",
    ]
    assert atlas_msg["text"] == "Forecast checked too."


@pytest.mark.parametrize(
    "steps",
    [
        pytest.param(
            (
                CodexStep(
                    "Let me look that up.",
                    Own("webSearch", {"query": "acme q4"}),
                    "Acme grew 40% in Q4.",
                ),
            ),
            id="single-step",
        ),
        pytest.param(
            (
                CodexStep("Let me look that up.", Own("webSearch", {"query": "acme q4"})),
                CodexStep("Acme grew 40% in Q4."),
            ),
            id="multi-step",
        ),
    ],
)
def test_codex_direct_chat_separates_text_around_native_web_search(
    rpc: Rpc, fake_codex: FakeCodex, steps: tuple[CodexStep, ...]
) -> None:
    fake_codex.turn(*steps)
    session = rpc.call("session.create", {"chat_mode": "direct"})["session_id"]

    events = rpc.submit(session, "How did Acme do in Q4?")

    completed = [e["payload"] for e in events if e["type"] == "message.complete"]
    assert completed[-1]["text"] == "Let me look that up.\n\nAcme grew 40% in Q4."
    history = rpc.call("session.history", {"session_id": session})["messages"]
    assert [m["text"] for m in history if m["role"] == "atlas"] == [
        "Let me look that up.\n\nAcme grew 40% in Q4."
    ]
