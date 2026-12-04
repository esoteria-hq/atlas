"""The engine's looks at what each page shows: a long look never holds the engine, a client
hears which pages to follow once the engine has looked at them, an engine whose looks can't
open the database still starts, and every page read from the database alone reads on a busy
profile."""

import threading
import time
from collections.abc import Callable
from contextlib import closing
from datetime import timedelta
from typing import Any

import pytest
from fastapi.testclient import TestClient

from atlas.api import executions, page_changes
from atlas.store.db import connect
from tests.api import heavy_profile as seed
from tests.api.page_change_cases import (
    FROM_THE_DATABASE,
    all_named,
    cards_in_every_state,
    pages_told,
    turns_through_a_look,
)
from tests.api.page_change_cases import app_options as app_options
from tests.api.page_change_cases import looks_cant_open as looks_cant_open
from tests.api.page_change_cases import looks_often as looks_often
from tests.api.page_change_cases import slow_first_look as slow_first_look
from tests.api.rpc import Rpc
from tests.fakes.clock import MovableClock
from tests.waits import quiet_for, until


def test_a_long_look_never_holds_the_engine(
    rpc: Rpc, client: TestClient, monkeypatch: pytest.MonkeyPatch
) -> None:
    # Reading the cards working for a second and a half each look, as a busy profile's took three
    # seconds before their names were read from the Rolodex's index.
    reading = executions.cards_listed
    looks: list[tuple[float, float]] = []

    def slowly(*asked: Any) -> object:
        began = time.perf_counter()
        while time.perf_counter() < began + 1.5:
            pass
        looks.append((began, time.perf_counter()))
        return reading(*asked)

    monkeypatch.setattr(executions, "cards_listed", slowly)
    # Read every look, though nothing changes.
    monkeypatch.setattr(page_changes, "STILL_EVERY", 0.0)
    rpc.event()

    turns = client.portal.call(turns_through_a_look, looks)  # pyright: ignore[reportOptionalMemberAccess] - the client is open

    # Chat replies, sockets and every request wait while the loop is held. Read on the loop, a
    # look holds it the whole 1.5 s and it comes back not once while the look is open.
    watched = [(began, ended) for began, ended in looks if began > turns[0]]
    assert all(any(began < turn < ended for turn in turns) for began, ended in watched)


@pytest.fixture
def card_looks(monkeypatch: pytest.MonkeyPatch) -> Callable[[int], None]:
    """Wait for completed looks at the cards page, including looks that reuse its last read."""
    read = page_changes.PageChanges._read  # pyright: ignore[reportPrivateUsage] - observe reused reads too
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
    return wait


def _settled(looks: Callable[[int], None], reads: list[float]) -> int | None:
    """How many reads there were, once two looks have reused the previous read."""
    read = len(reads)
    looks(2)
    return read if len(reads) == read else None


def test_a_page_is_read_again_only_once_the_database_changed_or_a_minute_passed(
    clock: MovableClock,
    monkeypatch: pytest.MonkeyPatch,
    request: pytest.FixtureRequest,
    card_looks: Callable[[int], None],
) -> None:
    # Reading a busy profile's cards took about 430 ms. Read every second while a desktop was
    # connected, they held the engine at 50-100% CPU, and its calls to Google missed their
    # deadlines (ESO-601).
    reading = executions.cards_listed
    reads: list[float] = []

    def counted(*asked: Any) -> object:
        reads.append(time.monotonic())
        return reading(*asked)

    monkeypatch.setattr(executions, "cards_listed", counted)
    rpc: Rpc = request.getfixturevalue("rpc")
    rpc.event()
    assert until(lambda: reads)
    read = len(reads)

    # Several passes come and go with nothing changed: the cards aren't read again.
    card_looks(3)
    assert len(reads) == read

    with closing(connect()) as database:
        seed.waiting_cards(database, now=clock().timestamp(), count=1)
    assert until(lambda: len(reads) > read)
    # The engine settles what the new card brought; then the cards rest again.
    read = until(lambda: _settled(card_looks, reads))

    # What the time of day changes (a card fading at its day's end) is told within a minute.
    clock.now = clock.now + timedelta(seconds=page_changes.STILL_EVERY)
    assert until(lambda: len(reads) > read)


def test_a_page_slow_to_read_rests_before_its_next_read_however_often_the_database_changes(
    clock: MovableClock,
    monkeypatch: pytest.MonkeyPatch,
    request: pytest.FixtureRequest,
    card_looks: Callable[[int], None],
) -> None:
    reading = executions.cards_listed
    reads: list[float] = []

    def slow(*asked: Any) -> object:
        # Each read takes a second on the engine's clock.
        clock.now = clock.now + timedelta(seconds=1)
        reads.append(time.monotonic())
        return reading(*asked)

    monkeypatch.setattr(executions, "cards_listed", slow)
    rpc: Rpc = request.getfixturevalue("rpc")
    rpc.event()
    assert until(lambda: reads)
    read = len(reads)

    with closing(connect()) as database:
        seed.waiting_cards(database, now=clock().timestamp(), count=1)
    card_looks(2)
    assert len(reads) == read

    clock.now = clock.now + timedelta(seconds=page_changes.RESTING)
    assert until(lambda: len(reads) > read)


def test_a_client_hears_which_pages_to_follow_once_the_engine_has_looked_at_them(
    slow_first_look: list[float], rpc: Rpc
) -> None:
    # A client that read a page before the engine's first look at it would miss a change made
    # between its read and that look, which is where the look starts.
    first = rpc.event()
    heard = time.monotonic()

    assert first["type"] == "pages.changed"
    assert slow_first_look
    assert slow_first_look[0] <= heard


def test_an_engine_whose_looks_cant_open_the_database_starts_and_names_each_page_once_they_can(
    looks_cant_open: threading.Event, rpc: Rpc, looks_often: None
) -> None:
    assert rpc.event()["type"] == "pages.changed"
    assert quiet_for(1.5, pages_told(rpc))

    looks_cant_open.set()

    # A client may have read any of them meanwhile.
    assert until(all_named(rpc, FROM_THE_DATABASE))


def test_every_page_read_from_the_database_alone_reads_on_a_busy_profile(
    rpc: Rpc, clock: MovableClock, looks_often: None, caplog: pytest.LogCaptureFixture
) -> None:
    # Each is read through a connection that can't write (`PRAGMA query_only`): a read that
    # writes fails there every look, and its page is never named again.
    rpc.event()
    now = clock().timestamp()
    with closing(connect()) as database:
        cards_in_every_state(database, now)
        seed.waiting_cards(database, now=now, count=5)
        seed.decided_year(database, now=now, per_day=1)
        seed.results_today(database, now=time.time() - 60, count=5)
        seed.documents_year(database, now=now)
        seed.routines_year(database, now=now, count=2)
    seed.rolodex(people=30, companies=5)

    assert until(all_named(rpc, FROM_THE_DATABASE))
    assert not [r for r in caplog.records if r.name == page_changes.__name__]
