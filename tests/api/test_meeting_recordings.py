"""Recorded meetings retain timed transcripts and their conversation after the calendar changes."""

import asyncio
import hashlib
import os
import uuid
from collections.abc import AsyncIterator, Callable, Coroutine
from contextlib import closing
from datetime import UTC, datetime
from typing import Any

import httpx
import pytest
from fastapi.testclient import TestClient

from atlas import paths
from atlas.api import recordings
from atlas.api.recordings import MAX_AUDIO_BYTES, MiB, RecordingProcessor, audio_path
from atlas.one_off_tasks import OneOffKind, OneOffTasks
from atlas.store import meetings
from atlas.store.db import connect
from tests.api.conftest import FakeMeetingTranscriber
from tests.api.google_accounts import connect_google
from tests.api.meeting_questions import ask_about_meeting
from tests.api.rpc import Rpc, RpcError
from tests.fakes.fake_google import FakeGoogle
from tests.fakes.fake_openai import FakeOpenAI, conversation
from tests.fakes.google_calendar import Event
from tests.store.rolodex_page_records import company, keep, person
from tests.waits import until


def test_recording_registration_keeps_the_meeting_identity(
    rpc: Rpc,
    browser: TestClient,
    fake_google: FakeGoogle,
) -> None:
    connect_google(rpc, browser, fake_google, "rep@example.com")
    fake_google.calendar("rep@example.com").add(
        Event(
            "call",
            "Buyer call",
            datetime(2026, 10, 10, 9, tzinfo=UTC),
            datetime(2026, 10, 10, 10, tzinfo=UTC),
        )
    )
    meeting = rpc.call(
        "calendar.list", {"start": "2026-10-10T00:00:00Z", "end": "2026-10-11T00:00:00Z"}
    )["meetings"][0]
    params: dict[str, Any] = {
        "recording_id": str(uuid.uuid4()),
        "meeting_id": meeting["id"],
        "title": "Buyer call",
        "started_at": "2026-10-10T09:00:00Z",
        "ended_at": "2026-10-10T10:00:00Z",
        "sha256": hashlib.sha256(b"audio").hexdigest(),
    }
    registered = rpc.call("recording.register", params)
    assert registered["recording"]["meeting_id"] == meeting["id"]
    assert rpc.call("recording.register", params) == registered
    assert rpc.call("meeting.get", {"meeting_id": meeting["id"]})["recording"]["state"] == "pending"


def test_meeting_chat_is_saved_and_not_listed_as_an_ordinary_chat(
    rpc: Rpc,
    browser: TestClient,
    fake_google: FakeGoogle,
    fake_openai: FakeOpenAI,
) -> None:
    connect_google(rpc, browser, fake_google, "rep@example.com")
    meeting = rpc.call(
        "calendar.create",
        {
            "title": "Buyer call",
            "start": "2026-10-10T09:00:00Z",
            "end": "2026-10-10T10:00:00Z",
            "agenda": "Discuss the revised quote",
        },
    )["meeting"]
    fake_openai.reply("Ask about the revised quote.")
    answer = ask_about_meeting(rpc, {"meeting_id": meeting["id"], "text": "What is on the agenda?"})
    assert answer["text"] == "Ask about the revised quote."
    assert rpc.call("meeting.history", {"meeting_id": meeting["id"]})["asks"] == [
        {"question": "What is on the agenda?", "answer": "Ask about the revised quote."}
    ]
    assert rpc.call("session.list")["sessions"] == []
    assert "Discuss the revised quote" in str(conversation(fake_openai.requests[-1]))


def register(rpc: Rpc, **more: Any) -> tuple[str, str]:
    recording_id = str(uuid.uuid4())
    recording = rpc.call(
        "recording.register",
        {
            "recording_id": recording_id,
            "title": "Unscheduled buyer call",
            "started_at": "2026-10-10T09:00:00Z",
            "ended_at": "2026-10-10T10:00:00Z",
            "sha256": hashlib.sha256(b"audio").hexdigest(),
            "mic_silent": True,
            **more,
        },
    )["recording"]
    return recording_id, recording["meeting_id"]


def settled(rpc: Rpc, meeting_id: str) -> dict[str, Any]:
    def finished() -> dict[str, Any] | None:
        record = rpc.call("meeting.get", {"meeting_id": meeting_id})["recording"]
        return record if record["state"] in ("ready", "failed") else None

    return until(finished)


def test_a_meeting_is_heard_listening_for_its_peoples_names(
    client: TestClient,
    rpc: Rpc,
    browser: TestClient,
    fake_google: FakeGoogle,
    meeting_transcriber: FakeMeetingTranscriber,
) -> None:
    connect_google(rpc, browser, fake_google, "user@example.com")
    keep(
        company("Acme Corp"),
        person("Priya Shah", "priya@acme.com", company="companies/acme-corp"),
    )
    fake_google.calendar("user@example.com").add(
        Event(
            "call",
            "Buyer call",
            datetime(2026, 10, 10, 9, tzinfo=UTC),
            datetime(2026, 10, 10, 10, tzinfo=UTC),
            attendees=[("priya@acme.com", "accepted"), ("someone@elsewhere.io", "accepted")],
        )
    )
    meeting = rpc.call(
        "calendar.list", {"start": "2026-10-10T00:00:00Z", "end": "2026-10-11T00:00:00Z"}
    )["meetings"][0]
    recording_id, meeting_id = register(rpc, meeting_id=meeting["id"])

    assert client.put(f"/recordings/{recording_id}/audio", content=b"audio").status_code == 200

    assert settled(rpc, meeting_id)["state"] == "ready"
    [heard] = meeting_transcriber.keyterms
    assert heard[:2] == ["Priya Shah", "Acme Corp"]
    assert "someone@elsewhere.io" not in heard


@pytest.mark.parametrize(
    "settings", ["voice: on\n", "voice:\n  keyterms: 5\n"], ids=["not a section", "not a list"]
)
def test_a_meeting_is_heard_for_its_people_whatever_config_yaml_says_of_keyterms(
    client: TestClient,
    rpc: Rpc,
    browser: TestClient,
    fake_google: FakeGoogle,
    meeting_transcriber: FakeMeetingTranscriber,
    settings: str,
) -> None:
    recording_id, meeting_id = register(
        rpc, meeting_id=a_meeting_with_priya(rpc, browser, fake_google)
    )
    paths.config_file().write_text(settings)

    assert client.put(f"/recordings/{recording_id}/audio", content=b"audio").status_code == 200

    assert settled(rpc, meeting_id)["state"] == "ready"
    assert meeting_transcriber.keyterms == [["Priya Shah", "Acme Corp"]]


def test_a_recording_resumed_at_launch_is_heard_though_config_yaml_cant_be_parsed(
    rpc: Rpc,
    browser: TestClient,
    fake_google: FakeGoogle,
    meeting_transcriber: FakeMeetingTranscriber,
) -> None:
    recording_id, _ = register(rpc, meeting_id=a_meeting_with_priya(rpc, browser, fake_google))
    audio_path(recording_id).parent.mkdir(parents=True, exist_ok=True)
    audio_path(recording_id).write_bytes(b"audio")
    paths.config_file().write_text("voice:\n  keyterms: [Esoteria Atlas\n")

    assert resumed_at_launch(recording_id, meeting_transcriber) == "ready"
    assert meeting_transcriber.keyterms == [[]]


def test_a_meeting_is_still_heard_when_the_rolodex_cant_be_read(
    client: TestClient,
    rpc: Rpc,
    browser: TestClient,
    fake_google: FakeGoogle,
    meeting_transcriber: FakeMeetingTranscriber,
) -> None:
    recording_id, meeting_id = register(
        rpc, meeting_id=a_meeting_with_priya(rpc, browser, fake_google)
    )
    paths.rolodex_index().unlink()
    paths.rolodex_index().mkdir()

    assert client.put(f"/recordings/{recording_id}/audio", content=b"audio").status_code == 200

    assert settled(rpc, meeting_id)["state"] == "ready"
    assert meeting_transcriber.keyterms == [[]]


def resumed_at_launch(recording_id: str, transcriber: FakeMeetingTranscriber) -> str:
    """The recording's state once the engine's launch has transcribed what it left unfinished."""

    async def launch() -> str:
        one_offs = _Started()
        with closing(connect()) as database:
            RecordingProcessor(database, transcriber, one_offs).recover()
            await asyncio.gather(*one_offs.started)
            record = meetings.recording(database, recording_id)
        assert record
        return str(record["state"])

    return asyncio.run(launch())


def a_meeting_with_priya(rpc: Rpc, browser: TestClient, fake_google: FakeGoogle) -> str:
    """A calendar meeting whose attendee Priya Shah has a Rolodex page."""
    connect_google(rpc, browser, fake_google, "user@example.com")
    keep(
        company("Acme Corp"),
        person("Priya Shah", "priya@acme.com", company="companies/acme-corp"),
    )
    fake_google.calendar("user@example.com").add(
        Event(
            "call",
            "Buyer call",
            datetime(2026, 10, 10, 9, tzinfo=UTC),
            datetime(2026, 10, 10, 10, tzinfo=UTC),
            attendees=[("priya@acme.com", "accepted")],
        )
    )
    return str(
        rpc.call("calendar.list", {"start": "2026-10-10T00:00:00Z", "end": "2026-10-11T00:00:00Z"})[
            "meetings"
        ][0]["id"]
    )


def test_audio_upload_transcript_download_rename_and_meeting_grounding(
    client: TestClient,
    browser: TestClient,
    rpc: Rpc,
    meeting_transcriber: FakeMeetingTranscriber,
    fake_openai: FakeOpenAI,
) -> None:
    recording_id, meeting_id = register(rpc)
    url = f"/recordings/{recording_id}/audio"
    assert browser.put(url, content=b"audio").status_code == 401
    assert client.put(url, content=b"corrupt").status_code == 400
    assert not meeting_transcriber.calls
    assert client.put(url, content=b"audio").json()["stored"] is True
    record = settled(rpc, meeting_id)
    assert record["state"] == "ready"
    assert record["turns"] == [
        {"at_sec": 12.5, "speaker": "Speaker 1", "text": "Send the quote on Friday."}
    ]
    assert client.put(url, content=b"audio").status_code == 200
    assert meeting_transcriber.calls == [b"audio"]
    rpc.call(
        "transcript.rename-speaker",
        {"recording_id": recording_id, "from_name": "Speaker 1", "to_name": "Buyer"},
    )
    download = rpc.call("transcript.download", {"recording_id": recording_id})
    assert download["name"].endswith(".txt")
    assert "[00:00:12] Buyer: Send the quote on Friday." in download["text"]
    assert "microphone" in download["text"].lower()
    fake_openai.reply("The buyer asked for the quote on Friday.")
    ask_about_meeting(rpc, {"meeting_id": meeting_id, "text": "When is the quote due?"})
    assert "Send the quote on Friday" in str(conversation(fake_openai.requests[-1]))
    assert (
        rpc.call("meeting.history", {"meeting_id": meeting_id})["asks"][0]["question"]
        == "When is the quote due?"
    )


def test_when_the_rep_talked_to_atlas_reaches_the_transcription(
    client: TestClient, rpc: Rpc, meeting_transcriber: FakeMeetingTranscriber
) -> None:
    asides = [{"start": 61.0, "end": 64.5}]
    recording_id, meeting_id = register(rpc, asides=asides)
    assert client.put(f"/recordings/{recording_id}/audio", content=b"audio").json()["stored"]
    assert settled(rpc, meeting_id)["state"] == "ready"
    assert meeting_transcriber.asides == [asides]


def test_a_recording_whose_mic_heard_the_speakers_says_so_on_its_meeting(
    client: TestClient, rpc: Rpc, meeting_transcriber: FakeMeetingTranscriber
) -> None:
    on_headphones, headphones_meeting = register(rpc)
    assert client.put(f"/recordings/{on_headphones}/audio", content=b"audio").json()["stored"]
    assert settled(rpc, headphones_meeting)["speaker_bleed"] is False

    meeting_transcriber.speaker_bleed = True
    on_speakers, speakers_meeting = register(rpc, sha256=hashlib.sha256(b"bleed").hexdigest())
    assert client.put(f"/recordings/{on_speakers}/audio", content=b"bleed").json()["stored"]
    assert settled(rpc, speakers_meeting)["speaker_bleed"] is True

    rpc.call(
        "transcript.rename-speaker",
        {"recording_id": on_speakers, "from_name": "Speaker 1", "to_name": "Buyer"},
    )
    assert rpc.call("meeting.get", {"meeting_id": speakers_meeting})["recording"]["speaker_bleed"]


def test_failed_transcription_keeps_audio_and_can_retry(
    client: TestClient,
    rpc: Rpc,
    meeting_transcriber: FakeMeetingTranscriber,
) -> None:
    recording_id, meeting_id = register(rpc)
    meeting_transcriber.failing = True
    assert client.put(f"/recordings/{recording_id}/audio", content=b"audio").status_code == 200
    assert settled(rpc, meeting_id)["state"] == "failed"
    meeting_transcriber.failing = False
    rpc.call("recording.retry", {"recording_id": recording_id})
    assert settled(rpc, meeting_id)["state"] == "ready"
    assert meeting_transcriber.calls == [b"audio", b"audio"]


def test_bad_transcript_stays_retryable_instead_of_breaking_meeting_reads(
    client: TestClient,
    rpc: Rpc,
    meeting_transcriber: FakeMeetingTranscriber,
) -> None:
    recording_id, meeting_id = register(rpc)
    meeting_transcriber.turns = [{"at_sec": -1, "speaker": "Speaker 1", "text": "Invalid timing"}]
    assert client.put(f"/recordings/{recording_id}/audio", content=b"audio").status_code == 200
    assert settled(rpc, meeting_id)["state"] == "failed"


def test_remote_speaker_cannot_be_renamed_to_the_reps_mic(rpc: Rpc, client: TestClient) -> None:
    recording_id, meeting_id = register(rpc)
    client.put(f"/recordings/{recording_id}/audio", content=b"audio")
    assert settled(rpc, meeting_id)["state"] == "ready"
    with pytest.raises(RpcError, match="-32602"):
        rpc.call(
            "transcript.rename-speaker",
            {
                "recording_id": recording_id,
                "from_name": "Speaker 1",
                "to_name": "You",
            },
        )


def _loop_running() -> bool:
    try:
        asyncio.get_running_loop()
    except RuntimeError:
        return False
    return True


def test_storing_the_audio_writes_and_syncs_it_off_the_event_loop(
    client: TestClient, rpc: Rpc, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Writing and syncing up to 400 MiB on the loop would stall every chat meanwhile."""
    on_loop: list[bool] = []
    real_fsync = os.fsync

    def fsync(descriptor: int) -> None:
        on_loop.append(_loop_running())
        real_fsync(descriptor)

    monkeypatch.setattr(os, "fsync", fsync)
    recording_id, _ = register(rpc)

    assert client.put(f"/recordings/{recording_id}/audio", content=b"audio").json()["stored"]
    assert on_loop == [False]


class _Started(OneOffTasks):
    """One-off tasks that keep what they started, for a test to wait on."""

    def __init__(self) -> None:
        super().__init__()
        self.started: list[asyncio.Task[Any]] = []

    def spawn[T](
        self,
        kind: OneOffKind,
        work: Coroutine[Any, Any, T],
        *,
        again: Callable[[], object] | None = None,
    ) -> asyncio.Task[T]:
        task = super().spawn(kind, work, again=again)
        self.started.append(task)
        return task


def test_a_transcript_already_ready_is_not_transcribed_again(
    client: TestClient, rpc: Rpc, meeting_transcriber: FakeMeetingTranscriber
) -> None:
    recording_id, meeting_id = register(rpc)
    assert client.put(f"/recordings/{recording_id}/audio", content=b"audio").status_code == 200
    ready = settled(rpc, meeting_id)
    assert ready["state"] == "ready" and meeting_transcriber.calls == [b"audio"]

    async def started_again() -> None:
        # A start that comes once the transcript is in (one left queued behind the others, or
        # started again after Forget everything cut it off).
        one_offs = _Started()
        with closing(connect()) as database:
            RecordingProcessor(database, meeting_transcriber, one_offs).start(recording_id)
            await asyncio.gather(*one_offs.started)

    asyncio.run(started_again())

    assert meeting_transcriber.calls == [b"audio"]
    assert rpc.call("meeting.get", {"meeting_id": meeting_id})["recording"] == ready


def test_the_upload_limit_holds_a_long_meeting_at_96_kbps() -> None:
    """96 kbps is 12 kB a second, so 400 MiB holds about 9.7 hours of a meeting."""
    assert 400 * MiB == MAX_AUDIO_BYTES


def test_audio_up_to_the_limit_is_stored_and_a_byte_more_is_refused(
    client: TestClient, rpc: Rpc, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(recordings, "MAX_AUDIO_BYTES", MiB)
    at_limit, over = bytes(MiB), bytes(MiB + 1)
    stored_id, meeting_id = register(rpc, sha256=hashlib.sha256(at_limit).hexdigest())
    refused_id, _ = register(rpc, sha256=hashlib.sha256(over).hexdigest())

    stored = client.put(f"/recordings/{stored_id}/audio", content=at_limit)
    refused = client.put(f"/recordings/{refused_id}/audio", content=over)

    assert stored.json() == {"recording_id": stored_id, "stored": True}
    assert settled(rpc, meeting_id)["state"] == "ready"
    assert refused.status_code == 413
    assert refused.json()["detail"] == "Meeting audio exceeds 1 MiB."
    assert not audio_path(refused_id).exists()


def test_an_upload_over_the_limit_is_refused_before_the_rest_of_it_is_read(
    client: TestClient, rpc: Rpc, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(recordings, "MAX_AUDIO_BYTES", MiB)
    recording_id, _ = register(rpc)
    quarter = MiB // 4
    sent: list[int] = []

    async def body() -> AsyncIterator[bytes]:
        for _ in range(40):
            sent.append(quarter)
            yield bytes(quarter)

    async def put() -> httpx.Response:
        transport = httpx.ASGITransport(app=client.app)
        async with httpx.AsyncClient(
            transport=transport, base_url="http://testserver", headers=client.headers
        ) as streaming:
            return await streaming.put(f"/recordings/{recording_id}/audio", content=body())

    assert client.portal is not None
    refused = client.portal.call(put)

    assert refused.status_code == 413
    assert sum(sent) == MiB + quarter, "the upload read past the chunk that crossed the limit"
