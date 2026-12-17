"""Unit tests for the isolated Claude and ChatGPT subscription web-search adapter."""

from __future__ import annotations

import asyncio
import json
from datetime import UTC, datetime, timedelta
from pathlib import Path
from typing import Any

import pytest
from claude_agent_sdk.types import (
    PermissionResultAllow,
    PermissionResultDeny,
    ToolPermissionContext,
)

from atlas import config, paths
from atlas.harness import claude_turns, codex_app_server, codex_program
from atlas.harness.subscription_web_search import (
    SubscriptionSearcher,
    allow_only_web_search,
    parse_search_results,
    take_codex_search_item,
)
from atlas.store import model_keys
from atlas.store import subscription_waterfall as waterfall_store
from atlas.store.db import connect
from atlas.tools.services import SubscriptionSearchError
from tests.fakes.fake_claude import FakeClaude
from tests.fakes.fake_claude import claude_program as make_fake_claude
from tests.fakes.fake_codex import FakeCodex
from tests.fakes.fake_codex import codex_program as make_fake_codex

NOW = datetime(2026, 12, 17, 12, 0, tzinfo=UTC)


class _Clock:
    def __init__(self, start: datetime = NOW) -> None:
        self.now = start

    def __call__(self) -> datetime:
        return self.now

    def advance(self, seconds: float) -> None:
        self.now += timedelta(seconds=seconds)


def test_claude_search_permission_gate_allows_only_web_search_and_structured_output() -> None:
    async def run() -> None:
        ctx = ToolPermissionContext(tool_use_id="toolu_1")
        assert isinstance(
            await allow_only_web_search("WebSearch", {"query": "python 3.13"}, ctx),
            PermissionResultAllow,
        )
        assert isinstance(
            await allow_only_web_search("StructuredOutput", {}, ctx),
            PermissionResultAllow,
        )
        for forbidden in (
            "Bash",
            "Read",
            "Write",
            "Edit",
            "WebFetch",
            "Agent",
            "mcp__atlas__Shell",
        ):
            result = await allow_only_web_search(forbidden, {}, ctx)
            assert isinstance(result, PermissionResultDeny), f"{forbidden} must be denied"

    asyncio.run(run())


def test_parse_search_results_validates_urls_deduplicates_and_strips_fences() -> None:
    payload = (
        "```json\n"
        + json.dumps(
            {
                "results": [
                    {
                        "title": "  Acme Release  ",
                        "url": "https://acme.example/release",
                        "snippet": "Launched Q4.",
                        "published": "2026-12-01",
                    },
                    {
                        "title": "Duplicate",
                        "url": "https://acme.example/release",
                        "snippet": "Dup",
                        "published": None,
                    },
                    {
                        "title": "Evil JS",
                        "url": "javascript:alert(1)",
                        "snippet": "Bad",
                        "published": None,
                    },
                    {
                        "title": "Local file",
                        "url": "file:///etc/passwd",
                        "snippet": "Bad",
                        "published": None,
                    },
                    {
                        "title": "Second Result",
                        "url": "http://beta.example/news",
                        "snippet": "Fresh update.",
                        "published": "",
                    },
                ]
            }
        )
        + "\n```"
    )

    parsed = parse_search_results(payload, max_results=5)
    assert [(r.title, r.url, r.snippet, r.published) for r in parsed] == [
        ("Acme Release", "https://acme.example/release", "Launched Q4.", "2026-12-01"),
        ("Second Result", "http://beta.example/news", "Fresh update.", None),
    ]

    assert len(parse_search_results(payload, max_results=1)) == 1
    with pytest.raises(SubscriptionSearchError):
        parse_search_results("not json", max_results=5)
    with pytest.raises(SubscriptionSearchError):
        parse_search_results(
            {"results": [{"title": "Bad", "url": "ftp://x", "snippet": "y"}]}, max_results=5
        )


def test_codex_search_item_guard_allows_web_search_and_rejects_local_tools() -> None:
    assert take_codex_search_item({"type": "webSearch", "id": "ws_1"}) is None
    assert take_codex_search_item({"type": "agentMessage", "id": "m_1"}) is None
    with pytest.raises(SubscriptionSearchError):
        take_codex_search_item({"type": "commandExecution", "id": "cmd_1"})
    with pytest.raises(SubscriptionSearchError):
        take_codex_search_item({"type": "mcpToolCall", "server": "node", "tool": "eval"})


def test_claude_subscription_search_runs_isolated_and_caches_results(
    isolated_home: Path, tmp_path: Path, monkeypatch: Any
) -> None:
    monkeypatch.setenv("PATH", f"{make_fake_claude(tmp_path / 'bin').parent}:/usr/bin:/bin")
    monkeypatch.setenv("ANTHROPIC_API_KEY", "sk-ant-should-not-leak")
    config.save_line("model", "claude-subscription")
    fake = FakeClaude()
    fake.answer(
        json.dumps(
            {
                "results": [
                    {
                        "title": "Atlas Docs",
                        "url": "https://atlas.example/docs",
                        "snippet": "Subscription search works.",
                        "published": "2026-12-10",
                    }
                ]
            }
        ),
        when=lambda call: call.options.tools == ["WebSearch"],
    )
    claude_turns.use_client(fake.connect)
    clock = _Clock()

    async def run() -> None:
        with connect() as db:
            searcher = SubscriptionSearcher(db, clock)
            assert searcher.available()
            first = await searcher.search("atlas docs", max_results=5, time_range="week")
            assert first.metadata() == {
                "provider": "claude-subscription",
                "estimated_usd": 0.0,
                "actual_usd": 0.0,
            }
            assert len(first.results) == 1
            assert first.results[0].url == "https://atlas.example/docs"

            clock.advance(60.0)
            second = await searcher.search("Atlas Docs", max_results=5, time_range="week")
            assert second.results[0].url == "https://atlas.example/docs"

        [call] = fake.calls
        assert call.options.tools == ["WebSearch"]
        assert call.options.allowed_tools == []
        assert call.options.mcp_servers == {}
        assert call.options.strict_mcp_config is True
        assert call.options.setting_sources == []
        assert call.options.max_turns == 4
        assert call.options.cwd is not None and Path(call.options.cwd) != paths.atlas_home()
        assert call.options.env.get("ANTHROPIC_API_KEY") == ""
        assert call.options.output_format is not None
        assert "past week" in call.prompt.lower()

    try:
        asyncio.run(run())
    finally:
        claude_turns.use_client(None)


def test_codex_subscription_search_enables_only_web_search_and_locks_local_tools(
    isolated_home: Path, tmp_path: Path, monkeypatch: Any
) -> None:
    monkeypatch.setenv("PATH", f"{make_fake_codex(tmp_path / 'bin').parent}:/usr/bin:/bin")
    config.save_line("model", "chatgpt-subscription")
    fake = FakeCodex(config_mcp_servers={"node_repl": {"command": "node"}})
    fake.answer(
        json.dumps(
            {
                "results": [
                    {
                        "title": "Codex Search",
                        "url": "https://openai.example/codex",
                        "snippet": "Live web search answer.",
                        "published": None,
                    }
                ]
            }
        ),
        when=lambda call: 'web_search="live"' in call.argv,
    )
    codex_app_server.use_server(fake.start)

    async def run() -> None:
        with connect() as db:
            searcher = SubscriptionSearcher(db, _Clock())
            assert searcher.available()
            evidence = await searcher.search("codex search", max_results=3)
            assert evidence.metadata()["provider"] == "chatgpt-subscription"
            assert [r.url for r in evidence.results] == ["https://openai.example/codex"]

        [call] = fake.calls
        assert 'web_search="live"' in call.argv
        for feature in codex_program.SWITCHED_OFF:
            assert feature in call.argv
        assert call.models is not None
        model_entry = call.models["models"][0]
        assert model_entry["supports_search_tool"] is True
        assert model_entry["shell_type"] == "disabled"
        assert model_entry["apply_patch_tool_type"] is None
        assert call.thread is not None
        assert call.thread["sandbox"] == "read-only"
        assert call.thread["ephemeral"] is True
        assert call.thread["dynamicTools"] == []
        assert call.thread.get("config") == {"mcp_servers": {"node_repl": {"enabled": False}}}
        assert call.output_schema is not None
        assert call.closed

    try:
        asyncio.run(run())
    finally:
        codex_app_server.use_server(None)


def test_subscription_search_fails_over_from_rate_limited_primary_to_backup(
    isolated_home: Path, tmp_path: Path, monkeypatch: Any
) -> None:
    bin_dir = tmp_path / "bin"
    make_fake_claude(bin_dir)
    make_fake_codex(bin_dir)
    monkeypatch.setenv("PATH", f"{bin_dir}:/usr/bin:/bin")
    fake_claude = FakeClaude()
    fake_claude.at_its_limit(NOW.timestamp() + 3600)
    fake_codex = FakeCodex()
    fake_codex.answer(
        json.dumps(
            {
                "results": [
                    {
                        "title": "Backup Result",
                        "url": "https://backup.example/result",
                        "snippet": "Answered by backup ChatGPT plan.",
                        "published": None,
                    }
                ]
            }
        )
    )
    claude_turns.use_client(fake_claude.connect)
    codex_app_server.use_server(fake_codex.start)

    async def run() -> None:
        with connect() as db:
            model_keys.choose_subscription(db, "claude", now=NOW.timestamp())
            waterfall_store.save_backup(
                db, waterfall_store.SubscriptionSpec("chatgpt"), now=NOW.timestamp()
            )
            searcher = SubscriptionSearcher(db, _Clock())
            evidence = await searcher.search("failover query", max_results=5)
            assert evidence.metadata()["provider"] == "chatgpt-subscription"
            assert [r.url for r in evidence.results] == ["https://backup.example/result"]
            assert "claude" in waterfall_store.active_cooldowns(db, now=NOW.timestamp())

    try:
        asyncio.run(run())
    finally:
        claude_turns.use_client(None)
        codex_app_server.use_server(None)
