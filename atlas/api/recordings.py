"""Bounded authenticated audio uploads and recoverable transcript processing, without write-ups."""

import asyncio
import hashlib
import logging
import os
import sqlite3
import subprocess
from collections.abc import Callable
from pathlib import Path
from typing import BinaryIO
from uuid import UUID

import yaml
from fastapi import FastAPI, HTTPException, Request

from atlas import paths
from atlas.api.contracts.meetings import RecordingUploadResult, TranscriptTurn
from atlas.one_off_tasks import OneOffTasks
from atlas.store import meetings
from atlas.voice.meeting_model import MeetingModelUnavailable
from atlas.voice.meeting_stt import MeetingTranscriber
from atlas.voice.vocabulary import meeting_words

logger = logging.getLogger(__name__)
MiB = 1024 * 1024
# The Mac and Windows record at 96 kbps: about nine and a half hours of a meeting.
MAX_AUDIO_BYTES = 400 * MiB


def audio_path(recording_id: str) -> Path:
    return paths.recordings_dir() / f"{UUID(recording_id)}.m4a"


class RecordingProcessor:
    """Audio is acknowledged only after atomic storage; interrupted processing resumes at launch."""

    def __init__(
        self, database: sqlite3.Connection, transcriber: MeetingTranscriber, one_offs: OneOffTasks
    ) -> None:
        self.database = database
        self.transcriber = transcriber
        self._one_offs = one_offs
        self._tasks: dict[str, asyncio.Task[None]] = {}
        self._uploading: set[str] = set()
        self._slots = asyncio.Semaphore(2)

    def recover(self) -> None:
        for recording_id in meetings.unfinished(self.database):
            if audio_path(recording_id).exists():
                self.start(recording_id)

    def start(self, recording_id: str) -> None:
        """Transcribe the recording as a one-off task, unless it is being transcribed; one that
        Forget everything cut off starts again once it has finished."""
        if recording_id not in self._tasks:
            task = self._one_offs.spawn(
                "transcript",
                self._transcribe(recording_id),
                again=lambda: self.start(recording_id),
            )
            self._tasks[recording_id] = task
            task.add_done_callback(lambda _: self._tasks.pop(recording_id, None))

    async def _transcribe(self, recording_id: str) -> None:
        async with self._slots:
            await self._process(recording_id)

    async def _process(self, recording_id: str) -> None:
        record = meetings.recording(self.database, recording_id)
        if not record:
            return
        if not meetings.set_recording(self.database, recording_id, "transcribing"):
            # Transcribed already, or moved on meanwhile: nothing to transcribe.
            return
        try:
            heard = await self.transcriber.transcribe(
                audio_path(recording_id),
                record["metadata"].get("speakers", []),
                record["metadata"].get("asides", []),
                keyterms=await self._words_of(record["meeting_id"]),
            )
            turns = [TranscriptTurn.model_validate(turn).model_dump() for turn in heard.turns]
            meetings.set_recording(
                self.database,
                recording_id,
                "ready",
                turns=turns,
                speaker_bleed=heard.speaker_bleed,
            )
        except asyncio.CancelledError:
            meetings.set_recording(self.database, recording_id, "pending")
            raise
        except Exception as error:
            logger.exception("Meeting transcription failed for %s", recording_id)
            problem = (
                f"{error} The audio is kept."
                if isinstance(error, MeetingModelUnavailable)
                else "Atlas couldn't transcribe this recording. The audio is kept; try again."
            )
            meetings.set_recording(
                self.database,
                recording_id,
                "failed",
                problem=problem,
            )

    async def _words_of(self, meeting_id: str) -> tuple[str, ...]:
        """The names said in the meeting (`vocabulary.meeting_words`); none when they can't be
        read, so the recording is still heard."""
        try:
            meeting = meetings.meeting(self.database, meeting_id) or {}
            return await asyncio.to_thread(meeting_words, meeting)
        except (
            OSError,
            sqlite3.Error,
            subprocess.SubprocessError,
            ValueError,
            yaml.YAMLError,
        ) as error:
            logger.warning("Transcribing meeting %s without its names: %r", meeting_id, error)
            return ()

    async def upload(self, request: Request, recording_id: str) -> RecordingUploadResult:
        record = meetings.recording(self.database, recording_id)
        if record is None:
            raise HTTPException(404, "Register the recording before uploading its audio.")
        if recording_id in self._uploading:
            raise HTTPException(409, "This recording is already uploading. Try again.")
        path = audio_path(recording_id)
        if path.exists():
            if record["state"] != "ready":
                self.start(recording_id)
            return RecordingUploadResult(recording_id=recording_id, stored=True)
        self._uploading.add(recording_id)
        staged = path.with_suffix(".partial")
        try:
            path.parent.mkdir(mode=0o700, parents=True, exist_ok=True)
            digest, size = hashlib.sha256(), 0
            with staged.open("wb") as file:
                os.chmod(staged, 0o600)
                async for chunk in request.stream():
                    size += len(chunk)
                    if size > MAX_AUDIO_BYTES:
                        raise HTTPException(
                            413, f"Meeting audio exceeds {MAX_AUDIO_BYTES // MiB} MiB."
                        )
                    await asyncio.to_thread(_keep, file, digest.update, chunk)
                await asyncio.to_thread(_sync, file)
            if not size or digest.hexdigest() != record["sha256"]:
                raise HTTPException(400, "The recording's checksum does not match its audio.")
            os.replace(staged, path)
            self.start(recording_id)
            return RecordingUploadResult(recording_id=recording_id, stored=True)
        finally:
            staged.unlink(missing_ok=True)
            self._uploading.discard(recording_id)


def _keep(file: BinaryIO, digest: Callable[[bytes], None], chunk: bytes) -> None:
    file.write(chunk)
    digest(chunk)


def _sync(file: BinaryIO) -> None:
    file.flush()
    os.fsync(file.fileno())


def add_recording_routes(app: FastAPI, processor: RecordingProcessor) -> None:
    @app.put("/recordings/{recording_id}/audio")
    async def upload(recording_id: UUID, request: Request) -> RecordingUploadResult:
        return await processor.upload(request, str(recording_id))
