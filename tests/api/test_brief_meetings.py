"""Which meetings get a brief (.scratch/routines-rework/issues/11-notes-on-built-in-briefs.md): the
user's switch, set in chat or on Routines (`brief.configure`), is checked in code before a
pre-meeting brief or a write-up starts, so a meeting the switch leaves out starts no run at all."""

import hashlib
import time
import uuid
from contextlib import closing
from datetime import UTC, datetime, timedelta
from typing import Any

import pytest
from fastapi.testclient import TestClient

from atlas.store import db
from tests.api.conftest import FakeMeetingTranscriber
from tests.api.google_accounts import connect_google
from tests.api.rpc import Rpc
from tests.api.test_brief_run_now import meeting
from tests.api.test_briefs import wait_documents
from tests.api.tool_runs import run_tool
from tests.fakes.clock import MovableClock
from tests.fakes.fake_google import FakeGoogle
from tests.fakes.fake_openai import FakeOpenAI
from tests.waits import until

USER = "user@example.com"
TOMORROW = datetime(2026, 10, 10, 15, 0, tzinfo=UTC)


@pytest.fixture
def app_options() -> dict[str, Any]:
    return {"run_briefs": True}


@pytest.fixture(autouse=True)
def connected(rpc: Rpc, browser: TestClient, fake_google: FakeGoogle) -> None:
    rpc.call("brief.configure", {"morning": False})
    connect_google(rpc, browser, fake_google, USER)


def briefed(
    rpc: Rpc, fake_google: FakeGoogle, fake_openai: FakeOpenAI, clock: MovableClock, count: int
) -> list[str]:
    """Tomorrow on the calendar, a sync with a colleague and then a call with Acme: the
    pre-meeting briefs written for them once the hour before comes, by title."""
    events = fake_google.calendar(USER)
    events.add(meeting("Team sync", TOMORROW, "dana@example.com"))
    events.add(meeting("Acme call", TOMORROW + timedelta(minutes=30), "priya@acme.com"))
    for _ in range(count):
        fake_openai.reply("Preparation for the meeting.")
    clock.now = TOMORROW - timedelta(minutes=20)
    wait_documents(rpc, count)
    time.sleep(1.5)
    return sorted(d["title"] for d in rpc.call("document.list")["documents"])


def test_skip_internal_meetings_starts_no_pre_meeting_brief_for_a_meeting_of_colleagues(
    rpc: Rpc, fake_google: FakeGoogle, fake_openai: FakeOpenAI, clock: MovableClock
) -> None:
    switched = run_tool(
        fake_openai,
        rpc,
        "UpdateBriefNotes",
        {"action": "set_meetings", "brief": "pre", "meetings": "external"},
    )
    assert switched.result["meetings"]["pre"] == "external"
    asked = len(fake_openai.requests)

    assert briefed(rpc, fake_google, fake_openai, clock, 1) == ["Acme call"]
    assert not any("Team sync" in str(request) for request in fake_openai.requests[asked:])


def test_without_the_switch_every_accepted_meeting_is_briefed(
    rpc: Rpc, fake_google: FakeGoogle, fake_openai: FakeOpenAI, clock: MovableClock
) -> None:
    assert briefed(rpc, fake_google, fake_openai, clock, 2) == [
        "Acme call",
        "Team sync",
    ]


def test_outside_only_set_on_routines_starts_no_pre_meeting_brief_for_colleagues(
    rpc: Rpc, fake_google: FakeGoogle, fake_openai: FakeOpenAI, clock: MovableClock
) -> None:
    rpc.call("brief.configure", {"pre_meetings": "external"})

    assert briefed(rpc, fake_google, fake_openai, clock, 1) == ["Acme call"]


def test_write_ups_outside_only_leave_a_recorded_meeting_of_colleagues_unwritten(
    rpc: Rpc,
    client: TestClient,
    fake_google: FakeGoogle,
    fake_openai: FakeOpenAI,
    clock: MovableClock,
    meeting_transcriber: FakeMeetingTranscriber,
) -> None:
    rpc.call("brief.configure", {"pre": False, "post_meetings": "external"})
    events = fake_google.calendar(USER)
    events.add(meeting("Team sync", TOMORROW, "dana@example.com"))
    events.add(meeting("Acme call", TOMORROW + timedelta(hours=2), "priya@acme.com"))
    clock.now = TOMORROW + timedelta(hours=4)
    rpc.call(
        "calendar.list",
        {"start": TOMORROW.isoformat(), "end": (TOMORROW + timedelta(hours=3)).isoformat()},
    )
    meeting_transcriber.turns = [{"at_sec": 0.0, "speaker": "Speaker 1", "text": "Ship Friday."}]
    fake_openai.reply("**Pilot**\n- Ship Friday.")

    for start in (TOMORROW, TOMORROW + timedelta(hours=2)):
        recording_id = str(uuid.uuid4())
        rpc.call(
            "recording.register",
            {
                "recording_id": recording_id,
                "title": "Unscheduled meeting",
                "started_at": (start + timedelta(minutes=5)).isoformat(),
                "ended_at": (start + timedelta(minutes=50)).isoformat(),
                "sha256": hashlib.sha256(b"audio").hexdigest(),
            },
        )
        assert client.put(f"/recordings/{recording_id}/audio", content=b"audio").status_code == 200

    [write_up] = wait_documents(rpc, 1)
    until(transcripts_handled)
    time.sleep(1.5)
    assert [d["title"] for d in rpc.call("document.list")["documents"]] == ["Acme call"]
    assert write_up["kind"] == "post"


def transcripts_handled() -> bool:
    with closing(db.connect()) as database:
        return database.execute(
            "SELECT count(*), coalesce(sum(handled),0) FROM brief_transcript_events"
        ).fetchone() == (2, 2)


def test_the_chat_and_routines_set_the_same_switch(rpc: Rpc, fake_openai: FakeOpenAI) -> None:
    run_tool(
        fake_openai,
        rpc,
        "UpdateBriefNotes",
        {"action": "set_meetings", "brief": "pre", "meetings": "external"},
    )
    assert rpc.call("brief.settings")["pre_meetings"] == "external"

    rpc.call("brief.configure", {"pre_meetings": "all", "post_meetings": "external"})
    listed = run_tool(fake_openai, rpc, "UpdateBriefNotes", {"action": "list"})
    assert listed.result["meetings"] == {"pre": "all", "post": "external"}
    [switch] = [p for p in rpc.call("memory.overview")["points"] if p["group"] == "briefs"]
    assert switch["text"] == "Meeting write-ups: only meetings with someone outside your company"
