"""What the envelope reader keeps across connecting again and long gaps: a read back cut short by
connecting again still reaches three years back; a meeting held while nothing looked for over a
week is still kept; a look reads only what came since the last; and a meeting the user declined
is no meeting with its guests."""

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
    """The account connected again (a product ticked, a sign-in renewed) while its mail is still
    read back: the read back goes on to three years back, not to the newest email kept."""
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
    # The first page of 100 is kept; Gmail's quota (600 a minute) holds the next for 10 seconds.
    wait_until(lambda: rows("SELECT count(*) FROM rolodex_items") == [(100,)])

    clock.now += timedelta(seconds=1)
    connect_google(rpc, browser, fake_google, "dana@example.com")
    assert rows(MAIL_READ_BACK) == [(0,)]

    # The read back begins again from the newest page, which holds the next one in turn.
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

    later = datetime(2026, 10, 19, 3, 0, tzinfo=UTC)  # ten days on, nothing looked meanwhile
    clock.now = later

    wait_until(lambda: looked_at_least(later))
    assert rows("SELECT item_id FROM rolodex_items WHERE kind = 'meeting'") == [("demo",)]


def test_a_look_with_nothing_new_reads_no_old_mail_again(
    rpc: Rpc, browser: TestClient, fake_google: FakeGoogle, clock: MovableClock
) -> None:
    """A mailbox whose recent mail is all bulk: each look (every 15 minutes) reads from the last
    look, not from the newest email kept, a month back."""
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
    """Seen live 2026-11-16: Rahul, on the invitation alone, was filed under his address."""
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
