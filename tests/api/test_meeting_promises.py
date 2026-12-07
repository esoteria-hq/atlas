"""A meeting's write-up in parts: its summary, decisions, risks and promises read from the finished
write-up, each line the transcript backs kept with the meeting, and the promises in the Rolodex."""

import hashlib
import time
import uuid
from datetime import UTC, datetime, timedelta
from typing import Any

import pytest
from fastapi.testclient import TestClient

from atlas.store.rolodex_history import history
from atlas.store.rolodex_pages import read
from tests.api.conftest import FakeMeetingTranscriber
from tests.api.google_accounts import connect_google
from tests.api.loop_passes import brief_passes
from tests.api.rpc import Json, Rpc
from tests.fakes.clock import MovableClock
from tests.fakes.fake_google import FakeGoogle
from tests.fakes.fake_openai import FakeOpenAI, conversation, prompt_sent
from tests.fakes.google_calendar import Event
from tests.fakes.side_calls import is_write_up_parts_call
from tests.store.rolodex_page_records import keep, person
from tests.waits import HANG_GUARD, until

TURNS = [
    {
        "at_sec": 12.0,
        "speaker": "You",
        "text": "I'll send the multi-year price in writing by Friday.",
    },
    {"at_sec": 40.0, "speaker": "Priya", "text": "Then we move to a three-year term, agreed."},
    {"at_sec": 75.0, "speaker": "Priya", "text": "I will confirm the board date next week."},
]
PARTS: Json = {
    "summary": "Priya takes the multi-year renewal to the board once the price is in writing.",
    "decisions": [
        {"text": "Acme moves to a three-year term.", "quote": "we move to a three-year term"},
        {"text": "Acme drops the pilot.", "quote": "we are dropping the pilot entirely"},
    ],
    "risks": [
        {
            "text": "The board may not meet before the quarter ends.",
            "basis": "inferred",
            "quote": None,
        }
    ],
    "promises": [
        {
            "whose": "user",
            "who": "Priya",
            "task": "Send the multi-year price in writing",
            "quote": "I'll send the multi-year price in writing by Friday",
            "condition": None,
            "due": "2026-10-16",
            "doer": "atlas",
            "needs": None,
        },
        {
            "whose": "theirs",
            "who": "Priya",
            "task": "Confirm the board date",
            "quote": "I will confirm the board date next week",
            "condition": None,
            "due": "next week",
            "doer": None,
            "needs": None,
        },
        {
            "whose": "user",
            "who": "Priya",
            "task": "Share the security review",
            "quote": "send over the security review today",
            "condition": None,
            "due": None,
            "doer": "atlas",
            "needs": "Which review?",
        },
    ],
    "moments": [
        {"ask": "Where did Priya agree the three-year term?", "quote": "move to a three-year term"},
        {"ask": "Where did they talk about the pilot?", "quote": "we are dropping the pilot"},
    ],
}


@pytest.fixture
def app_options() -> dict[str, Any]:
    return {"run_briefs": True}


def recorded_meeting(
    rpc: Rpc,
    browser: TestClient,
    fake_google: FakeGoogle,
    transcriber: FakeMeetingTranscriber,
    others: tuple[str, ...] = (),
) -> tuple[str, str]:
    rpc.call("brief.configure", {"morning": False, "pre": False})
    connect_google(rpc, browser, fake_google, "rep@example.com")
    fake_google.calendar("rep@example.com").add(
        Event(
            "renewal",
            "Acme renewal",
            datetime(2026, 10, 9, 15, tzinfo=UTC),
            datetime(2026, 10, 9, 16, tzinfo=UTC),
            attendees=[("priya@acme.com", "accepted"), *((o, "accepted") for o in others)],
        )
    )
    keep(person("Priya Shah", "priya@acme.com"))
    meeting = rpc.call(
        "calendar.list", {"start": "2026-10-09T00:00:00Z", "end": "2026-10-10T00:00:00Z"}
    )["meetings"][0]
    transcriber.turns = TURNS
    recording_id = str(uuid.uuid4())
    rpc.call(
        "recording.register",
        {
            "recording_id": recording_id,
            "meeting_id": meeting["id"],
            "title": "Acme renewal",
            "started_at": "2026-10-09T15:00:00Z",
            "ended_at": "2026-10-09T15:45:00Z",
            "sha256": hashlib.sha256(b"audio").hexdigest(),
        },
    )
    return meeting["id"], recording_id


def wait_write_up(rpc: Rpc, meeting_id: str, ready: bool = True) -> Json:
    end = time.monotonic() + HANG_GUARD
    read: Json = {}
    while time.monotonic() < end:
        read = rpc.call("meeting.get", {"meeting_id": meeting_id})
        if read["meeting"]["write_up_state"] == "ready" and (
            not ready or read["recording"]["write_up"] is not None
        ):
            return read
        time.sleep(0.05)
    raise AssertionError(f"The write-up never landed: {read}")


def test_a_write_up_carries_its_parts_each_backed_by_the_transcript(
    rpc: Rpc,
    browser: TestClient,
    client: TestClient,
    fake_google: FakeGoogle,
    fake_openai: FakeOpenAI,
    meeting_transcriber: FakeMeetingTranscriber,
) -> None:
    meeting_id, recording_id = recorded_meeting(rpc, browser, fake_google, meeting_transcriber)
    fake_openai.reply("## Outcome\nPriya takes the renewal to the board.")
    fake_openai.reply(PARTS, when=is_write_up_parts_call)
    client.put(f"/recordings/{recording_id}/audio", content=b"audio")

    write_up = wait_write_up(rpc, meeting_id)["recording"]["write_up"]
    assert (
        write_up["write_up_id"]
        == rpc.call("meeting.get", {"meeting_id": meeting_id})["meeting"]["write_up_id"]
    )
    assert write_up["summary"] == PARTS["summary"]
    assert write_up["decisions"] == ["Acme moves to a three-year term."]
    assert write_up["risks"] == [
        {
            "text": "The board may not meet before the quarter ends.",
            "basis": "inferred",
            "quote": None,
        }
    ]
    assert write_up["promises"] == [
        {
            "index": 0,
            "whose": "user",
            "who": "Priya",
            "task": "Send the multi-year price in writing",
            "quote": "I'll send the multi-year price in writing by Friday",
            "condition": None,
            "due": "2026-10-16",
            "doer": "atlas",
            "needs": None,
            "filed": None,
        },
        {
            "index": 1,
            "whose": "theirs",
            "who": "Priya",
            "task": "Confirm the board date",
            "quote": "I will confirm the board date next week",
            "condition": None,
            "due": "next week",
            "doer": None,
            "needs": None,
            "filed": None,
        },
    ]
    assert write_up["moments"] == ["Where did Priya agree the three-year term?"]
    assert "asks" not in write_up
    [reading] = [r for r in fake_openai.side_requests if is_write_up_parts_call(r)]
    assert "asks" not in reading["text"]["format"]["schema"]["properties"]
    assert "asks:" not in reading["instructions"]
    assert write_up["unbacked"] == [
        {"section": "decisions", "line": "Acme drops the pilot."},
        {"section": "actions", "line": "Share the security review"},
    ]
    [reading] = [r for r in fake_openai.side_requests if is_write_up_parts_call(r)]
    sent = str(conversation(reading))
    assert "Priya takes the renewal to the board." in sent
    assert "board date next week" in sent


def test_a_meetings_promises_stay_with_its_write_up_for_the_reading_to_file(
    rpc: Rpc,
    browser: TestClient,
    client: TestClient,
    fake_google: FakeGoogle,
    fake_openai: FakeOpenAI,
    meeting_transcriber: FakeMeetingTranscriber,
) -> None:
    meeting_id, recording_id = recorded_meeting(rpc, browser, fake_google, meeting_transcriber)
    before = read("people/priya-shah.md")
    fake_openai.reply("## Outcome\nPriya takes the renewal to the board.")
    fake_openai.reply(PARTS, when=is_write_up_parts_call)
    client.put(f"/recordings/{recording_id}/audio", content=b"audio")
    read_up = wait_write_up(rpc, meeting_id)

    promises = read_up["recording"]["write_up"]["promises"]
    assert [p["task"] for p in promises] == [
        "Send the multi-year price in writing",
        "Confirm the board date",
    ]
    assert read("people/priya-shah.md") == before
    assert [commit.why for commit in history("people/priya-shah.md")] == ["reading"]


def test_a_write_up_atlas_couldnt_read_into_parts_keeps_its_words_and_is_read_again_later(
    rpc: Rpc,
    browser: TestClient,
    client: TestClient,
    clock: MovableClock,
    fake_google: FakeGoogle,
    fake_openai: FakeOpenAI,
    meeting_transcriber: FakeMeetingTranscriber,
) -> None:
    meeting_id, recording_id = recorded_meeting(rpc, browser, fake_google, meeting_transcriber)
    fake_openai.reply("## Outcome\nPriya takes the renewal to the board.")
    fake_openai.fail(500, when=is_write_up_parts_call)
    client.put(f"/recordings/{recording_id}/audio", content=b"audio")
    end = time.monotonic() + HANG_GUARD
    while not fake_openai.side_requests and time.monotonic() < end:
        time.sleep(0.05)
    time.sleep(1.2)

    read = wait_write_up(rpc, meeting_id, ready=False)
    assert read["meeting"]["write_up_id"] is not None
    assert read["recording"]["write_up"] is None
    assert len([r for r in fake_openai.side_requests if is_write_up_parts_call(r)]) == 1

    fake_openai.reply(PARTS, when=is_write_up_parts_call)
    clock.now += timedelta(hours=1)
    write_up = wait_write_up(rpc, meeting_id)["recording"]["write_up"]
    assert write_up["summary"] == PARTS["summary"]
    assert [p["task"] for p in write_up["promises"]][0] == "Send the multi-year price in writing"


def test_a_write_up_atlas_keeps_failing_to_read_waits_longer_each_time_then_is_left(
    rpc: Rpc,
    browser: TestClient,
    client: TestClient,
    clock: MovableClock,
    fake_google: FakeGoogle,
    fake_openai: FakeOpenAI,
    meeting_transcriber: FakeMeetingTranscriber,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    passes = brief_passes(monkeypatch, "postmeetings")
    meeting_id, recording_id = recorded_meeting(rpc, browser, fake_google, meeting_transcriber)
    fake_openai.reply("## Outcome\nPriya takes the renewal to the board.")
    fake_openai.fail(500, when=is_write_up_parts_call)
    client.put(f"/recordings/{recording_id}/audio", content=b"audio")

    def readings() -> int:
        return len([r for r in fake_openai.side_requests if is_write_up_parts_call(r)])

    def read_again_after(wait: int) -> None:
        tried, failed_at = readings(), clock.now
        fake_openai.fail(500, when=is_write_up_parts_call)
        clock.now = failed_at + timedelta(seconds=wait - 1)
        passes.wait()
        assert readings() == tried, f"read again before {wait} s"
        clock.now = failed_at + timedelta(seconds=wait)
        until(lambda: readings() == tried + 1)

    until(lambda: readings() == 1)
    for wait in (60, 300, 1800, 7200):
        read_again_after(wait)

    clock.now += timedelta(days=1)
    passes.wait()
    assert readings() == 5
    assert rpc.call("meeting.get", {"meeting_id": meeting_id})["recording"]["write_up"] is None


def test_a_transcript_too_long_to_send_whole_is_read_as_cut_short(
    rpc: Rpc,
    browser: TestClient,
    client: TestClient,
    fake_google: FakeGoogle,
    fake_openai: FakeOpenAI,
    meeting_transcriber: FakeMeetingTranscriber,
) -> None:
    meeting_id, recording_id = recorded_meeting(rpc, browser, fake_google, meeting_transcriber)
    meeting_transcriber.turns = [
        *TURNS,
        {"at_sec": 600.0, "speaker": "Priya", "text": "pricing " * 20_000},
        {"at_sec": 900.0, "speaker": "Priya", "text": "The last words of the call."},
    ]
    fake_openai.reply("## Outcome\nPriya takes the renewal to the board.")
    fake_openai.reply(PARTS, when=is_write_up_parts_call)
    client.put(f"/recordings/{recording_id}/audio", content=b"audio")
    wait_write_up(rpc, meeting_id)

    [reading] = [r for r in fake_openai.side_requests if is_write_up_parts_call(r)]
    sent = str(conversation(reading))
    assert "The last words of the call." not in sent
    told = sent.split("<<<TRANSCRIPT")[0]
    assert "cut short" in told and "10:00" in told


def test_the_reading_speaks_to_the_user_and_keeps_a_garbled_figure_as_heard(
    rpc: Rpc,
    browser: TestClient,
    client: TestClient,
    fake_google: FakeGoogle,
    fake_openai: FakeOpenAI,
    meeting_transcriber: FakeMeetingTranscriber,
) -> None:
    meeting_id, recording_id = recorded_meeting(rpc, browser, fake_google, meeting_transcriber)
    fake_openai.reply("## Outcome\nPriya takes the renewal to the board.")
    fake_openai.reply(PARTS, when=is_write_up_parts_call)
    client.put(f"/recordings/{recording_id}/audio", content=b"audio")
    wait_write_up(rpc, meeting_id)

    [reading] = [r for r in fake_openai.side_requests if is_write_up_parts_call(r)]
    told = prompt_sent(reading)
    assert "shown to the user on the meeting's page, so speak to them" in told
    assert 'never "the user"' in told
    assert "speech turned into text by machine" in told
    assert "give it as the transcript has it and say it is unclear" in told
