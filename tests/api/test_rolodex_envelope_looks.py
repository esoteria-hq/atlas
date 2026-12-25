"""What the envelope reader keeps across connecting again and long gaps."""

from contextlib import closing
from datetime import UTC, datetime, timedelta
from typing import Any

import pytest
from fastapi.testclient import TestClient

from atlas.store.db import connect
from tests.api.google_accounts import connect_google
from tests.api.loop_passes import envelope_passes
from tests.api.rolodex_readings import looked_at_least, mail_from_priya, quiet, wait_until
from tests.api.rpc import Rpc
from tests.fakes.clock import MovableClock
from tests.fakes.fake_google import FakeGoogle
from tests.fakes.fake_openai import FakeOpenAI
from tests.fakes.google_calendar import Event
from tests.fakes.google_data import Mail

NOW = datetime(2026, 10, 9, 3, 0, tzinfo=UTC)


@pytest.fixture
def clock() -> MovableClock:
    return MovableClock(NOW)


def rows(query: str) -> list[tuple[Any, ...]]:
    with closing(connect()) as database:
        return database.execute(query).fetchall()


def read_back() -> bool:
    return len(rows("SELECT 1 FROM rolodex_envelope_reads WHERE back_done = 1")) == 2


@pytest.fixture
def app_options() -> dict[str, Any]:
    return {"run_briefs": False, "own_work": {"rolodex_envelopes"}}


def test_connecting_again_before_the_read_back_ends_still_reads_the_older_mail(
    rpc: Rpc,
    browser: TestClient,
    fake_google: FakeGoogle,
    clock: MovableClock,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    start = datetime(2026, 10, 8, 0, 0, tzinfo=UTC)
    fake_google.mailbox("dana@example.com").add(
        *(
            Mail(
                f"t-{n}",
                sender=f"Person {n} <person{n}@company{n}.com>",
                to="dana@example.com",
                subject=f"Hello {n}",
                received=int((start - timedelta(days=n)).timestamp() * 1000),
            )
            for n in range(150)
        )
    )
    passes = envelope_passes(monkeypatch)
    connect_google(rpc, browser, fake_google, "dana@example.com")
    # Gmail's quota (200 a minute) holds the next page for 30 seconds.
    wait_until(lambda: rows("SELECT count(*) FROM rolodex_items") == [(100,)])

    clock.now += timedelta(seconds=1)
    connect_google(rpc, browser, fake_google, "dana@example.com")
    assert rows(MAIL_READ_BACK) == [(0,)]

    clock.now += timedelta(minutes=1)
    passes.wait()
    clock.now += timedelta(minutes=1)
    wait_until(lambda: rows(MAIL_READ_BACK) == [(1,)])
    assert rows("SELECT count(*) FROM rolodex_items WHERE kind = 'email'") == [(150,)]


MAIL_READ_BACK = "SELECT back_done FROM rolodex_envelope_reads WHERE part = 'mail'"


def test_a_meeting_held_while_nothing_looked_for_ten_days_is_kept(
    rpc: Rpc, browser: TestClient, fake_google: FakeGoogle, clock: MovableClock
) -> None:
    connect_google(rpc, browser, fake_google, "dana@example.com")
    wait_until(read_back)
    held = datetime(2026, 10, 11, 15, 0, tzinfo=UTC)
    guests = [("priya@northwind.com", "accepted"), ("dana@example.com", "accepted")]
    fake_google.calendar("dana@example.com").add(
        Event("demo", "Demo with Priya", held, held + timedelta(hours=1), attendees=guests)
    )

    later = datetime(2026, 10, 19, 3, 0, tzinfo=UTC)
    clock.now = later

    wait_until(lambda: looked_at_least(later))
    assert rows("SELECT item_id FROM rolodex_items WHERE kind = 'meeting'") == [("demo",)]


def test_a_look_with_nothing_new_reads_no_old_mail_again(
    rpc: Rpc, browser: TestClient, fake_google: FakeGoogle, clock: MovableClock
) -> None:
    mail_from_priya(fake_google, NOW - timedelta(days=40))
    fake_google.mailbox("dana@example.com").add(
        *(
            Mail(
                f"t-news-{n}",
                sender="Shop <news@shop.com>",
                to="dana@example.com",
                subject=f"Sale {n}",
                headers={"List-Unsubscribe": "<mailto:out@shop.com>"},
                received=int((NOW - timedelta(days=30, hours=-n)).timestamp() * 1000),
            )
            for n in range(60)
        )
    )
    connect_google(rpc, browser, fake_google, "dana@example.com")
    wait_until(read_back)
    before = len(fake_google.gmail_reads("dana@example.com"))

    looked = NOW + timedelta(minutes=16)
    clock.now = looked
    wait_until(
        lambda: (
            rows("SELECT looked_at FROM rolodex_envelope_reads WHERE part = 'mail'")[0][0]
            >= looked.timestamp()
        )
    )

    assert len(fake_google.gmail_reads("dana@example.com")) - before < 10


def test_the_guests_of_a_meeting_the_user_declined_are_no_one_to_read(
    rpc: Rpc,
    browser: TestClient,
    fake_google: FakeGoogle,
    fake_openai: FakeOpenAI,
) -> None:
    fake_google.calendar("dana@example.com").add(
        Event(
            "webinar",
            "Growth webinar",
            datetime(2026, 9, 15, 15, 0, tzinfo=UTC),
            datetime(2026, 9, 15, 16, 0, tzinfo=UTC),
            organizer="host@webinars.io",
            attendees=[
                ("host@webinars.io", "accepted"),
                ("dana@example.com", "declined"),
                ("stranger.example@gmail.com", "accepted"),
            ],
        )
    )
    connect_google(rpc, browser, fake_google, "dana@example.com")
    wait_until(read_back)
    quiet()

    assert rows("SELECT address FROM rolodex_to_read") == []
    assert rows("SELECT item_id FROM rolodex_items") == []


def test_a_guest_the_calendar_names_is_kept_by_name(
    rpc: Rpc, browser: TestClient, fake_google: FakeGoogle
) -> None:
    fake_google.calendar("dana@example.com").add(
        Event(
            "review",
            "Northwind pilot review",
            datetime(2026, 10, 7, 15, 0, tzinfo=UTC),
            datetime(2026, 10, 7, 16, 0, tzinfo=UTC),
            attendees=[
                ("Rahul Mehta <rahul@northwind.com>", "accepted"),
                ("dana@example.com", "accepted"),
            ],
        )
    )
    connect_google(rpc, browser, fake_google, "dana@example.com")
    wait_until(read_back)

    assert rows("SELECT address, name FROM rolodex_item_people") == [
        ("rahul@northwind.com", "Rahul Mehta")
    ]


@pytest.mark.anyio
async def test_an_unexpected_envelope_read_error_backs_off_instead_of_hammering(
    database_in_memory: Any,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    from types import SimpleNamespace
    from typing import cast

    from atlas.api import rolodex_envelopes
    from atlas.connections import calendar_reading, mail_reading
    from atlas.connections.reach import Using
    from atlas.store import connections

    now = NOW.timestamp()
    account = connections.save_connection(
        database_in_memory,
        provider="google",
        address="dana@example.com",
        name="Dana",
        scopes=("https://www.googleapis.com/auth/gmail.readonly",),
        now=now,
    )
    reach = SimpleNamespace(connection=account)

    def one_reach(_using: Using) -> list[Any]:
        return [reach]

    def always_readable(_reach: Any) -> bool:
        return True

    monkeypatch.setattr(rolodex_envelopes, "reachable", one_reach)
    monkeypatch.setattr(mail_reading, "readable", always_readable)
    monkeypatch.setattr(calendar_reading, "readable", always_readable)

    mail_calls = 0
    calendar_calls = 0

    async def own_addresses(_self: Any, _reach: Any, _now: float) -> set[str]:
        return {"dana@example.com"}

    async def broken_mail(_self: Any, *_args: Any) -> int:
        nonlocal mail_calls
        mail_calls += 1
        raise ValueError("unexpected empty body")

    async def working_calendar(_self: Any, *_args: Any) -> None:
        nonlocal calendar_calls
        calendar_calls += 1

    monkeypatch.setattr(rolodex_envelopes.EnvelopeReader, "_own_addresses", own_addresses)
    monkeypatch.setattr(rolodex_envelopes.EnvelopeReader, "_mail", broken_mail)
    monkeypatch.setattr(rolodex_envelopes.EnvelopeReader, "_calendar", working_calendar)

    using = cast(Using, SimpleNamespace(database=database_in_memory, clock=lambda: NOW))
    reader = rolodex_envelopes.EnvelopeReader(using)

    await reader.look()
    await reader.look()

    assert mail_calls == 1
    assert calendar_calls >= 1
