"""A meeting whose recording has no speech gets a short write-up note, written without a model,
and its page hears from the engine that nobody spoke. A stray recording, one with no calendar
meeting that nobody spoke on, gets neither a write-up nor a place on the Calendar."""

import hashlib
import time
from collections.abc import Iterator
from contextlib import closing
from typing import Any
from uuid import uuid4

import pytest
from fastapi.testclient import TestClient

from atlas.store import meetings
from atlas.store.db import connect
from tests.api.conftest import FakeMeetingTranscriber
from tests.api.rpc import Rpc
from tests.fakes.fake_openai import FakeOpenAI
from tests.waits import HANG_GUARD


@pytest.fixture
def app_options() -> dict[str, Any]:
    return {"run_briefs": True}


@pytest.fixture
def database() -> Iterator[Any]:
    with closing(connect()) as database:
        yield database


def _documents(rpc: Rpc, count: int) -> list[dict[str, Any]]:
    end = time.monotonic() + HANG_GUARD
    documents: list[dict[str, Any]] = []
    while time.monotonic() < end:
        documents = rpc.call("document.list")["documents"]
        if len(documents) >= count:
            return documents
        time.sleep(0.05)
    raise AssertionError(f"Expected {count} documents, got {documents}")


def _record(rpc: Rpc, client: TestClient, title: str, meeting_id: str | None = None) -> str:
    recording_id = str(uuid4())
    meeting_id = rpc.call(
        "recording.register",
        {
            "recording_id": recording_id,
            "title": title,
            "started_at": "2026-10-09T13:00:00Z",
            "ended_at": "2026-10-09T13:00:13Z",
            "sha256": hashlib.sha256(b"audio").hexdigest(),
        }
        | ({"meeting_id": meeting_id} if meeting_id else {}),
    )["recording"]["meeting_id"]
    assert client.put(f"/recordings/{recording_id}/audio", content=b"audio").status_code == 200
    return str(meeting_id)


def _on_the_calendar(database: Any, title: str) -> str:
    """A meeting Atlas keeps from the user's connected calendar, at the recordings' time."""
    return str(
        meetings.save_meeting(
            database,
            {
                "title": title,
                "start": "2026-10-09T13:00:00+00:00",
                "end": "2026-10-09T13:30:00+00:00",
                "attendees": ["buyer@acme.com"],
                "accepted": True,
            },
            connection_id="google-1",
            calendar_id="primary",
            event_id="event-" + title,
        )["id"]
    )


def _listed(rpc: Rpc) -> list[str]:
    listed = rpc.call(
        "calendar.list", {"start": "2026-10-09T00:00:00Z", "end": "2026-10-10T00:00:00Z"}
    )
    return [m["id"] for m in listed["meetings"]]


def _handled(database: Any) -> None:
    """Wait until brief delivery has taken every ready transcript."""
    end = time.monotonic() + HANG_GUARD
    events = "SELECT count(*), coalesce(sum(handled=0), 0) FROM brief_transcript_events"
    while (counts := database.execute(events).fetchone()) == (0, 0) or counts[1]:
        assert time.monotonic() < end, "brief delivery never took the transcript"
        time.sleep(0.05)


def test_a_recording_with_no_speech_gets_a_short_note_and_no_model_run(
    rpc: Rpc,
    client: TestClient,
    database: Any,
    fake_openai: FakeOpenAI,
    meeting_transcriber: FakeMeetingTranscriber,
) -> None:
    # Live 2026-10-18 a 13-second recording with an empty transcript got a full write-up.
    rpc.call("brief.configure", {"morning": False, "pre": False})
    meeting_transcriber.turns = []
    meeting_id = _record(rpc, client, "Acme check-in", _on_the_calendar(database, "Acme check-in"))

    doc = _documents(rpc, 1)[0]
    assert doc["kind"] == "post"
    assert doc["meeting_id"] == meeting_id
    body = rpc.call("document.get", {"id": doc["id"]})["document"]["body"]
    assert body == "No speech was captured in this recording, so there is nothing to write up."
    assert rpc.call("task.list", {"task_id": doc["task_id"]})["tasks"][0]["status"] == "completed"
    # The write-up reader never asks a model to read the note into parts.
    parts = database.execute(
        "SELECT state FROM write_up_parts WHERE write_up_id=?", (doc["id"],)
    ).fetchall()
    assert parts == [("failed",)]
    assert fake_openai.requests == []


def test_the_meeting_of_a_recording_with_no_speech_says_nobody_spoke(
    rpc: Rpc, client: TestClient, database: Any, meeting_transcriber: FakeMeetingTranscriber
) -> None:
    # Live 2026-11-03 twenty seconds of silence read "It's written up.": nothing said no_speech.
    rpc.call("brief.configure", {"morning": False, "pre": False})
    meeting_transcriber.turns = [{"at_sec": 0, "speaker": "Unknown speaker", "text": "  "}]
    meeting_id = _record(rpc, client, "Acme check-in", _on_the_calendar(database, "Acme check-in"))
    _documents(rpc, 1)

    read = rpc.call("meeting.get", {"meeting_id": meeting_id})
    assert read["recording"]["skipped"] == "no_speech"
    assert read["meeting"]["unwritten"] == "no_speech"


def test_a_stray_recording_gets_no_write_up_and_no_place_on_the_calendar(
    rpc: Rpc,
    client: TestClient,
    database: Any,
    fake_openai: FakeOpenAI,
    meeting_transcriber: FakeMeetingTranscriber,
) -> None:
    # Live 2026-11-17 two recordings started by mistake stayed on the Calendar at 12:04 am and
    # 12:05 am as "Unscheduled meeting", each with a write-up saying nobody spoke.
    rpc.call("brief.configure", {"morning": False, "pre": False})
    meeting_transcriber.turns = [{"at_sec": 0, "speaker": "Unknown speaker", "text": " "}]
    meeting_id = _record(rpc, client, "Unscheduled meeting")
    _handled(database)

    assert rpc.call("document.list")["documents"] == []
    assert meeting_id not in _listed(rpc)
    assert fake_openai.requests == []


def test_write_up_run_now_passes_over_a_stray_recording(
    rpc: Rpc,
    client: TestClient,
    database: Any,
    fake_openai: FakeOpenAI,
    meeting_transcriber: FakeMeetingTranscriber,
) -> None:
    # Run now writes up the latest recorded meeting again; a stray isn't one.
    rpc.call("brief.configure", {"morning": False, "pre": False, "post": False})
    meeting_transcriber.turns = []
    _record(rpc, client, "Unscheduled meeting")
    _handled(database)

    run = rpc.call("routine.run", {"routine_id": "brief:post"})

    assert (run["status"], run["said"]) == (
        "nothing",
        "You have no recorded meeting to write up yet.",
    )
    assert fake_openai.requests == []


def test_the_meeting_of_a_recording_atlas_couldnt_transcribe_says_it_couldnt_write_it_up(
    rpc: Rpc, client: TestClient, meeting_transcriber: FakeMeetingTranscriber
) -> None:
    # Live 2026-11-07 the day pane read "Not recorded" where the page said "Recorded, but Atlas
    # couldn't write it up."
    rpc.call("brief.configure", {"morning": False, "pre": False})
    meeting_transcriber.failing = True
    meeting_id = _record(rpc, client, "Broken audio call")

    end = time.monotonic() + HANG_GUARD
    while rpc.call("meeting.get", {"meeting_id": meeting_id})["recording"]["state"] != "failed":
        assert time.monotonic() < end, "the recording never failed"
        time.sleep(0.05)
    read = rpc.call("meeting.get", {"meeting_id": meeting_id})
    assert read["meeting"]["unwritten"] == "failed"
    listed = rpc.call(
        "calendar.list", {"start": "2026-10-09T00:00:00Z", "end": "2026-10-10T00:00:00Z"}
    )
    [meeting] = [m for m in listed["meetings"] if m["id"] == meeting_id]
    assert meeting["unwritten"] == "failed"


def test_a_recording_with_speech_still_gets_its_written_up_brief(
    rpc: Rpc, client: TestClient, fake_openai: FakeOpenAI
) -> None:
    rpc.call("brief.configure", {"morning": False, "pre": False})
    fake_openai.reply("Quote promised for Friday.")
    _record(rpc, client, "Buyer call")

    doc = _documents(rpc, 1)[0]
    assert doc["meeting_id"] in _listed(rpc)
    body = rpc.call("document.get", {"id": doc["id"]})["document"]["body"]
    assert body == "Quote promised for Friday."
    assert "Send the quote on Friday" in str(fake_openai.requests[-1])
    read = rpc.call("meeting.get", {"meeting_id": doc["meeting_id"]})
    assert read["recording"]["skipped"] is None
    assert read["meeting"]["unwritten"] is None
