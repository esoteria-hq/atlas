"""A recording the rep sends in chat: up to 200 MB, heard the first time Atlas reads it (one
channel, its real media type), the transcript kept with the file for the chat and gone with it,
and never a meeting (.scratch/working-files/issues/10-audio-files-become-transcripts.md)."""

import base64
import json
from collections.abc import AsyncIterable
from contextlib import closing
from typing import Any

import pytest

from atlas.integrations.deepgram import ListenFailed, Transcript, Turn
from atlas.store import meetings, message_files
from atlas.store.db import connect
from tests.api.conftest import FakeMeetingTranscriber
from tests.api.message_uploads import upload
from tests.api.rpc import Rpc, RpcError
from tests.api.test_ws_message_files import send
from tests.fakes.fake_openai import FakeOpenAI, ToolCall, conversation

type Json = dict[str, Any]

MB = 1024 * 1024
CALL = Transcript(
    (
        Turn(1.4, "Speaker 1", "Thanks for joining."),
        Turn(83.2, "Speaker 2", "The price is too high for this quarter."),
    ),
    seconds=95.7,
)


class FakeTranscriber:
    """Hears whatever it's sent as `transcript`, recording each recording and its media type."""

    def __init__(self) -> None:
        self.heard: list[tuple[bytes, str]] = []
        # What each recording was named by in Deepgram's log line.
        self.about: list[str | None] = []
        self.transcript = CALL
        self.failing: str | None = None

    async def transcribe(
        self, audio: AsyncIterable[bytes], media_type: str, *, about: str | None = None
    ) -> Transcript:
        self.heard.append((b"".join([chunk async for chunk in audio]), media_type))
        self.about.append(about)
        if self.failing:
            raise ListenFailed(self.failing)
        return self.transcript


@pytest.fixture
def transcriber() -> FakeTranscriber:
    return FakeTranscriber()


@pytest.fixture
def app_options(transcriber: FakeTranscriber) -> dict[str, Any]:
    return {"transcriber": transcriber}


def reads(fake_openai: FakeOpenAI) -> dict[str, Json]:
    """Every ReadMessageFile result the model was sent, by its call's id."""
    return {
        item["call_id"]: json.loads(item["output"])
        for item in conversation(fake_openai.requests[-1])
        if item.get("type") == "function_call_output"
    }


def ask_twice(fake_openai: FakeOpenAI, rpc: Rpc, session: str, file_id: str) -> dict[str, Json]:
    """The rep sends the recording and asks; Atlas reads it, then reads it again a turn later."""
    fake_openai.reply(ToolCall("ReadMessageFile", {"file_id": file_id}, call_id="read-1"))
    fake_openai.reply("They said the price is too high.")
    send(rpc, session, "What did they object to?", [file_id])
    fake_openai.reply(ToolCall("ReadMessageFile", {"file_id": file_id}, call_id="read-2"))
    fake_openai.reply("Speaker 2, at 1:23.")
    send(rpc, session, "Who said it, and when?", [])
    return reads(fake_openai)


def test_a_recording_is_heard_once_with_its_media_type_and_read_as_who_said_what(
    fake_openai: FakeOpenAI, rpc: Rpc, transcriber: FakeTranscriber
) -> None:
    session = rpc.call("session.create")["session_id"]
    audio = b"\x00\x00\x00\x20ftypM4A audio"
    # Safari and Finder name an M4A audio/x-m4a; Atlas keeps it as audio/mp4.
    call = upload(rpc, session, "Acme call.m4a", audio, "audio/x-m4a", chunk=MB)

    read = ask_twice(fake_openai, rpc, session, call)

    assert transcriber.heard == [(audio, "audio/mp4")]
    # Its listening line names the file by its id, never its contents.
    assert transcriber.about == [call]
    named = json.dumps(conversation(fake_openai.requests[0]))
    assert "Acme call.m4a (Audio, 1 KB" in named
    for each in ("read-1", "read-2"):
        assert read[each]["type"] == "Audio"
        assert read[each]["text"] == (
            "Speaker 1 (0:00:01): Thanks for joining.\n"
            "Speaker 2 (0:01:23): The price is too high for this quarter."
        )
        assert (read[each]["length"], read[each]["speakers"]) == ("0:01:35", 2)
        assert read[each]["message"] == "Heard Acme call.m4a: 0:01:35, 2 speakers."


def test_a_long_transcript_is_kept_whole_for_the_chat_its_start_and_end_shown(
    fake_openai: FakeOpenAI, rpc: Rpc, transcriber: FakeTranscriber
) -> None:
    said = "We need a lower price before the quarter closes, and legal must see the terms first."
    transcriber.transcript = Transcript(
        tuple(Turn(n * 30.0, f"Speaker {n % 2 + 1}", said) for n in range(600)), seconds=18_000
    )
    session = rpc.call("session.create")["session_id"]
    call = upload(rpc, session, "call.mp3", b"ID3 audio", "audio/mpeg")

    read = ask_twice(fake_openai, rpc, session, call)["read-1"]

    assert read["saved_as"].startswith("saved/")
    assert read["text"].startswith(f"Speaker 1 (0:00:00): {said}\nSpeaker 2 (0:00:30): ")
    assert read["text"].endswith(f"Speaker 2 (4:59:30): {said}")
    assert "left out here" in read["text"]
    assert read["length"] == "5:00:00"
    assert read["message"].endswith("It is long, so its start and end are here.")
    middle = {"path": read["saved_as"], "offset": 301, "limit": 1}
    fake_openai.reply(ToolCall("Read", middle, call_id="middle"))
    fake_openai.reply("Every line is there.")
    send(rpc, session, "What was said half way?", [])
    assert f"301|Speaker 1 (2:30:00): {said}" in json.dumps(reads(fake_openai)["middle"])


def test_a_recording_deepgram_couldnt_hear_says_why_and_is_heard_again_next_time(
    fake_openai: FakeOpenAI, rpc: Rpc, transcriber: FakeTranscriber
) -> None:
    transcriber.failing = (
        "Atlas's transcription is busy listening to other audio. Try again in a minute."
    )
    session = rpc.call("session.create")["session_id"]
    call = upload(rpc, session, "call.wav", b"RIFF audio", "audio/wav")
    fake_openai.reply(ToolCall("ReadMessageFile", {"file_id": call}, call_id="read-1"))
    fake_openai.reply("Deepgram was busy.")
    send(rpc, session, "What did they say?", [call])
    assert reads(fake_openai)["read-1"]["error"] == transcriber.failing

    transcriber.failing = None
    read = ask_twice(fake_openai, rpc, session, call)

    assert read["read-2"]["speakers"] == 2
    assert len(transcriber.heard) == 2


def test_deleting_the_chat_deletes_the_transcript_kept_with_its_recording(
    fake_openai: FakeOpenAI, rpc: Rpc
) -> None:
    session = rpc.call("session.create")["session_id"]
    call = upload(rpc, session, "call.ogg", b"OggS audio", "audio/ogg")
    ask_twice(fake_openai, rpc, session, call)
    with closing(connect()) as database:
        file = message_files.in_session(database, session, call)
        assert file is not None
        assert message_files.transcript_of(database, file) is not None

        rpc.call("session.delete", {"session_id": session})

        assert message_files.transcript_of(database, file) is None


def test_a_recording_sent_in_chat_is_never_a_meeting(
    fake_openai: FakeOpenAI, rpc: Rpc, meeting_transcriber: FakeMeetingTranscriber
) -> None:
    session = rpc.call("session.create")["session_id"]
    call = upload(rpc, session, "call.flac", b"fLaC audio", "audio/flac")

    ask_twice(fake_openai, rpc, session, call)

    assert meeting_transcriber.calls == []
    with closing(connect()) as database:
        assert meetings.retained(database) == []


def test_a_30_mb_recording_is_taken_and_a_30_mb_picture_refused(
    fake_openai: FakeOpenAI, rpc: Rpc
) -> None:
    session = rpc.call("session.create")["session_id"]

    call = upload(rpc, session, "call.mp3", bytes(30 * MB), "audio/mpeg", chunk=MB)
    fake_openai.reply("It's a long call.")
    send(rpc, session, "Here's the call.", [call])

    assert "call.mp3 (Audio, 30.0 MB" in json.dumps(conversation(fake_openai.requests[0]))
    photo = {"session_id": session, "name": "photo.png", "media_type": "image/png"}
    with pytest.raises(RpcError, match="photo.png is over 25 MB"):
        rpc.call("message_file.start", {**photo, "size": 30 * MB})


def test_a_long_recording_plays_back_a_part_at_a_time(rpc: Rpc) -> None:
    session = rpc.call("session.create")["session_id"]
    audio = bytes(range(256)) * (5 * 1024)
    call = upload(rpc, session, "call.mp3", audio, "audio/mpeg", chunk=MB)

    first = rpc.call("message_file.read", {"session_id": session, "file_id": call})
    rest = rpc.call(
        "message_file.read",
        {"session_id": session, "file_id": call, "offset": first["next_offset"]},
    )

    assert (first["next_offset"], first["eof"]) == (MB, False)
    assert (rest["next_offset"], rest["eof"]) == (len(audio), True)
    assert base64.b64decode(first["data"]) + base64.b64decode(rest["data"]) == audio
    assert first["digest"] == rest["digest"]
