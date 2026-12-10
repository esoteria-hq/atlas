"""Screen and virtual-sink audio capture responses for `FakeCloudComputer`."""

import hashlib
from collections.abc import Callable
from typing import Any, Protocol

import httpx

from tests.fakes.fake_cloud_computer_files import answer

type Json = dict[str, Any]

CAPTURE_PATHS = frozenset(
    {
        "/computer/screenshot",
        "/computer/page-pdf",
        "/computer/record",
        "/computer/record/status",
        "/computer/record/resume",
        "/computer/record/stop",
        "/computer/audio",
        "/computer/audio/status",
        "/computer/audio/stop",
    }
)


class _CaptureHost(Protocol):
    recording_active: bool
    recording_paused: bool
    audio_active: bool

    @property
    def capture_started(self) -> Any: ...

    @property
    def audio_started(self) -> Any: ...

    @property
    def controls(self) -> Any: ...


def capture_response(
    host: _CaptureHost,
    path: str,
    body: Json,
    *,
    files: dict[str, bytes],
    recordings: dict[str, str | None],
    control: Callable[[str | None], Json],
) -> httpx.Response:
    """Answer `/computer/{screenshot,page-pdf,record*,audio*}` against scripted fake files."""
    is_audio = path.startswith("/computer/audio")
    prefix = (
        "downloads/audio-"
        if is_audio
        else "downloads/page-"
        if path == "/computer/page-pdf"
        else "downloads/screen-"
    )
    source = next((name for name in files if name.startswith(prefix)), None)
    if source is None:
        return answer(409, {"error": "No safe Screen output was scripted."})
    content = files[source]
    if path == "/computer/record":
        recordings[str(body["recording_id"])] = body.get("task_id")
        host.capture_started.set()
    elif path == "/computer/audio":
        recordings[str(body["recording_id"])] = body.get("task_id")
        host.audio_started.set()
    elif path in {
        "/computer/record/status",
        "/computer/record/stop",
        "/computer/record/resume",
        "/computer/audio/status",
        "/computer/audio/stop",
    }:
        recording_id = str(body["recording_id"])
        if recording_id in recordings and recordings[recording_id] != body.get("task_id"):
            return answer(404, {"error": "This task has no recording of that identity."})
    partial = path in {"/computer/record/stop", "/computer/audio/stop"}
    if partial or path == "/computer/record/resume":
        if is_audio:
            host.audio_active = False
        else:
            host.recording_active = host.recording_paused = False
    if not is_audio and host.recording_paused:
        # A frame it couldn't take safely gives the task to the user, as the service does.
        host.controls.switch(body.get("task_id"), "rep")  # allow-word: rep - the service's word
    active = host.audio_active if is_audio else host.recording_active
    paused = False if is_audio else host.recording_paused
    return answer(
        200,
        {
            "status": (
                "paused"
                if paused
                else "running"
                if active
                else "partial"
                if partial
                else "completed"
            ),
            "path": source,
            "size": len(content),
            "digest": hashlib.sha256(content).hexdigest(),
            "partial": partial,
            "detail": (
                "Audio capture stopped; captured audio was retained."
                if partial and is_audio
                else "Stopped; saved frames remain."
                if partial
                else None
            ),
            **(
                control(body.get("task_id"))
                if path.startswith(("/computer/record", "/computer/audio"))
                else {}
            ),
        },
    )
