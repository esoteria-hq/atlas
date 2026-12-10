"""Transcript export, speaker corrections and retries against retained recordings."""

from __future__ import annotations

import re
from typing import TYPE_CHECKING

from atlas.api.contracts.meetings import (
    RecordingChangeParams,
    RecordingParams,
    RecordingRegisterResult,
    SpeakerRenameParams,
    TranscriptDownloadResult,
)
from atlas.api.contracts.rpc import RpcErrorCode
from atlas.api.meeting_handlers import recording_view
from atlas.api.method_answers import rpc
from atlas.api.recordings import audio_path
from atlas.api.rpc_errors import RpcError
from atlas.store import meetings

if TYPE_CHECKING:
    from atlas.api.ws import RpcConnection


def require(connection: RpcConnection, recording_id: str) -> meetings.Json:
    record = meetings.recording(connection.database, recording_id)
    if record is None:
        raise RpcError(RpcErrorCode.INVALID_PARAMS, "Atlas cannot find this recording.")
    return record


def transcript_text(record: meetings.Json, title: str | None = None) -> str:
    meta = record["metadata"]
    lines = [title or meta["title"], meta["started_at"], ""]
    if meta.get("ended_by"):
        lines.append("This recording ended early or was stopped by Atlas; it may be partial.")
    if meta.get("capture_loss_ms") or meta.get("stalled_ms"):
        lines.append("The recorder lost audio; the transcript has gaps.")
    if meta.get("mic_silent"):
        lines.append("Your microphone was not captured; this is the other side of the call only.")
    for turn in record["turns"]:
        seconds = int(turn["at_sec"])
        stamp = f"{seconds // 3600:02d}:{seconds % 3600 // 60:02d}:{seconds % 60:02d}"
        lines.append(f"[{stamp}] {turn['speaker']}: {turn['text']}")
    return "\n".join(lines) + "\n"


async def download_transcript(
    connection: RpcConnection, params: RecordingParams
) -> TranscriptDownloadResult:
    record = require(connection, str(params.recording_id))
    if record["state"] != "ready":
        raise RpcError(RpcErrorCode.INVALID_PARAMS, "This transcript is not ready yet.")
    title = meetings.recording_title(connection.database, record)
    name = re.sub(r"[^\w .-]", "_", title)[:100].strip(" .") or "Meeting"
    return TranscriptDownloadResult(
        name=name + " transcript.txt", text=transcript_text(record, title)
    )


async def rename_speaker(
    connection: RpcConnection, params: SpeakerRenameParams
) -> RecordingRegisterResult:
    record = require(connection, str(params.recording_id))
    name = params.to_name.strip()
    if record["state"] != "ready" or not name or params.from_name == "You" or name == "You":
        raise RpcError(
            RpcErrorCode.INVALID_PARAMS,
            "Choose a speaker on a finished transcript; You is reserved for your microphone.",
        )
    if not any(t["speaker"] == params.from_name for t in record["turns"]):
        raise RpcError(RpcErrorCode.INVALID_PARAMS, "That speaker is not on this transcript.")
    turns = [
        {**t, "speaker": name if t["speaker"] == params.from_name else t["speaker"]}
        for t in record["turns"]
    ]
    meetings.set_recording(connection.database, record["id"], "ready", turns=turns, announce=False)
    record["turns"] = turns
    return RecordingRegisterResult(recording=recording_view(record))


async def retry_recording(
    connection: RpcConnection, params: RecordingParams
) -> RecordingRegisterResult:
    record = require(connection, str(params.recording_id))
    if record["state"] != "failed" or not audio_path(record["id"]).exists():
        raise RpcError(
            RpcErrorCode.INVALID_PARAMS,
            "There is no failed transcription with stored audio to retry.",
        )
    meetings.set_recording(connection.database, record["id"], "pending")
    connection.accounts.recordings.start(record["id"])
    record["state"], record["problem"] = "pending", None
    return RecordingRegisterResult(recording=recording_view(record))


TRANSCRIPT_ANSWERS = (
    rpc(
        "recording.retry",
        retry_recording,
        ("Retry failed transcription from retained audio, without recording the call again."),
        params=RecordingChangeParams,
    ),
    rpc(
        "transcript.download",
        download_transcript,
        ("A plain-text transcript with timestamps, speaker names and capture caveats."),
    ),
    rpc(
        "transcript.rename-speaker",
        rename_speaker,
        ("Correct a speaker name on every transcript turn, preserved in downloads and Page asks."),
    ),
)
