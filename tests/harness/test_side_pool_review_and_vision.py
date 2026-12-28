"""Warm Codex and Claude side-worker reuse for Auto Review and vision side calls."""

from __future__ import annotations

import asyncio
import time
from contextlib import closing
from pathlib import Path
from typing import Any, cast

import pytest

from atlas import config
from atlas.harness import claude_turns, codex_app_server
from atlas.harness.openai_transport import ModelRequest
from atlas.harness.side_workers import ClaudeSlotKey, SideCallPool
from atlas.one_off_tasks import OneOffTasks
from atlas.pictures import Picture
from atlas.store import model_keys
from atlas.store.db import connect
from atlas.store.sessions import Message
from tests.fakes.fake_claude import FakeClaude, claude_program
from tests.fakes.fake_codex import FakeCodex, codex_program
from tests.waits import HANG_GUARD


def test_codex_side_pool_reuses_warm_servers_for_auto_review_and_vision(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    codex = codex_program(tmp_path)
    monkeypatch.setattr("atlas.harness.codex_subscription.users_codex", lambda: codex)
    fake = FakeCodex()
    fake.answer("ALLOW 1")
    fake.answer("ALLOW 2")
    fake.answer("Play button at (797, 175)")
    fake.answer("ALLOW 3")
    codex_app_server.use_server(fake.start)
    try:

        async def scenario() -> None:
            one_offs = OneOffTasks()
            pool = SideCallPool(one_offs=one_offs)
            try:
                with closing(connect()) as database:
                    model_keys.choose_subscription(
                        database, "chatgpt", sign_in="program", now=time.time()
                    )
                    transport = pool.transport(
                        None,
                        model=config.language_model().model,
                        profile="dana",
                        database=database,
                        side_slot=False,
                    )
                    review_req = ModelRequest(
                        "Review this call.",
                        [Message("user", "Click Play")],
                        "low",
                        200,
                        cache_scope="auto_review",
                        runs_own=False,
                    )
                    vision_req = ModelRequest(
                        "Describe this window.",
                        [Message("user", "Where is Play?")],
                        "medium",
                        200,
                        picture=Picture("image/png", "iVBORw0KGgo="),
                        cache_scope="vision",
                        runs_own=False,
                    )
                    r1 = await transport.reply(review_req)
                    r2 = await transport.reply(review_req)
                    v1 = await transport.reply(vision_req)
                    r3 = await transport.reply(review_req)
                    assert (r1.text, r2.text, v1.text, r3.text) == (
                        "ALLOW 1",
                        "ALLOW 2",
                        "Play button at (797, 175)",
                        "ALLOW 3",
                    )
                    # Scope-isolated warm slots: 4 calls across auto_review and vision spawn 2.
                    assert len(fake.started) == 2
            finally:
                await pool.aclose()
                await one_offs.aclose()

        asyncio.run(scenario())
    finally:
        codex_app_server.use_server(None)


def test_claude_side_pool_reuses_warm_workers_for_auto_review_and_vision_on_primary_model(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    claude = claude_program(tmp_path)
    monkeypatch.setattr("atlas.harness.claude_subscription.users_claude", lambda: claude)
    fake = FakeClaude()
    fake.answer("ALLOW 1")
    fake.answer("ALLOW 2")
    fake.answer("Play button at (797, 175)")
    claude_turns.use_client(fake.connect)
    try:

        async def scenario() -> None:
            one_offs = OneOffTasks()
            pool = SideCallPool(one_offs=one_offs)
            try:
                with closing(connect()) as database:
                    model_keys.choose_subscription(
                        database, "claude", sign_in="program", model="sonnet", now=time.time()
                    )
                    transport = pool.transport(
                        None,
                        model=config.language_model().model,
                        profile="dana",
                        database=database,
                        side_slot=False,
                    )
                    review_req = ModelRequest(
                        "Review this call.",
                        [Message("user", "Click Play")],
                        "low",
                        200,
                        cache_scope="auto_review",
                        runs_own=False,
                    )
                    vision_req = ModelRequest(
                        "Describe this window.",
                        [Message("user", "Where is Play?")],
                        "medium",
                        200,
                        picture=Picture("image/png", "iVBORw0KGgo="),
                        cache_scope="vision",
                        runs_own=False,
                    )
                    r1 = await transport.reply(review_req)
                    await asyncio.sleep(0.02)
                    r2 = await transport.reply(review_req)
                    v1 = await transport.reply(vision_req)
                    assert (r1.text, r2.text, v1.text) == (
                        "ALLOW 1",
                        "ALLOW 2",
                        "Play button at (797, 175)",
                    )
                    # Auto Review and vision stay on the user's chosen model ("sonnet"), not Haiku.
                    assert [c.options.model for c in fake.calls] == ["sonnet", "sonnet", "sonnet"]
                    assert len(fake.calls) == 3
            finally:
                await pool.aclose()
                await one_offs.aclose()

        asyncio.run(scenario())
    finally:
        claude_turns.use_client(None)


class _GatedServer:
    """Wraps a FakeCodex server so a turn matching `hold_on` pauses until `release` is set."""

    def __init__(
        self,
        inner: codex_app_server.AppServer,
        hold_on: str,
        started: asyncio.Event,
        release: asyncio.Event,
    ) -> None:
        self._inner = inner
        self._hold_on = hold_on
        self._started = started
        self._release = release

    async def send(self, message: dict[str, object]) -> None:
        if message.get("method") == "turn/start" and self._hold_on in str(message.get("params")):
            self._started.set()
            await self._release.wait()
        await self._inner.send(message)

    async def receive(self) -> dict[str, object] | None:
        return await self._inner.receive()

    async def close(self) -> None:
        await self._inner.close()


def test_codex_side_pool_runs_concurrent_auto_reviews_in_parallel(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    codex = codex_program(tmp_path)
    monkeypatch.setattr("atlas.harness.codex_subscription.users_codex", lambda: codex)
    fake = FakeCodex()
    fake.answer("ALLOW SECOND")
    fake.answer("ALLOW FIRST")
    fake.answer("ALLOW THIRD")
    first_started, release_first = asyncio.Event(), asyncio.Event()

    async def start_server(
        argv: list[str], env: dict[str, str], cwd: Path
    ) -> codex_app_server.AppServer:
        inner = await fake.start(argv, env, cwd)
        return _GatedServer(inner, "First action", first_started, release_first)

    codex_app_server.use_server(start_server)
    try:

        async def scenario() -> None:
            one_offs = OneOffTasks()
            pool = SideCallPool(one_offs=one_offs)
            try:
                with closing(connect()) as database:
                    model_keys.choose_subscription(
                        database, "chatgpt", sign_in="program", now=time.time()
                    )
                    transport = pool.transport(
                        None,
                        model=config.language_model().model,
                        profile="dana",
                        database=database,
                        side_slot=False,
                    )
                    req_first = ModelRequest(
                        "Review this call.",
                        [Message("user", "First action")],
                        "low",
                        200,
                        cache_scope="auto_review",
                        runs_own=False,
                    )
                    req_second = ModelRequest(
                        "Review this call.",
                        [Message("user", "Second action")],
                        "low",
                        200,
                        cache_scope="auto_review",
                        runs_own=False,
                    )
                    first_task = asyncio.create_task(transport.reply(req_first))
                    try:
                        await asyncio.wait_for(first_started.wait(), timeout=HANG_GUARD)
                        second_reply = await asyncio.wait_for(
                            transport.reply(req_second), timeout=HANG_GUARD
                        )
                        assert second_reply.text == "ALLOW SECOND"
                        assert not first_task.done()
                        release_first.set()
                        first_reply = await asyncio.wait_for(first_task, timeout=HANG_GUARD)
                        assert first_reply.text == "ALLOW FIRST"
                        assert len(fake.started) == 2
                        third_reply = await asyncio.wait_for(
                            transport.reply(req_second), timeout=HANG_GUARD
                        )
                        assert third_reply.text == "ALLOW THIRD"
                        assert len(fake.started) == 2
                    finally:
                        release_first.set()
                        if not first_task.done():
                            first_task.cancel()
                            with pytest.raises((asyncio.CancelledError, Exception)):
                                await first_task
            finally:
                await pool.aclose()
                await one_offs.aclose()

        asyncio.run(scenario())
    finally:
        codex_app_server.use_server(None)


def test_codex_warm_for_prewarms_title_and_auto_review(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    codex = codex_program(tmp_path)
    monkeypatch.setattr("atlas.harness.codex_subscription.users_codex", lambda: codex)
    fake = FakeCodex()
    codex_app_server.use_server(fake.start)
    try:

        async def scenario() -> None:
            one_offs = OneOffTasks()
            pool = SideCallPool(one_offs=one_offs)
            try:
                with closing(connect()) as database:
                    model_keys.choose_subscription(
                        database, "chatgpt", sign_in="program", now=time.time()
                    )
                    pool.warm_for(database)
                    await asyncio.sleep(0.05)
                    # Both title and auto_review warm servers are booted proactively.
                    assert len(fake.started) == 2
            finally:
                await pool.aclose()
                await one_offs.aclose()

        asyncio.run(scenario())
    finally:
        codex_app_server.use_server(None)


def test_cancelling_acquire_claude_while_awaiting_warmup_propagates_without_spawning(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    claude = claude_program(tmp_path)
    monkeypatch.setattr("atlas.harness.claude_subscription.users_claude", lambda: claude)
    warm_started = asyncio.Event()
    release_warm = asyncio.Event()
    connects = 0

    class _HeldClaudeClient:
        async def __aenter__(self) -> _HeldClaudeClient:
            nonlocal connects
            connects += 1
            if connects == 1:
                warm_started.set()
                await release_warm.wait()
            return self

        async def __aexit__(self, *_exc: object) -> None:
            return None

    def open_held(_options: object) -> _HeldClaudeClient:
        return _HeldClaudeClient()

    def make_options(path: Path) -> Any:
        return path

    monkeypatch.setattr(claude_turns, "open_session", open_held)

    async def scenario() -> None:
        one_offs = OneOffTasks()
        pool = SideCallPool(one_offs=one_offs)
        key = ClaudeSlotKey(
            claude=claude,
            sign_in_key="program",
            model="sonnet",
            effort="low",
            instructions_sha256="h1",
            schema_json=None,
        )
        try:
            pool.schedule_claude_warm(
                key,
                instructions="Review this call.",
                options_factory=cast(Any, make_options),
            )
            await asyncio.wait_for(warm_started.wait(), timeout=HANG_GUARD)

            caller = asyncio.create_task(
                pool.acquire_claude(
                    key,
                    instructions="Review this call.",
                    options_factory=cast(Any, make_options),
                )
            )
            await asyncio.sleep(0.02)
            caller.cancel()
            with pytest.raises(asyncio.CancelledError):
                await asyncio.wait_for(caller, timeout=HANG_GUARD)
            assert connects == 1
        finally:
            release_warm.set()
            await pool.aclose()
            await one_offs.aclose()

    asyncio.run(scenario())
