"""Requested capture starts plus artifact-only status/Stop, usable after task execution stops."""

import asyncio

from fastapi import FastAPI

from cloud_computer.browser import NotAllowed
from cloud_computer.captures import Captures
from cloud_computer.contracts import (
    AudioCaptureRequest,
    CaptureResult,
    PagePdfRequest,
    RecordingRequest,
    RecordingStatusRequest,
    ScreenshotRequest,
)


def add_capture_routes(app: FastAPI, captures: Captures) -> None:
    @app.post("/computer/screenshot")
    async def screenshot(request: ScreenshotRequest) -> CaptureResult:
        if request.task_id is None:
            raise NotAllowed("Choose a task-owned Linux display.")
        return await captures.screenshot(
            request.task_id, request.epoch, request.folder, whole_page=request.whole_page
        )

    @app.post("/computer/page-pdf")
    async def page_pdf(request: PagePdfRequest) -> CaptureResult:
        if request.task_id is None:
            raise NotAllowed("Choose the task whose browser page to print.")
        return await captures.page_pdf(
            request.task_id, request.epoch, request.folder, landscape=request.landscape
        )

    @app.post("/computer/record")
    async def record(request: RecordingRequest) -> CaptureResult:
        return captures.start(request)

    @app.post("/computer/record/resume")
    async def resume(request: RecordingStatusRequest) -> CaptureResult:
        return captures.resume(request)

    @app.post("/computer/record/status")
    async def status(request: RecordingStatusRequest) -> CaptureResult:
        return await asyncio.to_thread(captures.status, request)

    @app.post("/computer/record/stop")
    async def stop(request: RecordingStatusRequest) -> CaptureResult:
        return await captures.stop(request)

    _add_audio_routes(app, captures)


def _add_audio_routes(app: FastAPI, captures: Captures) -> None:
    @app.post("/computer/audio")
    async def capture_audio(request: AudioCaptureRequest) -> CaptureResult:
        return captures.start_audio(request)

    @app.post("/computer/audio/status")
    async def audio_status(request: RecordingStatusRequest) -> CaptureResult:
        return await asyncio.to_thread(captures.status, request)

    @app.post("/computer/audio/stop")
    async def audio_stop(request: RecordingStatusRequest) -> CaptureResult:
        return await captures.stop(request)
