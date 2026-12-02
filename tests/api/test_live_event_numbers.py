"""A session's events keep their numbers across engine processes: a client that saw every event
carries on after a restart, and one that may have missed some is told to reload."""

import asyncio
import sqlite3
from contextlib import closing
from dataclasses import replace

import pytest

from atlas import paths
from atlas.api import live_sessions
from atlas.api.contracts.rpc import EventParams
from atlas.api.contracts.stored_sessions import SessionTitlePayload
from atlas.api.live_sessions import LiveSessions
from atlas.store import event_numbers
from atlas.store.db import connect
from atlas.store.event_numbers import StoredEventNumbers


def test_an_engine_that_stopped_without_closing_never_gives_a_number_twice() -> None:
    with closing(connect()) as database:
        crashed = LiveSessions(numbers=StoredEventNumbers(database)).open("acme")
        for title in ("Acme", "Acme renewal", "Acme renews in March"):
            crashed.publish(SessionTitlePayload(title=title))

        session = LiveSessions(numbers=StoredEventNumbers(database)).open("acme")
        session.publish(SessionTitlePayload(title="Acme renews in April"))

    assert session.epoch == crashed.epoch
    assert session.latest_seq > 4
    assert session.events_since(3) is None
    assert session.events_since(2) is None


def test_an_engine_that_closed_numbers_on_from_its_last_event() -> None:
    with closing(connect()) as database:
        closed = LiveSessions(numbers=StoredEventNumbers(database))
        closed.open("acme").publish(SessionTitlePayload(title="Acme"))
        closed.open("acme").publish(SessionTitlePayload(title="Acme renewal"))
        asyncio.run(closed.aclose())

        session = LiveSessions(numbers=StoredEventNumbers(database)).open("acme")
        session.publish(SessionTitlePayload(title="Acme renews in March"))

    assert session.latest_seq == 3
    assert [event.seq for event in session.events_since(2) or []] == [3]
    assert session.events_since(1) is None


def test_a_session_forgotten_starts_a_new_numbering() -> None:
    with closing(connect()) as database:
        sessions = LiveSessions(numbers=StoredEventNumbers(database))
        before = sessions.open("acme")
        before.publish(SessionTitlePayload(title="Acme"))
        sessions.forget("acme")
        asyncio.run(sessions.aclose())

        after = LiveSessions(numbers=StoredEventNumbers(database)).open("acme")

    assert after.epoch != before.epoch
    assert after.latest_seq == 0


TITLES = [f"Acme call {number}" for number in range(1, 8)]


def _titles(events: list[EventParams] | None) -> list[tuple[int, str]]:
    return [(event.seq, str(event.payload["title"])) for event in events or []]


def test_a_database_held_by_another_process_delays_events_in_order_and_never_raises(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """Reserving numbers writes to the profile's database, which another process (the worker, a
    deploy's copy) may hold past the wait: publishing in the middle of a run never raises for it.
    Events go out on the numbers already reserved, then wait, in order, until more can be."""
    monkeypatch.setattr(event_numbers, "RESERVED_AHEAD", 4)
    monkeypatch.setattr(live_sessions, "RESERVE_AGAIN_AFTER", 0.05)

    async def run() -> tuple[list[tuple[int, str]], list[tuple[int, str]], int]:
        with closing(connect()) as database:
            database.execute("PRAGMA busy_timeout=20")
            session = LiveSessions(numbers=StoredEventNumbers(database)).open("acme")
            session.publish(SessionTitlePayload(title=TITLES[0]))
            with closing(sqlite3.connect(paths.database(), isolation_level=None)) as other:
                other.execute("BEGIN IMMEDIATE")
                for title in TITLES[1:6]:
                    session.publish(SessionTitlePayload(title=title))
                while_held = _titles(session.events_since(0))
                other.execute("ROLLBACK")
            await asyncio.sleep(0.3)
            session.publish(SessionTitlePayload(title=TITLES[6]))
            after = _titles(session.events_since(0))
            restarted = LiveSessions(numbers=StoredEventNumbers(database)).open("acme")
            return while_held, after, restarted.latest_seq

    while_held, after, restarted_from = asyncio.run(run())

    assert while_held == list(enumerate(TITLES[:4], start=1))
    assert after == list(enumerate(TITLES, start=1))
    assert restarted_from >= 7  # a crash now never numbers back over what went out


def test_closing_a_dropped_sessions_numbering_while_the_database_is_held_never_raises() -> None:
    """A publish past the replay buffers' bytes drops an idle session, which writes where its
    numbering stopped; a database held past the wait leaves the reservation instead."""
    with closing(connect()) as database:
        database.execute("PRAGMA busy_timeout=20")
        sessions = LiveSessions(numbers=StoredEventNumbers(database))
        sessions.open("acme").publish(SessionTitlePayload(title="Acme"))
        globex = sessions.open("globex")
        globex.publish(SessionTitlePayload(title="Globex"))
        held = sessions.open("acme").buffered_bytes + globex.buffered_bytes
        sessions.buffers = replace(sessions.buffers, replay_total_bytes=held)
        with closing(sqlite3.connect(paths.database(), isolation_level=None)) as other:
            other.execute("BEGIN IMMEDIATE")
            globex.publish(SessionTitlePayload(title="Globex renewal"))  # drops Acme's
            other.execute("ROLLBACK")

        reopened = LiveSessions(numbers=StoredEventNumbers(database)).open("acme")

    assert sessions.get("acme") is None
    assert reopened.latest_seq >= 1
