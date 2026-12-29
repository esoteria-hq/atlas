"""The stamps that say which pages changed rest after a slow read, and nothing changed meanwhile is
missed."""

from collections.abc import Callable
from contextlib import closing
from datetime import timedelta
from types import SimpleNamespace
from typing import Any

import pytest

from atlas.api import page_changes
from atlas.store import sessions
from atlas.store.db import connect, transaction
from tests.api.document_records import routine
from tests.api.page_change_cases import app_options as app_options
from tests.api.page_change_cases import named_since, pages_told
from tests.api.rpc import Rpc
from tests.fakes.clock import MovableClock
from tests.waits import until


@pytest.fixture
def fast_looks(monkeypatch: pytest.MonkeyPatch) -> Callable[[int], None]:
    read = page_changes.PageChanges._read  # pyright: ignore[reportPrivateUsage] - count look passes
    completed = 0

    def counted(changes: page_changes.PageChanges, pages: Any) -> Any:
        nonlocal completed
        moved = read(changes, pages)
        if any(page == "cards" for page, _ in pages):
            completed += 1
        return moved

    def wait(more: int) -> None:
        target = completed + more
        until(lambda: completed >= target)

    monkeypatch.setattr(page_changes.PageChanges, "_read", counted)
    monkeypatch.setattr(page_changes, "LOOK_EVERY", 0.05)
    monkeypatch.setattr(page_changes, "CHATS_EVERY", 0.0)
    monkeypatch.setattr(page_changes, "TRAIL_EVERY", 0.0)
    return wait


@pytest.mark.parametrize("ends", ["the rest is over", "a minute passed"])
def test_stamps_slow_to_read_rest_and_then_tell_what_changed_meanwhile(
    ends: str,
    clock: MovableClock,
    monkeypatch: pytest.MonkeyPatch,
    request: pytest.FixtureRequest,
    fast_looks: Callable[[int], None],
) -> None:
    refresh = page_changes.PageStampCache.refresh
    real = page_changes.time
    slow_reads, spent, slept = 0, 0.0, 0.0

    def slow(self: Any, database: Any, version: Any, pages: Any) -> None:
        nonlocal slow_reads, spent
        refresh(self, database, version, pages)
        if "cards" in pages:
            slow_reads += 1
            spent += 1000.0

    timer = SimpleNamespace(
        monotonic=lambda: real.monotonic() + slept, thread_time=lambda: real.thread_time() + spent
    )
    monkeypatch.setattr(page_changes, "time", timer)
    monkeypatch.setattr(page_changes.PageStampCache, "refresh", slow)
    rpc: Rpc = request.getfixturevalue("rpc")
    rpc.event()
    fast_looks(2)
    rpc.received()
    read = slow_reads

    now = clock().timestamp()
    routine("Renewals", clock.now)
    with closing(connect()) as database, transaction(database):
        sessions.create_session(database, "written", source="chat", model="gpt-5.4", now=now)
        sessions.add_message(database, "written", sessions.Message("user", "Hello"), now=now)
    heard = pages_told(rpc)
    told: set[str] = set()
    assert until(lambda: "chats" in told or told.update(heard()))
    fast_looks(3)
    assert slow_reads == read
    assert "routines" not in told | heard()

    if ends == "a minute passed":
        clock.now = clock.now + timedelta(seconds=page_changes.STILL_EVERY)
    else:
        slept = 1001.0 * page_changes.RESTING
    assert until(named_since(rpc, "routines"))
