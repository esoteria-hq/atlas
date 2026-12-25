"""Tests for the warm interactive chat subscription session pool."""

from __future__ import annotations

import asyncio
import tempfile
from dataclasses import dataclass
from datetime import UTC, datetime, timedelta
from pathlib import Path
from types import TracebackType
from typing import Any, Self

from claude_agent_sdk.types import (
    HookContext,
    HookInput,
    HookJSONOutput,
    PermissionResultAllow,
    PermissionResultDeny,
    ToolPermissionContext,
)

from atlas.harness import codex_program
from atlas.harness.codex_app_server import Connection
from atlas.harness.warm_chat_sessions import (
    ClaudeSessionBridge,
    ClaudeWarmKey,
    CodexWarmKey,
    WarmChatPool,
    WarmClaudeSession,
    WarmCodexSession,
    follow_up_delta,
    snapshot_history,
)
from atlas.one_off_tasks import OneOffTasks
from atlas.store.sessions import JsonObject


class _Clock:
    def __init__(self, start: datetime) -> None:
        self.now = start

    def __call__(self) -> datetime:
        return self.now

    def advance(self, seconds: float) -> None:
        self.now += timedelta(seconds=seconds)


class _FakeClaudeClient:
    def __init__(self) -> None:
        self.closed = False

    async def __aenter__(self) -> Self:
        return self

    async def __aexit__(
        self,
        exc_type: type[BaseException] | None,
        exc_val: BaseException | None,
        exc_tb: TracebackType | None,
    ) -> bool | None:
        self.closed = True
        return None

    async def query(self, prompt: Any) -> None:
        del prompt

    async def interrupt(self) -> None:
        return None

    def receive_response(self) -> Any:
        raise NotImplementedError


class _FakeCodexServer:
    def __init__(self) -> None:
        self.closed = False

    async def send(self, message: JsonObject) -> None:
        del message

    async def receive(self) -> JsonObject | None:
        return None

    async def close(self) -> None:
        self.closed = True


@dataclass
class _FakeDelegate:
    calls: list[tuple[str, dict[str, Any]]]
    hooks: list[tuple[str, str | None]]

    async def handle_tool(self, name: str, arguments: dict[str, Any]) -> dict[str, Any]:
        self.calls.append((name, arguments))
        return {"content": [{"type": "text", "text": f"ok:{name}"}]}

    async def pre_tool_use(
        self, data: HookInput, tool_use_id: str | None, context: HookContext
    ) -> HookJSONOutput:
        del context
        self.hooks.append((str(data.get("tool_name")), tool_use_id))
        return {}


def _claude_key(
    *, model: str | None = "claude-sonnet-4-6", effort: str | None = "high", instructions: str = "a"
) -> ClaudeWarmKey:
    return ClaudeWarmKey(
        claude=Path("/usr/bin/claude"),
        sign_in_key="program",
        model=model,
        effort=effort,
        instructions_sha256=instructions,
        tools_sha256="tools-v1",
        cwd=Path("/tmp"),
    )


def _codex_key(*, model: str | None = None, instructions: str = "a") -> CodexWarmKey:
    return CodexWarmKey(
        codex=Path("/usr/bin/codex"),
        sign_in="program",
        model=model,
        effort="high",
        instructions_sha256=instructions,
        tools_sha256="tools-v1",
        codex_home="",
    )


def _warm_claude(
    items: list[JsonObject], *, key: ClaudeWarmKey | None = None
) -> tuple[WarmClaudeSession, _FakeClaudeClient]:
    client = _FakeClaudeClient()
    folder = tempfile.TemporaryDirectory(prefix="atlas-test-claude-")
    (Path(folder.name) / "instructions.md").write_text("hi", encoding="utf-8")
    bridge = ClaudeSessionBridge(
        frozenset({"SendToUser"}), not_atlas="not atlas", not_answered="not answered"
    )
    entry = WarmClaudeSession(
        key=key or _claude_key(),
        client=client,
        bridge=bridge,
        folder=folder,
        model="claude-sonnet-4-6",
        history=snapshot_history(items),
    )
    return entry, client


def _warm_codex(
    items: list[JsonObject], *, key: CodexWarmKey | None = None
) -> tuple[WarmCodexSession, _FakeCodexServer]:
    server = _FakeCodexServer()
    folder = tempfile.TemporaryDirectory(prefix="atlas-test-codex-")
    opened = codex_program.Opened(
        Connection(server), Path(folder.name), "chatgpt", "pro", "a@b.c", "0.172.0"
    )
    entry = WarmCodexSession(
        key=key or _codex_key(),
        server=server,
        opened=opened,
        thread_id="thread-1",
        model="gpt-5",
        folder=folder,
        history=snapshot_history(items),
    )
    return entry, server


def test_follow_up_delta_returns_only_appended_items_and_rejects_prefix_mutation() -> None:
    turn_1: list[JsonObject] = [
        {"type": "message", "role": "user", "content": "Who is Dana?"},
        {"type": "message", "role": "assistant", "content": "I don't know Dana yet."},
    ]
    snap = snapshot_history(turn_1)

    turn_2 = [*turn_1, {"type": "message", "role": "user", "content": "OK, what now?"}]
    assert follow_up_delta(snap, turn_2) == [
        {"type": "message", "role": "user", "content": "OK, what now?"}
    ]
    assert follow_up_delta(snap, turn_1) is None

    compacted: list[JsonObject] = [
        {"type": "message", "role": "user", "content": "Summary of earlier chat"},
        {"type": "message", "role": "user", "content": "OK, what now?"},
        {"type": "message", "role": "user", "content": "Extra"},
    ]
    assert follow_up_delta(snap, compacted) is None


def test_bridge_routes_to_active_delegate_and_fails_safe_when_unbound() -> None:
    async def run() -> None:
        bridge = ClaudeSessionBridge(
            frozenset({"SearchRolodex"}), not_atlas="no", not_answered="idle"
        )
        ctx = ToolPermissionContext(tool_use_id="u1")
        assert isinstance(
            await bridge.may_use("mcp__atlas__SearchRolodex", {}, ctx), PermissionResultAllow
        )
        denied = await bridge.may_use("Bash", {}, ctx)
        assert isinstance(denied, PermissionResultDeny) and denied.message == "no"

        handler = bridge.handler("SearchRolodex")
        assert await handler({"words": "Dana"}) == {"content": [{"type": "text", "text": "idle"}]}

        delegate = _FakeDelegate([], [])
        bridge.bind(delegate)
        assert await handler({"words": "Dana"}) == {
            "content": [{"type": "text", "text": "ok:SearchRolodex"}]
        }
        hook_data: HookInput = {
            "hook_event_name": "PreToolUse",
            "tool_name": "mcp__atlas__SearchRolodex",
            "tool_input": {},
            "tool_use_id": "toolu_1",
            "session_id": "s1",
            "transcript_path": "",
            "cwd": "",
        }
        await bridge.pre_tool_use(hook_data, "toolu_1", {"signal": None})
        assert delegate.calls == [("SearchRolodex", {"words": "Dana"})]
        assert delegate.hooks == [("mcp__atlas__SearchRolodex", "toolu_1")]

        bridge.unbind()
        assert await handler({"words": "Dana"}) == {"content": [{"type": "text", "text": "idle"}]}

    asyncio.run(run())


def test_pool_reuses_matching_claude_session_and_pops_for_exclusive_ownership() -> None:
    async def run() -> None:
        clock = _Clock(datetime(2026, 12, 17, 10, 0, tzinfo=UTC))
        one_offs = OneOffTasks()
        pool = WarmChatPool(one_offs=one_offs, clock=clock, idle_ttl_seconds=300.0)
        turn_1: list[JsonObject] = [{"type": "message", "role": "user", "content": "Hi"}]
        entry, client = _warm_claude(turn_1)
        pool.park("s1", entry)
        assert pool.active_count() == 1

        clock.advance(120.0)
        turn_2 = [*turn_1, {"type": "message", "role": "user", "content": "Next"}]
        taken = pool.take_claude("s1", _claude_key(), turn_2)
        assert taken is not None
        got, delta = taken
        assert got is entry and delta == [{"type": "message", "role": "user", "content": "Next"}]
        assert pool.active_count() == 0
        assert pool.take_claude("s1", _claude_key(), turn_2) is None
        assert not client.closed

        await pool.aclose()
        await one_offs.aclose()

    asyncio.run(run())


def test_pool_invalidates_and_closes_on_ttl_key_mismatch_prefix_drift_and_backend_switch() -> None:
    async def run() -> None:
        clock = _Clock(datetime(2026, 12, 17, 10, 0, tzinfo=UTC))
        one_offs = OneOffTasks()
        pool = WarmChatPool(one_offs=one_offs, clock=clock, idle_ttl_seconds=300.0)
        turn_1: list[JsonObject] = [{"type": "message", "role": "user", "content": "Hi"}]
        turn_2 = [*turn_1, {"type": "message", "role": "user", "content": "Next"}]

        # TTL expiry
        e_ttl, c_ttl = _warm_claude(turn_1)
        pool.park("s-ttl", e_ttl)
        clock.advance(301.0)
        assert pool.take_claude("s-ttl", _claude_key(), turn_2) is None

        # Key mismatch (effort changed)
        e_key, c_key = _warm_claude(turn_1)
        pool.park("s-key", e_key)
        assert pool.take_claude("s-key", _claude_key(effort="low"), turn_2) is None

        # Prefix drift (compaction)
        e_drift, c_drift = _warm_claude(turn_1)
        pool.park("s-drift", e_drift)
        assert (
            pool.take_claude(
                "s-drift",
                _claude_key(),
                [
                    {"type": "message", "role": "user", "content": "Compacted"},
                    {"type": "message", "role": "user", "content": "Next"},
                ],
            )
            is None
        )

        # Cross-backend switch (Claude parked -> Codex requested)
        e_cross, c_cross = _warm_claude(turn_1)
        pool.park("s-cross", e_cross)
        assert pool.take_codex("s-cross", _codex_key(), turn_2) is None

        await pool.aclose()
        await one_offs.aclose()
        assert all(c.closed for c in (c_ttl, c_key, c_drift, c_cross))

    asyncio.run(run())


def test_pool_enforces_lru_cap_sweep_idle_and_aclose() -> None:
    async def run() -> None:
        clock = _Clock(datetime(2026, 12, 17, 10, 0, tzinfo=UTC))
        one_offs = OneOffTasks()
        pool = WarmChatPool(one_offs=one_offs, clock=clock, idle_ttl_seconds=300.0, max_sessions=2)
        items: list[JsonObject] = [{"type": "message", "role": "user", "content": "Hi"}]

        e1, c1 = _warm_claude(items)
        pool.park("s1", e1)
        clock.advance(10.0)
        e2, s2 = _warm_codex(items)
        pool.park("s2", e2)
        clock.advance(10.0)
        e3, c3 = _warm_claude(items)
        pool.park("s3", e3)

        assert pool.active_count() == 2
        clock.advance(295.0)
        assert pool.sweep_idle() == 1
        assert pool.active_count() == 1

        await pool.aclose()
        await one_offs.aclose()
        assert c1.closed and s2.closed and c3.closed

    asyncio.run(run())


def _awake(pool: WarmChatPool, clock: _Clock, seconds: int) -> None:
    for _ in range(seconds // 60):
        clock.advance(60.0)
        pool.sweep_idle()


def test_only_the_last_two_long_chats_are_kept_past_five_minutes_and_none_past_the_hour() -> None:
    async def run() -> None:
        clock = _Clock(datetime(2026, 12, 17, 10, 0, tzinfo=UTC))
        one_offs = OneOffTasks()
        pool = WarmChatPool(one_offs=one_offs, clock=clock)
        before: list[JsonObject] = [{"type": "message", "role": "user", "content": "Hi"}]
        now = [*before, {"type": "message", "role": "user", "content": "Back"}]
        clients: dict[str, _FakeClaudeClient] = {}
        for name in ("short", "long-1", "long-2", "long-3"):
            entry, clients[name] = _warm_claude(before)
            entry.long_chat = name != "short"
            pool.park(name, entry)
            clock.advance(1.0)

        _awake(pool, clock, 360)
        await asyncio.sleep(0)
        assert [name for name, client in clients.items() if client.closed] == ["short", "long-1"]

        _awake(pool, clock, 2700)
        taken = pool.take_claude("long-2", _claude_key(), now)
        assert taken is not None and taken[1] == now[1:]
        assert pool.take_claude("long-3", _claude_key(instructions="b"), now) is None, (
            "a long chat whose instructions changed starts afresh, as any other"
        )

        pool.park("long-2", taken[0])
        _awake(pool, clock, 3360)
        assert pool.active_count() == 0
        await pool.aclose()
        await one_offs.aclose()
        assert all(client.closed for client in clients.values())

    asyncio.run(run())


def test_a_long_chat_is_not_kept_past_five_minutes_once_the_computer_slept() -> None:
    async def run() -> None:
        clock = _Clock(datetime(2026, 12, 17, 10, 0, tzinfo=UTC))
        one_offs = OneOffTasks()
        pool = WarmChatPool(one_offs=one_offs, clock=clock)
        before: list[JsonObject] = [{"type": "message", "role": "user", "content": "Hi"}]
        now = [*before, {"type": "message", "role": "user", "content": "Back"}]

        long_sleep, _ = _warm_claude(before)
        long_sleep.long_chat = True
        pool.park("s", long_sleep)
        clock.advance(1800.0)
        assert pool.take_claude("s", _claude_key(), now) is None, "before any sweep after waking"

        short_sleep, _ = _warm_claude(before)
        short_sleep.long_chat = True
        pool.park("s", short_sleep)
        clock.advance(200.0)
        _awake(pool, clock, 120)
        assert pool.active_count() == 0, "its connection may have died in the sleep"
        await pool.aclose()
        await one_offs.aclose()

    asyncio.run(run())
