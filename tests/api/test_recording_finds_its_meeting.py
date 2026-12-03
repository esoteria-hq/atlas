"""A recording that names no meeting is filed under the meeting on the user's calendar it was made
in, as the calendar reads now: one the user accepted, that the recording sits mostly inside, the
same event on two accounts counting once; and a meeting Atlas filed it under by its time is the
user's to take back with Rename."""

import hashlib
import uuid
from datetime import UTC, datetime, timedelta
from typing import Any

import pytest
from fastapi.testclient import TestClient

from tests.api.conftest import FakeMeetingTranscriber
from tests.api.google_accounts import connect_google
from tests.api.rpc import Rpc
from tests.api.test_briefs import wait_documents
from tests.api.test_one_brief_per_meeting import USER, catch_up
from tests.fakes.fake_google import FakeGoogle
from tests.fakes.fake_openai import FakeOpenAI
from tests.fakes.google_calendar import Event


@pytest.fixture
def app_options() -> dict[str, Any]:
    return {"run_briefs": True}


def register(rpc: Rpc, start: datetime, minutes_in: int, minutes_long: int) -> dict[str, Any]:
    """The menu bar's Record, which names no meeting, for `minutes_long` minutes from
    `minutes_in` after `start`."""
    began = start + timedelta(minutes=minutes_in)
    return rpc.call(
        "recording.register",
        {
            "recording_id": str(uuid.uuid4()),
            "title": "Unscheduled meeting",
            "started_at": began.isoformat(),
            "ended_at": (began + timedelta(minutes=minutes_long)).isoformat(),
            "sha256": hashlib.sha256(b"audio").hexdigest(),
        },
    )["recording"]


def read_calendar(rpc: Rpc, start: datetime, connection_id: str | None = None) -> list[Any]:
    params: dict[str, Any] = {
        "start": start.isoformat(),
        "end": (start + timedelta(hours=1)).isoformat(),
    }
    if connection_id:
        params["connection_id"] = connection_id
    return rpc.call("calendar.list", params)["meetings"]


def invite(fake_google: FakeGoogle, start: datetime, answer: str) -> None:
    """An invite from Priya at Acme the user answered `answer`, at the catch-up's time."""
    fake_google.calendar(USER).add(
        Event(
            f"acme-{answer}",
            "Acme pilot sync",
            start,
            start + timedelta(hours=1),
            attendees=[(USER, answer), ("priya@acme.com", "accepted")],
            organizer="priya@acme.com",
        )
    )


@pytest.fixture
def no_briefs(rpc: Rpc, browser: TestClient, fake_google: FakeGoogle) -> None:
    rpc.call("brief.configure", {"morning": False, "pre": False})
    connect_google(rpc, browser, fake_google, USER)


@pytest.mark.usefixtures("no_briefs")
def test_a_recording_during_only_a_tentative_invite_stays_unscheduled(
    rpc: Rpc, fake_google: FakeGoogle
) -> None:
    start = datetime(2026, 11, 10, 15, tzinfo=UTC)
    invite(fake_google, start, "tentative")
    read_calendar(rpc, start)

    registered = register(rpc, start, 5, 30)

    assert registered["meeting_id"].startswith("recording-")
    assert registered["title"] == "Unscheduled meeting"


@pytest.mark.usefixtures("no_briefs")
def test_a_recording_during_an_accepted_meeting_and_a_tentative_invite_goes_to_the_accepted(
    rpc: Rpc, fake_google: FakeGoogle
) -> None:
    start = catch_up(fake_google, 0)
    invite(fake_google, start, "tentative")
    [catch_up_meeting] = [m for m in read_calendar(rpc, start) if m["title"] == "Daily Catch-Up"]

    registered = register(rpc, start, 5, 30)

    assert registered["meeting_id"] == catch_up_meeting["id"]
    assert registered["title"] == "Daily Catch-Up"


@pytest.mark.usefixtures("no_briefs")
def test_a_recording_mostly_after_its_meeting_stays_unscheduled(
    rpc: Rpc, fake_google: FakeGoogle
) -> None:
    start = catch_up(fake_google, 0)
    read_calendar(rpc, start)

    registered = register(rpc, start, 50, 40)

    assert registered["meeting_id"].startswith("recording-")


@pytest.mark.usefixtures("no_briefs")
def test_a_recording_at_the_time_of_a_meeting_since_cancelled_stays_unscheduled(
    rpc: Rpc, fake_google: FakeGoogle
) -> None:
    start = catch_up(fake_google, 0)
    read_calendar(rpc, start)
    fake_google.calendar(USER).cancel("catch-up-0")

    registered = register(rpc, start, 5, 30)

    assert registered["meeting_id"].startswith("recording-")


def test_the_same_meeting_on_two_accounts_counts_once(
    rpc: Rpc, browser: TestClient, fake_google: FakeGoogle
) -> None:
    rpc.call("brief.configure", {"morning": False, "pre": False})
    work = connect_google(rpc, browser, fake_google, USER)
    other = connect_google(rpc, browser, fake_google, "rowan.k@example.com")
    start = catch_up(fake_google, 0)
    fake_google.calendar("rowan.k@example.com").add(
        Event(
            "catch-up-0-copy",
            "Daily Catch-Up",
            start,
            start + timedelta(hours=1),
            attendees=[("rowan.k@example.com", "accepted"), ("sasha@example.com", "accepted")],
            organizer="sasha@example.com",
            ical_uid="catch-up-0@google.com",
        )
    )
    rpc.call("calendar.select", {"connection_id": work})
    read_calendar(rpc, start, other)
    [on_work] = read_calendar(rpc, start, work)

    registered = register(rpc, start, 5, 30)

    assert registered["meeting_id"] == on_work["id"]
    assert registered["title"] == "Daily Catch-Up"


@pytest.mark.usefixtures("no_briefs")
def test_rename_takes_a_recording_off_the_meeting_atlas_filed_it_under(
    rpc: Rpc,
    client: TestClient,
    fake_google: FakeGoogle,
    fake_openai: FakeOpenAI,
    meeting_transcriber: FakeMeetingTranscriber,
) -> None:
    start = catch_up(fake_google, 0)
    [meeting] = read_calendar(rpc, start)
    meeting_transcriber.turns = [{"at_sec": 0.0, "speaker": "Speaker 1", "text": "Two roles open."}]
    recording = register(rpc, start, 5, 30)
    assert recording["meeting_id"] == meeting["id"]
    fake_openai.reply("**Hiring**\n- Two roles open.")
    assert client.put(f"/recordings/{recording['id']}/audio", content=b"audio").status_code == 200
    wait_documents(rpc, 1)

    renamed = rpc.call("recording.rename", {"recording_id": recording["id"], "title": "Hiring"})

    assert renamed["meeting"]["id"] != meeting["id"]
    assert renamed["meeting"]["title"] == "Hiring"
    assert renamed["recording"]["title"] == "Hiring"
    assert rpc.call("meeting.get", {"meeting_id": meeting["id"]}).get("recording") is None
    [write_up] = rpc.call("document.list")["documents"]
    assert write_up["meeting_id"] == renamed["meeting"]["id"]
    assert write_up["title"] == "Hiring"
