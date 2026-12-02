"""The envelopes of the user's mail and calendar, read for the Rolodex's list of people: three
years back, newest first, then what is new every few minutes; who, when, subject and thread of
each, never a body; spam, promotions, list and machine mail, robots and the user left out; and
each guest's answer to a meeting's invitation, which the reading is told."""

import time
from collections.abc import Callable
from contextlib import closing
from datetime import UTC, datetime, timedelta
from typing import Any

import pytest
from fastapi.testclient import TestClient

from atlas.store.db import connect
from tests.api.google_accounts import connect_google, connect_microsoft
from tests.api.loop_passes import envelope_passes
from tests.api.rolodex_readings import readings
from tests.api.rpc import Rpc
from tests.fakes.clock import MovableClock
from tests.fakes.fake_google import FakeGoogle
from tests.fakes.fake_microsoft import FakeMicrosoft
from tests.fakes.fake_openai import FakeOpenAI
from tests.fakes.google_calendar import Event
from tests.fakes.google_data import Mail
from tests.fakes.outlook_calendar import OutlookEvent
from tests.waits import HANG_GUARD

NOW = datetime(2026, 10, 9, 3, 0, tzinfo=UTC)


@pytest.fixture
def clock() -> MovableClock:
    return MovableClock(NOW)


@pytest.fixture
def app_options() -> dict[str, Any]:
    return {"run_briefs": False, "own_work": {"rolodex_readings", "rolodex_envelopes"}}


def wait_until(holds: Callable[[], bool]) -> None:
    deadline = time.monotonic() + HANG_GUARD
    while not holds():
        assert time.monotonic() < deadline, rows("SELECT * FROM rolodex_envelope_reads")
        time.sleep(0.05)


def ms(days_ago: float) -> int:
    return int((NOW - timedelta(days=days_ago)).timestamp() * 1000)


def rows(query: str) -> list[tuple[Any, ...]]:
    with closing(connect()) as database:
        return database.execute(query).fetchall()


def read_back() -> bool:
    return len(rows("SELECT 1 FROM rolodex_envelope_reads WHERE back_done = 1")) == 2


def test_mail_and_meetings_are_read_back_with_everyone_on_them_and_no_bulk_or_robots(
    rpc: Rpc, browser: TestClient, fake_google: FakeGoogle, clock: MovableClock
) -> None:
    fake_google.mailbox("dana@example.com").add(
        Mail(
            "t-pricing",
            sender="Priya Shah <Priya@Northwind.com>",
            to="dana@example.com",
            cc="Raj <raj@northwind.com>",
            subject="Pricing",
            received=ms(400),
        ),
        Mail(
            "t-intro",
            sender="Dana <dana@example.com>",
            to="Tom <tom@acme.com>",
            bcc="lee@acme.com",
            subject="Intro",
            received=ms(2),
            labels=("SENT",),
        ),
        Mail(
            "t-news",
            sender="Shop <news@shop.com>",
            to="dana@example.com",
            subject="Sale",
            headers={"List-Unsubscribe": "<mailto:out@shop.com>"},
            received=ms(1),
        ),
        Mail(
            "t-robot",
            sender="GitHub <noreply@github.com>",
            to="dana@example.com",
            subject="PR merged",
            received=ms(1),
        ),
        Mail(
            "t-promo",
            sender="Deals <sam@deals.com>",
            to="dana@example.com",
            subject="Offer",
            labels=("CATEGORY_PROMOTIONS",),
            received=ms(1),
        ),
        Mail(
            "t-old",
            sender="Old <old@past.com>",
            to="dana@example.com",
            subject="Long ago",
            received=ms(4 * 365),
        ),
    )
    fake_google.calendar("dana@example.com").add(
        Event(
            "kickoff",
            "Northwind kickoff",
            NOW - timedelta(days=30),
            NOW - timedelta(days=30, hours=-1),
            attendees=[("priya@northwind.com", "accepted"), ("dana@example.com", "accepted")],
        )
    )

    connect_google(rpc, browser, fake_google, "dana@example.com")
    wait_until(read_back)

    assert sorted(rows("SELECT kind, thread, subject, sender, from_user FROM rolodex_items")) == [
        ("email", "t-intro", "Intro", "dana@example.com", 1),
        ("email", "t-pricing", "Pricing", "priya@northwind.com", 0),
        ("meeting", "kickoff@google.com", "Northwind kickoff", "dana@example.com", 1),
    ]
    assert sorted(rows("SELECT address, role FROM rolodex_item_people")) == [
        ("lee@acme.com", "bcc"),
        ("priya@northwind.com", "attendee"),
        ("priya@northwind.com", "from"),
        ("raj@northwind.com", "cc"),
        ("tom@acme.com", "to"),
    ]


def test_what_is_new_is_read_every_few_minutes_once_read_back(
    rpc: Rpc, browser: TestClient, fake_google: FakeGoogle, clock: MovableClock
) -> None:
    connect_google(rpc, browser, fake_google, "dana@example.com")
    wait_until(read_back)
    fake_google.mailbox("dana@example.com").add(
        Mail(
            "t-new",
            sender="Mia <mia@buyer.com>",
            to="dana@example.com",
            subject="Question",
            received=int((NOW + timedelta(minutes=10)).timestamp() * 1000),
        )
    )

    clock.now = NOW + timedelta(minutes=16)

    wait_until(lambda: rows("SELECT thread FROM rolodex_items") == [("t-new",)])


def test_the_mail_read_back_waits_out_gmails_quota_on_the_engines_clock(
    rpc: Rpc,
    browser: TestClient,
    fake_google: FakeGoogle,
    clock: MovableClock,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """Gmail is read 600 messages a minute, so a page of 100 holds the next for 10 seconds of the
    engine's clock from when it was read: not a moment less, and no longer once the clock is
    there."""
    fake_google.mailbox("dana@example.com").add(
        *(
            Mail(
                f"t-{n}",
                sender=f"Person {n} <person{n}@company{n}.com>",
                to="dana@example.com",
                subject=f"Hello {n}",
                received=ms(n),
            )
            for n in range(150)
        )
    )
    passes = envelope_passes(monkeypatch)
    connect_google(rpc, browser, fake_google, "dana@example.com")
    wait_until(lambda: emails() == 100)
    # Gmail's own pacing moves the clock as the page is read; the page ended where it stands.
    read = clock.now

    clock.now = read + timedelta(seconds=9)
    passes.wait()
    assert emails() == 100

    clock.now = read + timedelta(seconds=10)
    passes.wait()
    assert emails() == 150


def emails() -> int:
    return rows("SELECT count(*) FROM rolodex_items WHERE kind = 'email'")[0][0]


def test_a_meeting_counts_once_held_and_goes_when_cancelled(
    rpc: Rpc, browser: TestClient, fake_google: FakeGoogle, clock: MovableClock
) -> None:
    guests = [("priya@northwind.com", "accepted"), ("dana@example.com", "accepted")]
    calendar = fake_google.calendar("dana@example.com")
    calendar.add(
        Event("held", "Held", NOW - timedelta(days=2), NOW - timedelta(days=2, hours=-1), guests),
        Event("ahead", "Ahead", NOW + timedelta(days=5), NOW + timedelta(days=5, hours=1), guests),
    )
    connect_google(rpc, browser, fake_google, "dana@example.com")
    wait_until(read_back)
    assert rows("SELECT item_id FROM rolodex_items") == [("held",)]
    assert rows("SELECT last_at FROM rolodex_to_read") == [((NOW - timedelta(days=2)).timestamp(),)]

    calendar.cancel("held")
    clock.now = NOW + timedelta(minutes=16)

    wait_until(lambda: rows("SELECT item_id FROM rolodex_items") == [])
    assert rows("SELECT last_at FROM rolodex_to_read") == [(0.0,)]


KICKOFF = datetime(2026, 10, 7, 15, 0, tzinfo=UTC)


def meeting_line(batch: str, address: str) -> str:
    """The line the reading's message gives the kickoff under the person at `address`."""
    section = batch.split(f"<{address}>, last in touch")[1].split("\n### ")[0]
    return next(line for line in section.split("\n") if "Pilot kickoff" in line)


def test_a_first_fill_is_told_which_google_guests_never_answered_the_invitation(
    rpc: Rpc, browser: TestClient, fake_google: FakeGoogle, fake_openai: FakeOpenAI
) -> None:
    """A big invitation lists everyone invited, whatever they answered; RULES.md gives a page only
    to someone in a meeting with the user, so the reading is told who never answered."""
    fake_google.calendar("dana@example.com").add(
        Event(
            "kickoff",
            "Pilot kickoff",
            KICKOFF,
            KICKOFF + timedelta(hours=1),
            organizer="dana@example.com",
            attendees=[
                ("dana@example.com", "accepted"),
                ("Priya Shah <priya@northwind.com>", "accepted"),
                ("Raj Patel <raj@northwind.com>", "needsAction"),
                ("Sam Lee <sam@northwind.com>", "tentative"),
            ],
        )
    )
    fake_openai.reply("Read them.")

    connect_google(rpc, browser, fake_google, "dana@example.com")

    wait_until(lambda: len(readings(fake_openai)) == 1)
    (first,) = readings(fake_openai)
    assert meeting_line(first, "priya@northwind.com") == (
        "- 2026-10-07 · “Pilot kickoff” · with Raj Patel, Sam Lee"
    )
    assert meeting_line(first, "raj@northwind.com") == (
        "- 2026-10-07 · “Pilot kickoff” · with Priya Shah, Sam Lee"
        " · they never answered the invitation"
    )
    assert meeting_line(first, "sam@northwind.com") == (
        "- 2026-10-07 · “Pilot kickoff” · with Priya Shah, Raj Patel · they answered maybe"
    )


def test_a_first_fill_is_told_which_microsoft_guests_never_answered_the_invitation(
    rpc: Rpc, browser: TestClient, fake_microsoft: FakeMicrosoft, fake_openai: FakeOpenAI
) -> None:
    """Graph says `none` or `notResponded` for a guest who never answered."""
    fake_microsoft.calendar("dana@example.com").add(
        OutlookEvent(
            "kickoff",
            "Pilot kickoff",
            KICKOFF,
            KICKOFF + timedelta(hours=1),
            organizer="dana@example.com",
            attendees=[
                ("Priya Shah <priya@northwind.com>", "accepted"),
                ("Raj Patel <raj@northwind.com>", "notResponded"),
                ("Ana Ruiz <ana@northwind.com>", "none"),
            ],
        )
    )
    fake_openai.reply("Read them.")

    connect_microsoft(rpc, browser, fake_microsoft, "dana@example.com")

    wait_until(lambda: len(readings(fake_openai)) == 1)
    (first,) = readings(fake_openai)
    assert meeting_line(first, "priya@northwind.com") == (
        "- 2026-10-07 · “Pilot kickoff” · with Ana Ruiz, Raj Patel"
    )
    for address, others in (
        ("raj@northwind.com", "Ana Ruiz, Priya Shah"),
        ("ana@northwind.com", "Priya Shah, Raj Patel"),
    ):
        assert meeting_line(first, address) == (
            f"- 2026-10-07 · “Pilot kickoff” · with {others} · they never answered the invitation"
        )
