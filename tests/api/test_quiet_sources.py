"""Google's notices can be late or lost, so a Gmail or Calendar reader Google is set up to tell
Atlas about is read anyway after a quiet quarter hour, and one Atlas hasn't read for an hour is
logged once as an ERROR and counted for the alarm until a read succeeds again."""

import logging
import sqlite3
from contextlib import closing
from datetime import timedelta
from typing import Any

import pytest
from fastapi.testclient import TestClient

from atlas import paths
from atlas.api import quiet_sources
from atlas.api.google_observers import position_key
from atlas.integrations import google_event_bindings as google
from atlas.store import connections, source_positions, source_wakes, unread_sources
from atlas.store.db import connect
from tests.api.loop_passes import Passes, notifications_of
from tests.api.rpc import Rpc
from tests.api.test_google_events import gmail_door
from tests.api.test_stuck_connections import stuck
from tests.fakes.clock import MovableClock
from tests.fakes.fake_google import FakeGoogle
from tests.fakes.fake_openai import FakeOpenAI
from tests.waits import until

T0 = 1_800_000_000.0
MAILBOX = "rep@acme.com"  # allow-word: rep - the mailbox `gmail_door` signs in
CALENDAR = position_key("b" * 32, "primary")


def _account(database: sqlite3.Connection, *, push: bool = True) -> connections.Connection:
    account = connections.save_connection(
        database, provider="google", address="user@acme.com", name="", scopes=(), now=T0
    )
    door = "https://atlas.example.com/events/google/"
    if push:
        # A Gmail binding is always pushed; without push, Gmail has none (a run on a Mac).
        google.save(
            "a" * 32,
            google.Binding(
                account.id,
                "gmail",
                ("user@acme.com",),
                1,
                door + "a" * 32,
                "projects/p/topics/t",
                "push@p.iam.gserviceaccount.com",
            ),
        )
    google.save(
        "b" * 32,
        google.Binding(account.id, "calendar", ("primary",), 1, door + "b" * 32 if push else None),
    )
    for key in ("mail", CALENDAR):
        _read(database, account, key, T0)
    return account


def _read(
    database: sqlite3.Connection, account: connections.Connection, key: str, at: float
) -> None:
    """A good read of `key` at `at`, resting until Google tells Atlas of the next change."""
    source_positions.save(
        database, account.id, key, "marker", None, at, again_at=source_positions.UNTIL_WOKEN
    )


def _due(database: sqlite3.Connection, account: connections.Connection) -> list[str]:
    return [key for key in ("mail", CALENDAR) if source_wakes.due(database, account.id, key)]


def test_a_quiet_gmail_and_calendar_are_read_anyway_after_a_quarter_hour() -> None:
    database = connect()
    account = _account(database)

    quiet_sources.wake_quiet(database, account, T0 + quiet_sources.READ_ANYWAY_AFTER - 1)
    assert _due(database, account) == []

    quiet_sources.wake_quiet(database, account, T0 + quiet_sources.READ_ANYWAY_AFTER)
    assert _due(database, account) == ["mail", CALENDAR]
    mail = source_positions.find(database, account.id, "mail")
    assert mail is not None and mail.next_at <= T0 + quiet_sources.READ_ANYWAY_AFTER


def test_waking_twice_before_the_read_wakes_once() -> None:
    database = connect()
    account = _account(database)
    later = T0 + quiet_sources.READ_ANYWAY_AFTER

    quiet_sources.wake_quiet(database, account, later)
    quiet_sources.wake_quiet(database, account, later + 5)

    assert source_wakes.read(database, account.id, "mail") == 1


def test_a_reader_notices_keep_reading_is_not_read_again() -> None:
    database = connect()
    account = _account(database)
    _read(database, account, "mail", T0 + 600)
    _read(database, account, CALENDAR, T0 + 600)

    quiet_sources.wake_quiet(database, account, T0 + quiet_sources.READ_ANYWAY_AFTER)

    assert _due(database, account) == []


def test_a_reader_already_due_or_backing_off_is_left_to_its_own_retry() -> None:
    database = connect()
    account = _account(database)
    source_wakes.wake(database, account.id, "mail", T0 + 10)
    source_positions.problem(database, account.id, CALENDAR, "Google answered 500.", T0 + 10)

    quiet_sources.wake_quiet(database, account, T0 + quiet_sources.READ_ANYWAY_AFTER)

    assert source_wakes.read(database, account.id, "mail") == 1
    assert not source_wakes.due(database, account.id, CALENDAR)


def test_nothing_set_up_to_tell_atlas_is_never_read_on_a_timer() -> None:
    database = connect()
    account = _account(database, push=False)

    quiet_sources.wake_quiet(database, account, T0 + 86400)

    assert _due(database, account) == []


def test_an_hour_unread_logs_one_error_until_a_read_succeeds_again(
    caplog: pytest.LogCaptureFixture,
) -> None:
    database = connect()
    account = _account(database)
    source_positions.problem(
        database, account.id, "mail", "This source did not answer; Atlas will retry.", T0 + 900
    )

    def errors() -> list[str]:
        return [
            r.getMessage()
            for r in caplog.records
            if r.levelno == logging.ERROR and r.name == quiet_sources.__name__
        ]

    with caplog.at_level(logging.ERROR, logger=quiet_sources.__name__):
        quiet_sources.check_unread(database, account, T0 + quiet_sources.UNREAD_AFTER - 1)
        assert errors() == []
        assert unread_sources.count(database) == 0

        quiet_sources.check_unread(database, account, T0 + quiet_sources.UNREAD_AFTER)
        quiet_sources.check_unread(database, account, T0 + quiet_sources.UNREAD_AFTER + 60)
        calendar, gmail = sorted(errors())
        assert account.in_logs in gmail and account.in_logs in calendar
        assert gmail.startswith("Gmail") and "This source did not answer" in gmail
        assert unread_sources.count(database) == 2
        assert unread_sources.products(database, account.id) == {"Gmail", "Calendar"}

        _read(database, account, "mail", T0 + 4000)
        quiet_sources.check_unread(database, account, T0 + 4000)
        assert unread_sources.products(database, account.id) == {"Calendar"}
        assert len(errors()) == 2

        quiet_sources.check_unread(database, account, T0 + 4000 + quiet_sources.UNREAD_AFTER)
        assert len(errors()) == 3
        assert unread_sources.products(database, account.id) == {"Gmail", "Calendar"}


def test_a_reader_never_set_up_to_tell_atlas_is_never_counted_unread() -> None:
    database = connect()
    account = _account(database, push=False)

    quiet_sources.check_unread(database, account, T0 + 86400)

    assert unread_sources.count(database) == 0


def test_an_unread_reader_no_longer_set_up_ends_its_episode() -> None:
    database = connect()
    account = _account(database)
    quiet_sources.check_unread(database, account, T0 + quiet_sources.UNREAD_AFTER)
    assert unread_sources.products(database, account.id) == {"Gmail", "Calendar"}

    # The user's calendars changed: the one unread is no longer read at all.
    door = "https://atlas.example.com/events/google/"
    google.save("b" * 32, google.Binding(account.id, "calendar", ("work",), 1, door + "b" * 32))
    quiet_sources.check_unread(database, account, T0 + quiet_sources.UNREAD_AFTER + 60)
    assert unread_sources.products(database, account.id) == {"Gmail"}

    (paths.credentials_dir() / f"google-event-{'a' * 32}.json").unlink()
    quiet_sources.check_unread(database, account, T0 + quiet_sources.UNREAD_AFTER + 120)
    assert unread_sources.count(database) == 0


def test_many_calendars_unread_are_one_error_and_count_once(
    caplog: pytest.LogCaptureFixture,
) -> None:
    database = connect()
    account = _account(database)
    calendars = ("primary", "team", "holidays")
    door = "https://atlas.example.com/events/google/"
    google.save("b" * 32, google.Binding(account.id, "calendar", calendars, 1, door + "b" * 32))
    for each in calendars:
        _read(database, account, position_key("b" * 32, each), T0)

    with caplog.at_level(logging.ERROR, logger=quiet_sources.__name__):
        quiet_sources.check_unread(database, account, T0 + quiet_sources.UNREAD_AFTER)
        _read(database, account, position_key("b" * 32, "team"), T0 + 3700)
        quiet_sources.check_unread(database, account, T0 + 3700)
        quiet_sources.check_unread(database, account, T0 + 3700 + quiet_sources.UNREAD_AFTER)

    errors = [r.getMessage() for r in caplog.records if r.levelno == logging.ERROR]
    assert sorted(e.split()[0] for e in errors) == ["Calendar", "Gmail"]
    assert unread_sources.count(database) == 2


def test_try_again_wakes_every_unread_reader() -> None:
    database = connect()
    account = _account(database)
    quiet_sources.check_unread(database, account, T0 + quiet_sources.UNREAD_AFTER)
    assert _due(database, account) == []

    quiet_sources.read_now(database, account.id, T0 + quiet_sources.UNREAD_AFTER + 1)

    assert _due(database, account) == ["mail", CALENDAR]


@pytest.fixture
def app_options() -> dict[str, Any]:
    return {"observe_sources": True}


def _resting(account: str) -> bool:
    """Whether the account's mail was read and waits for the next notice."""
    with closing(connect()) as database:
        position = source_positions.find(database, account, "mail")
        return bool(
            position
            and position.next_at == source_positions.UNTIL_WOKEN
            and not source_wakes.due(database, account, "mail")
        )


def _gmail_account(
    rpc: Rpc, browser: TestClient, google: FakeGoogle, model: FakeOpenAI, clock: MovableClock
) -> str:
    gmail_door(rpc, browser, google, model, clock)
    account: str = rpc.call("connection.list")["connections"][0]["id"]
    until(lambda: google.history_reads(MAILBOX) and _resting(account))
    return account


def test_a_gmail_account_google_stopped_telling_atlas_about_is_read_anyway(
    rpc: Rpc,
    browser: TestClient,
    fake_google: FakeGoogle,
    fake_openai: FakeOpenAI,
    clock: MovableClock,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    _gmail_account(rpc, browser, fake_google, fake_openai, clock)
    looks = Passes(monkeypatch, "atlas.api.source_observers.receive_promises")
    looks.wait()
    read = len(fake_google.history_reads(MAILBOX))

    clock.now += timedelta(seconds=quiet_sources.READ_ANYWAY_AFTER - 60)
    looks.wait()
    assert len(fake_google.history_reads(MAILBOX)) == read

    clock.now += timedelta(seconds=60)
    until(lambda: len(fake_google.history_reads(MAILBOX)) == read + 1)
    looks.wait()
    assert len(fake_google.history_reads(MAILBOX)) == read + 1


def test_an_hour_without_reading_gmail_is_one_stuck_card_until_a_read_succeeds(
    rpc: Rpc,
    browser: TestClient,
    fake_google: FakeGoogle,
    fake_openai: FakeOpenAI,
    clock: MovableClock,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    _gmail_account(rpc, browser, fake_google, fake_openai, clock)
    looks = Passes(monkeypatch, "atlas.api.source_observers.receive_promises")
    fake_google.refuse_gmail(MAILBOX, 500)

    clock.now += timedelta(seconds=quiet_sources.UNREAD_AFTER - 120)
    looks.wait()
    assert stuck(rpc) == []

    clock.now += timedelta(seconds=180)
    [card] = until(lambda: stuck(rpc))
    assert card["title"] == "Atlas stopped watching Gmail"
    assert card["stuck_need"] == (
        "Press Try again so Atlas reads Gmail now: it hasn't managed to for over an hour."
    )
    assert card["stuck_reason"].startswith(f"{MAILBOX}: Atlas hasn't read Gmail for over an hour")
    assert card["stuck_reason"].endswith("Atlas keeps trying; Try again reads it now.")
    gmail = next(h for h in rpc.call("source.list")["connections"] if h["product"] == "Gmail")
    assert gmail["state"] == "interrupted"
    assert notifications_of(card["id"]) == 1
    looks.wait()
    assert [c["id"] for c in stuck(rpc)] == [card["id"]]

    fake_google.heal_gmail(MAILBOX)
    clock.now += timedelta(seconds=61)
    until(lambda: not stuck(rpc))


def _unread() -> int:
    with closing(connect()) as database:
        return unread_sources.count(database)


def test_an_account_atlas_isnt_meant_to_read_is_never_counted_unread(
    rpc: Rpc,
    browser: TestClient,
    fake_google: FakeGoogle,
    fake_openai: FakeOpenAI,
    clock: MovableClock,
) -> None:
    account = _gmail_account(rpc, browser, fake_google, fake_openai, clock)
    fake_google.refuse_gmail(MAILBOX, 500)
    clock.now += timedelta(seconds=quiet_sources.UNREAD_AFTER + 60)
    until(lambda: _unread() == 1)

    # Proactivity off: nothing is meant to read it, so nothing is unread.
    settings = paths.config_file().read_text() if paths.config_file().exists() else ""
    paths.config_file().write_text(settings + "proactivity:\n  enabled: false\n")
    until(lambda: _unread() == 0)
    until(lambda: not stuck(rpc))

    paths.config_file().write_text(settings)
    until(lambda: _unread() == 1)

    # An account that needs reconnecting has its own card; its readers aren't unread.
    with closing(connect()) as database:
        found = connections.find_connection(database, account)
        assert found is not None
        connections.mark_needs_reconnect(database, found, "Google refused it.")
    until(lambda: _unread() == 0)
