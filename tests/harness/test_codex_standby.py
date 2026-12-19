"""Unit tests for the warm standby `codex app-server` pool."""

from __future__ import annotations

import asyncio
import tempfile
from datetime import UTC, datetime, timedelta
from pathlib import Path
from typing import Any

from atlas.config import Effort
from atlas.harness import codex_app_server, codex_program, codex_standby, codex_subscription
from atlas.harness.codex_app_server import Connection
from atlas.harness.codex_standby import (
    CodexStandbyKey,
    CodexStandbyPool,
    StandbyCodex,
)
from atlas.harness.warm_chat_sessions import WarmChatPool
from atlas.one_off_tasks import OneOffTasks
from atlas.store.db import connect
from atlas.store.model_keys import SignInFolder
from atlas.store.sessions import JsonObject
from tests.fakes.fake_codex import FakeCodex
from tests.fakes.fake_codex import codex_program as make_fake_codex


class _Clock:
    def __init__(self, start: datetime) -> None:
        self.now = start

    def __call__(self) -> datetime:
        return self.now

    def advance(self, seconds: float) -> None:
        self.now += timedelta(seconds=seconds)


class _FakeServer:
    def __init__(self, incoming: list[JsonObject] | None = None) -> None:
        self.closed = False
        self._incoming = list(incoming or [])

    async def send(self, message: JsonObject) -> None:
        del message

    async def receive(self) -> JsonObject | None:
        return self._incoming.pop(0) if self._incoming else None

    async def close(self) -> None:
        self.closed = True


def _key(
    *,
    model: str | None = None,
    effort: Effort = "high",
    sign_in: SignInFolder = "program",
    codex_home: str = "",
) -> CodexStandbyKey:
    return CodexStandbyKey(
        codex=Path("/usr/bin/codex"),
        sign_in=sign_in,
        model=model,
        effort=effort,
        codex_home=codex_home,
    )


async def _standby_with_pending() -> tuple[StandbyCodex, _FakeServer]:
    server = _FakeServer(
        [
            {"jsonrpc": "2.0", "method": "item/tool/call", "id": "stale-1", "params": {}},
            {"jsonrpc": "2.0", "id": 1, "result": {}},
        ]
    )
    folder = tempfile.TemporaryDirectory(prefix="atlas-test-standby-")
    root = Path(folder.name)
    work = root / "work"
    work.mkdir(exist_ok=True)
    (root / "models.json").write_text("{}", encoding="utf-8")
    connection = Connection(server)
    await connection.request("account/read", {})
    assert connection.has_waiting()
    opened = codex_program.Opened(connection, work, "chatgpt", "pro", "a@b.c", "0.172.0")
    entry = StandbyCodex(
        key=_key(),
        server=server,
        opened=opened,
        disabled={},
        folder=folder,
    )
    return entry, server


def _standby(
    *,
    key: CodexStandbyKey | None = None,
    dirty_work: bool = False,
    missing_models: bool = False,
) -> tuple[StandbyCodex, _FakeServer]:
    server = _FakeServer()
    folder = tempfile.TemporaryDirectory(prefix="atlas-test-standby-")
    root = Path(folder.name)
    work = root / "work"
    work.mkdir(exist_ok=True)
    if dirty_work:
        (work / "leftover.txt").write_text("oops", encoding="utf-8")
    if not missing_models:
        (root / "models.json").write_text("{}", encoding="utf-8")
    connection = Connection(server)
    opened = codex_program.Opened(connection, work, "chatgpt", "pro", "a@b.c", "0.172.0")
    entry = StandbyCodex(
        key=key or _key(),
        server=server,
        opened=opened,
        disabled={"mcp_servers": {"node_repl": {"enabled": False}}},
        folder=folder,
    )
    return entry, server


def test_standby_pool_recycles_takes_and_matches_by_key() -> None:
    async def run() -> None:
        clock = _Clock(datetime(2026, 12, 17, 10, 0, tzinfo=UTC))
        one_offs = OneOffTasks()
        pool = CodexStandbyPool(one_offs=one_offs, clock=clock, idle_ttl_seconds=300.0)
        entry, server = _standby(key=_key(effort="high"))

        assert pool.recycle(entry) is True
        assert pool.active_count() == 1
        assert pool.take(_key(effort="low")) is None
        assert pool.active_count() == 1

        clock.advance(120.0)
        taken = pool.take(_key(effort="high"))
        assert taken is entry
        assert pool.active_count() == 0
        assert not server.closed

        await pool.aclose()
        await one_offs.aclose()
        await codex_standby.close_standby(entry)
        assert server.closed

    asyncio.run(run())


def test_standby_pool_rejects_dirty_work_missing_models_and_pending_messages() -> None:
    async def run() -> None:
        clock = _Clock(datetime(2026, 12, 17, 10, 0, tzinfo=UTC))
        one_offs = OneOffTasks()
        pool = CodexStandbyPool(one_offs=one_offs, clock=clock, idle_ttl_seconds=300.0)

        dirty, s_dirty = _standby(dirty_work=True)
        no_models, s_models = _standby(missing_models=True)
        pending, s_pending = await _standby_with_pending()

        assert pool.recycle(dirty) is False
        assert pool.recycle(no_models) is False
        assert pool.recycle(pending) is False
        assert pool.active_count() == 0

        await pool.aclose()
        await one_offs.aclose()
        assert s_dirty.closed and s_models.closed and s_pending.closed

    asyncio.run(run())


def test_standby_pool_enforces_cap_ttl_sweep_evict_and_aclose() -> None:
    async def run() -> None:
        clock = _Clock(datetime(2026, 12, 17, 10, 0, tzinfo=UTC))
        one_offs = OneOffTasks()
        pool = CodexStandbyPool(
            one_offs=one_offs, clock=clock, idle_ttl_seconds=300.0, max_entries=2
        )

        e1, s1 = _standby(key=_key(effort="low"))
        pool.recycle(e1)
        clock.advance(10.0)
        e2, s2 = _standby(key=_key(effort="medium"))
        pool.recycle(e2)
        clock.advance(10.0)
        e3, s3 = _standby(key=_key(effort="high"))
        pool.recycle(e3)

        assert pool.active_count() == 2
        clock.advance(295.0)
        assert pool.sweep_idle() == 1
        assert pool.active_count() == 1

        pool.evict_all()
        assert pool.active_count() == 0

        await pool.aclose()
        await one_offs.aclose()
        assert s1.closed and s2.closed and s3.closed

    asyncio.run(run())


def test_warm_chat_pool_delegates_standby_lifecycle() -> None:
    async def run() -> None:
        clock = _Clock(datetime(2026, 12, 17, 10, 0, tzinfo=UTC))
        one_offs = OneOffTasks()
        pool = WarmChatPool(one_offs=one_offs, clock=clock, idle_ttl_seconds=300.0)
        entry, server = _standby()

        assert pool.recycle_codex_standby(entry) is True
        assert pool.standby_count() == 1
        clock.advance(301.0)
        assert pool.sweep_idle() == 1
        assert pool.standby_count() == 0

        await pool.aclose()
        await one_offs.aclose()
        assert server.closed

    asyncio.run(run())


def test_standby_warm_for_prewarms_on_chatgpt_and_discards_non_chatgpt(
    isolated_home: Path, tmp_path: Path, monkeypatch: Any
) -> None:
    from atlas import config

    monkeypatch.setenv("PATH", f"{make_fake_codex(tmp_path / 'bin').parent}:/usr/bin:/bin")
    config.save_line("model", "chatgpt-subscription")
    fake = FakeCodex(config_mcp_servers={"node_repl": {"command": "node"}})
    codex_app_server.use_server(fake.start)

    async def run() -> None:
        clock = _Clock(datetime(2026, 12, 17, 10, 0, tzinfo=UTC))
        one_offs = OneOffTasks()
        pool = WarmChatPool(one_offs=one_offs, clock=clock, idle_ttl_seconds=300.0)
        with connect() as db:
            pool.warm_codex_standby(db)
            await asyncio.sleep(0.05)
            assert pool.standby_count() == 1
            assert len(fake.started) == 1
            key = CodexStandbyKey(
                codex=codex_subscription.users_codex() or Path(),
                sign_in="program",
                model=None,
                effort=config.language_model().effort.run,
                codex_home="",
            )
            taken = pool.take_codex_standby(key)
            assert taken is not None
            assert taken.disabled == {"mcp_servers": {"node_repl": {"enabled": False}}}
            await codex_standby.close_standby(taken)

            fake.account = "apiKey"
            pool.warm_codex_standby(db)
            await asyncio.sleep(0.05)
            assert pool.standby_count() == 0
            assert fake.started[-1].closed

        await pool.aclose()
        await one_offs.aclose()

    try:
        asyncio.run(run())
    finally:
        codex_app_server.use_server(None)
