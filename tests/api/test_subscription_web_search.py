"""End-to-end API tests for isolated Claude/ChatGPT subscription WebSearch."""

from __future__ import annotations

import json
from typing import Any

from atlas import config
from atlas.source_evidence import FROM_THE_WEB
from tests.api.rpc import Rpc
from tests.fakes.fake_claude import FakeClaude, Use
from tests.fakes.fake_claude import Step as ClaudeStep
from tests.fakes.fake_codex import Call, FakeCodex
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


def test_claude_subscription_chat_uses_isolated_claude_web_search_without_search_key(
    rpc: Rpc, fake_claude: FakeClaude
) -> None:
    fake_claude.answer(_SAMPLE_RESULTS, when=lambda c: c.options.tools == ["WebSearch"])
    fake_claude.turn(
        ClaudeStep(_claude_atlas("WebSearch", {"search_term": "acme q4 release"}, "toolu_ws")),
        ClaudeStep(_claude_said("Acme shipped faster search in Q4.", "toolu_send")),
    )
    session = rpc.call("session.create")["session_id"]

    events = rpc.submit(session, "What did Acme ship in Q4?")

    assert [e["payload"]["content"] for e in events if e["type"] == "message.sent"] == [
        "Acme shipped faster search in Q4."
    ]
    [chat] = fake_claude.sessions
    assert "WebSearch" in chat.tools
    assert "https://acme.example/q4" in chat.answers["toolu_ws"]
    assert FROM_THE_WEB in chat.answers["toolu_ws"]
    search_calls = [c for c in fake_claude.calls if c.options.tools == ["WebSearch"]]
    assert len(search_calls) == 1
    assert search_calls[0].options.mcp_servers == {}
    assert search_calls[0].options.strict_mcp_config is True


def test_codex_subscription_chat_uses_isolated_codex_web_search_while_main_turn_stays_locked(
    rpc: Rpc, fake_codex: FakeCodex
) -> None:
    fake_codex.answer(_SAMPLE_RESULTS, when=lambda c: 'web_search="live"' in c.argv)
    fake_codex.turn(
        CodexStep(Call("WebSearch", {"search_term": "acme q4 release"}, "call_ws")),
        CodexStep(_codex_said("Acme shipped faster search in Q4.", "call_send")),
    )
    session = rpc.call("session.create")["session_id"]

    events = rpc.submit(session, "What did Acme ship in Q4?")

    assert [e["payload"]["content"] for e in events if e["type"] == "message.sent"] == [
        "Acme shipped faster search in Q4."
    ]
    [chat] = fake_codex.runs
    assert "WebSearch" in chat.tools
    assert 'web_search="disabled"' in chat.argv
    assert chat.models is not None and chat.models["models"][0]["supports_search_tool"] is False
    tool_answer = str(chat.answers["call_ws"]["contentItems"][0]["text"])
    assert "https://acme.example/q4" in tool_answer
    assert FROM_THE_WEB in tool_answer
    search_calls = [c for c in fake_codex.calls if 'web_search="live"' in c.argv]
    assert len(search_calls) == 1
    assert search_calls[0].models is not None
    assert search_calls[0].models["models"][0]["supports_search_tool"] is True
    assert search_calls[0].models["models"][0]["shell_type"] == "disabled"


def test_web_search_refuses_query_carrying_secret_before_calling_subscription(
    rpc: Rpc, fake_claude: FakeClaude
) -> None:
    fake_claude.answer(_SAMPLE_RESULTS, when=lambda c: c.options.tools == ["WebSearch"])
    fake_claude.turn(
        ClaudeStep(
            _claude_atlas(
                "WebSearch",
                {"search_term": "verify sk-ant-api03-AbCdEfGhIjKlMnOpQrStUvWxYz123456"},
                "toolu_ws",
            )
        ),
        ClaudeStep(_claude_said("I cannot send keys to search.", "toolu_send")),
    )
    session = rpc.call("session.create")["session_id"]

    rpc.submit(session, "Search this key")

    [chat] = fake_claude.sessions
    assert "Refused:" in chat.answers["toolu_ws"]
    assert [c for c in fake_claude.calls if c.options.tools == ["WebSearch"]] == []


def test_subscription_web_search_falls_back_to_duckduckgo_and_respects_explicit_free(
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
                title="DDG Fallback",
                url="https://ddg.example/hit",
                snippet="Found by DuckDuckGo.",
            )
        ]

    monkeypatch.setattr(research, "_has_atlas_chrome", lambda: True)
    monkeypatch.setattr(web_in_the_browser, "search", fake_ddg)

    fake_claude.answer(None, when=lambda c: c.options.tools == ["WebSearch"])
    fake_claude.turn(
        ClaudeStep(_claude_atlas("WebSearch", {"search_term": "fallback check"}, "toolu_ws_1")),
        ClaudeStep(_claude_said("Got DDG fallback.", "toolu_send_1")),
    )
    session = rpc.call("session.create")["session_id"]
    rpc.submit(session, "Try search")

    [chat] = fake_claude.sessions
    assert "https://ddg.example/hit" in chat.answers["toolu_ws_1"]
    assert "free search's" in chat.answers["toolu_ws_1"]
    assert len([c for c in fake_claude.calls if c.options.tools == ["WebSearch"]]) == 1

    config.save_line("web_search", "free")
    fake_claude.answer(_SAMPLE_RESULTS, when=lambda c: c.options.tools == ["WebSearch"])
    fake_claude.turn(
        ClaudeStep(_claude_atlas("WebSearch", {"search_term": "explicit free"}, "toolu_ws_2")),
        ClaudeStep(_claude_said("Used free directly.", "toolu_send_2")),
    )
    rpc.submit(session, "Use explicit free")

    assert "https://ddg.example/hit" in chat.answers["toolu_ws_2"]
    assert len([c for c in fake_claude.calls if c.options.tools == ["WebSearch"]]) == 1
