"""Source observer loop resilience: dedup positions stay UNTIL_WOKEN and crashes never orphan."""

import asyncio
import sqlite3
from datetime import UTC, datetime
from types import SimpleNamespace
from typing import Any, cast

import pytest

from atlas.api import google_observers, source_observers
from atlas.connections.reach import Using
from atlas.store import connections, source_positions
from tests.waits import HANG_GUARD


def test_dedup_item_versions_do_not_pin_source_observer_wait_to_half_a_second(
    database_in_memory: sqlite3.Connection,
) -> None:
    now = 1_800_000_000.0
    conn_id = connections.save_connection(
        database_in_memory,
        provider="google",
        address="user@acme.com",
        name="User",
        scopes=("https://www.googleapis.com/auth/gmail.readonly",),
        now=now,
    ).id
    source_positions.save(
        database_in_memory, conn_id, "mail", "100", None, now, again_at=now + 180.0
    )
    google_observers._keep_versions(  # pyright: ignore[reportPrivateUsage] - exercises version row writer directly
        database_in_memory,
        conn_id,
        ["google:untold:calendar:primary:item:ev-1"],
        "1:hash",
        now - 300.0,
    )

    saved = source_positions.find(
        database_in_memory, conn_id, "google:untold:calendar:primary:item:ev-1"
    )
    assert saved is not None
    assert saved.next_at == source_positions.UNTIL_WOKEN
    wait = source_observers._next_produce_wait(  # pyright: ignore[reportPrivateUsage] - checks idle wait calculation
        database_in_memory, now
    )
    assert wait > source_observers.LOOK_EVERY


@pytest.mark.anyio
async def test_a_crashing_promise_observer_does_not_orphan_account_observation(
    database_in_memory: sqlite3.Connection,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setattr(source_observers, "LOOK_EVERY", 0.01)

    def one_connection(_db: sqlite3.Connection) -> list[Any]:
        return [SimpleNamespace(id="conn-1")]

    monkeypatch.setattr(connections, "list_connections", one_connection)

    async def crashing_promises(_using: Using) -> None:
        raise RuntimeError("broken promise")

    in_flight = 0
    max_in_flight = 0
    finished = 0
    second_done = asyncio.Event()

    async def slow_observe(*_args: Any, **_kwargs: Any) -> None:
        nonlocal in_flight, max_in_flight, finished
        in_flight += 1
        max_in_flight = max(max_in_flight, in_flight)
        try:
            await asyncio.sleep(0.05)
        finally:
            in_flight -= 1
            finished += 1
            if finished >= 2:
                second_done.set()

    monkeypatch.setattr(source_observers, "receive_promises", crashing_promises)
    monkeypatch.setattr(source_observers, "_observe_account", slow_observe)

    using = cast(
        Using,
        SimpleNamespace(database=database_in_memory, clock=lambda: datetime.now(UTC)),
    )
    runner = asyncio.create_task(
        source_observers._produce(using, None)  # pyright: ignore[reportPrivateUsage] - drives producer loop directly
    )
    try:
        await asyncio.wait_for(second_done.wait(), timeout=HANG_GUARD)
    finally:
        runner.cancel()
        await asyncio.gather(runner, return_exceptions=True)

    assert max_in_flight == 1
