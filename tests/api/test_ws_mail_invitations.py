"""An invitation email's event read from its calendar part, on the user's clock: what kind of
email it is, its times in the user's zone and its own, when a repeating one next takes place, and
its zone's clock changes; never left to its words."""

from datetime import UTC, datetime

import pytest
from fastapi.testclient import TestClient

from atlas import config
from tests.api.google_accounts import connect_google
from tests.api.rpc import Rpc
from tests.api.test_ws_gmail import run_tool
from tests.fakes import email_corpus
from tests.fakes.clock import MovableClock
from tests.fakes.fake_google import FakeGoogle
from tests.fakes.fake_openai import FakeOpenAI
from tests.fakes.google_data import Mail

REP = "rowan@example.com"  # allow-word: rep


@pytest.fixture(autouse=True)
def kolkata(rpc: Rpc, browser: TestClient, fake_google: FakeGoogle) -> None:
    config.save_rep_timezone("Asia/Kolkata")
    connect_google(rpc, browser, fake_google, REP)


def test_an_updated_invitations_times_are_read_from_its_calendar_part(
    fake_openai: FakeOpenAI, rpc: Rpc, fake_google: FakeGoogle, clock: MovableClock
) -> None:
    # The live case of 2026-11-03: Atlas said a daily call set on New York time was "now 9:30-10:30
    # pm IST, up from 10:30-11:30 pm", which the update's words gave as they were on 27 October.
    # New York's clocks went back on 1 November, so from then the call is at 10:30 pm in Kolkata.
    clock.now = datetime(2026, 11, 3, 9, 0, tzinfo=UTC)
    fake_google.mailbox(REP).add(Mail.from_raw("t1", email_corpus.raw("calendar-invite-updated")))

    result = run_tool(fake_openai, rpc, "ReadEmailThread", {"account": REP, "thread_id": "t1"})

    [message] = result["messages"]
    assert message["invitation"] == {
        "kind": "updated invitation",
        "sequence": 1,
        "title": "Daily catch-up, Northwind pilot",
        "times_in": "Asia/Kolkata",
        "repeats": "FREQ=DAILY",
        "first": {
            "start": "2026-10-20T21:30:00+05:30",
            "end": "2026-10-20T22:30:00+05:30",
            "in_its_zone": {
                "zone": "America/New_York",
                "start": "2026-10-20T12:00:00-04:00",
                "end": "2026-10-20T13:00:00-04:00",
            },
        },
        "next": {
            "start": "2026-11-03T22:30:00+05:30",
            "end": "2026-11-03T23:30:00+05:30",
            "in_its_zone": {
                "zone": "America/New_York",
                "start": "2026-11-03T12:00:00-05:00",
                "end": "2026-11-03T13:00:00-05:00",
            },
        },
        "clock_changes": [
            {
                "zone": "America/New_York",
                "now": "UTC-05:00 (EST)",
                "last_change": {"on": "Sunday 2026-11-01", "was": "UTC-04:00 (EDT)"},
                "next_change": {"on": "Sunday 2027-03-14", "to": "UTC-04:00 (EDT)"},
            }
        ],
    }
    assert message["date"] == "2026-10-27T15:45:02+05:30"


def test_an_invitation_set_in_utc_is_given_on_the_users_clock(
    fake_openai: FakeOpenAI, rpc: Rpc, fake_google: FakeGoogle, clock: MovableClock
) -> None:
    clock.now = datetime(2026, 10, 14, 16, 0, tzinfo=UTC)
    fake_google.mailbox(REP).add(Mail.from_raw("t1", email_corpus.raw("calendar-invite")))

    result = run_tool(fake_openai, rpc, "ReadEmailThread", {"account": REP, "thread_id": "t1"})

    invitation = result["messages"][0]["invitation"]
    assert (invitation["kind"], invitation["title"]) == (
        "invitation",
        "Acme / Esoteria: security review",
    )
    # Thursday 16 October, 2-2:30 pm in Los Angeles, as its words say.
    assert (invitation["start"], invitation["end"]) == (
        "2026-10-17T02:30:00+05:30",
        "2026-10-17T03:00:00+05:30",
    )
    assert "in_its_zone" not in invitation and "repeats" not in invitation


def test_a_cancelled_occurrence_names_the_one_time_it_cancels(
    fake_openai: FakeOpenAI, rpc: Rpc, fake_google: FakeGoogle, clock: MovableClock
) -> None:
    clock.now = datetime(2026, 11, 3, 9, 0, tzinfo=UTC)
    calendar = "\r\n".join(
        [
            "BEGIN:VCALENDAR",
            "METHOD:CANCEL",
            "BEGIN:VEVENT",
            "DTSTART;TZID=America/New_York:20261105T120000",
            "DTEND;TZID=America/New_York:20261105T130000",
            "RECURRENCE-ID;TZID=America/New_York:20261105T120000",
            "SEQUENCE:2",
            "STATUS:CANCELLED",
            "SUMMARY:Daily catch-up",
            "END:VEVENT",
            "END:VCALENDAR",
        ]
    )
    raw = (
        "From: Sasha Rao <sasha@northwind.io>\r\nTo: rowan@example.com\r\n"
        "Subject: Canceled event: Daily catch-up @ Thu 5 Nov 2026\r\n"
        "Date: Tue, 03 Nov 2026 08:00:00 +0000\r\nMIME-Version: 1.0\r\n"
        'Content-Type: multipart/alternative; boundary="b"\r\n\r\n'
        "--b\r\nContent-Type: text/plain; charset=UTF-8\r\n\r\n"
        "This event has been canceled.\r\n"
        "--b\r\nContent-Type: text/calendar; charset=UTF-8; method=CANCEL\r\n\r\n"
        f"{calendar}\r\n--b--\r\n"
    ).encode()
    fake_google.mailbox(REP).add(Mail.from_raw("t1", raw))

    result = run_tool(fake_openai, rpc, "ReadEmailThread", {"account": REP, "thread_id": "t1"})

    invitation = result["messages"][0]["invitation"]
    assert invitation["kind"] == "cancellation"
    assert invitation["status"] == "cancelled"
    assert invitation["changes_only_the_one_at"] == "2026-11-05T22:30:00+05:30"
    assert invitation["start"] == "2026-11-05T22:30:00+05:30"
