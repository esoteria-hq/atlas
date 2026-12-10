"""Requested guarded Screen deliverables; each frame is fenced and recordings retain partials."""

import asyncio
import base64
import hashlib
import json
import os
from pathlib import Path

from cloud_computer.audio_capture import (
    AudioCaptureOptions,
    active_audio_sink,
    audio_capture_fd_arguments,
    stop_audio_process,
    valid_audio,
)
from cloud_computer.browser import BrowserRefusal, NotAllowed
from cloud_computer.browsers import Browsers
from cloud_computer.capture_video import encoder_arguments, valid_video
from cloud_computer.computer import Computer
from cloud_computer.contracts import (
    AudioCaptureRequest,
    CaptureResult,
    ControlState,
    RecordingRequest,
    RecordingStatusRequest,
)
from cloud_computer.contracts_base import DOWNLOADS
from cloud_computer.files import Conflict, FileRefusal, NoSuchFile
from cloud_computer.screen import ControlHeld
from cloud_computer.storage import Storage
from cloud_computer.workspaces import Workspaces


class Captures:
    def __init__(
        self, data: Path, browsers: Browsers, computer: Computer, workspaces: Workspaces
    ) -> None:
        self._records = data / "captures"
        self._records.mkdir(exist_ok=True, mode=0o700)
        self._browsers, self._computer, self._workspaces = browsers, computer, workspaces
        self._storage = Storage(data)
        self._active: dict[str, asyncio.Task[None]] = {}
        self._requests: dict[str, RecordingRequest | AudioCaptureRequest] = {}

    @property
    def active(self) -> bool:
        return any(
            self._browsers.control(request.task_id).holder == "atlas"
            and (record := self._read(identity)) is not None
            and record["status"] == "running"
            for identity, request in self._requests.items()
            if identity in self._active
        )

    async def frame(self, task_id: str, epoch: int | None, *, whole_page: bool = False) -> bytes:
        async with self._browsers.select(task_id, create=False) as owner:
            if owner.display is None:
                raise NotAllowed("Capture requires a task-owned Linux display.")
            async with owner.control.automation(), owner.mutex:
                self._browsers.leases.validate(task_id, epoch, browser=True)
                if whole_page:
                    page = await owner.browser.picture(whole_page=True)
                    picture = base64.b64decode(page.jpeg)
                else:
                    await owner.browser.check_capture()
                    picture = await self._computer.capture(owner.display)
                    await owner.browser.check_capture()
                self._browsers.leases.validate(task_id, epoch, browser=True)
                return picture

    def _output(
        self,
        task_id: str,
        folder: str | None,
        identity: str,
        suffix: str,
        *,
        stem: str = "screen",
    ) -> tuple[int, str]:
        if folder is None:
            root, named = self._workspaces.folder(task_id, DOWNLOADS), DOWNLOADS
        else:
            root, named = self._workspaces.downloads()
        parent = os.open(root, os.O_RDONLY | os.O_DIRECTORY | os.O_NOFOLLOW)
        name = f"{stem}-{hashlib.sha256(identity.encode()).hexdigest()[:24]}.{suffix}"
        try:
            descriptor = os.open(
                name, os.O_WRONLY | os.O_CREAT | os.O_EXCL | os.O_NOFOLLOW, 0o660, dir_fd=parent
            )
        finally:
            os.close(parent)
        return descriptor, f"{named}/{name}"

    async def screenshot(
        self, task_id: str, epoch: int | None, folder: str | None, *, whole_page: bool = False
    ) -> CaptureResult:
        picture = await self.frame(task_id, epoch, whole_page=whole_page)
        self._storage.admit(len(picture))
        descriptor, path = self._output(task_id, folder, os.urandom(16).hex(), "jpg")
        with os.fdopen(descriptor, "wb") as stream:
            stream.write(picture)
            stream.flush()
            os.fsync(stream.fileno())
        return CaptureResult(
            status="completed",
            epoch=self._browsers.leases.artifact_epoch(task_id),
            path=path,
            size=len(picture),
            digest=hashlib.sha256(picture).hexdigest(),
        )

    async def page_pdf(
        self, task_id: str, epoch: int | None, folder: str | None, *, landscape: bool = False
    ) -> CaptureResult:
        async with (
            self._browsers.select(task_id, create=False) as owner,
            owner.control.automation(),
            owner.mutex,
        ):
            self._browsers.leases.validate(task_id, epoch, browser=True)
            printed = await owner.browser.pdf(landscape=landscape)
            self._browsers.leases.validate(task_id, epoch, browser=True)
        self._storage.admit(len(printed))
        descriptor, path = self._output(task_id, folder, os.urandom(16).hex(), "pdf", stem="page")
        with os.fdopen(descriptor, "wb") as stream:
            stream.write(printed)
            stream.flush()
            os.fsync(stream.fileno())
        return CaptureResult(
            status="completed",
            epoch=self._browsers.leases.artifact_epoch(task_id),
            path=path,
            size=len(printed),
            digest=hashlib.sha256(printed).hexdigest(),
        )

    def start_audio(self, request: AudioCaptureRequest) -> CaptureResult:
        if request.task_id is None:
            raise NotAllowed("Audio capture requires a task identity.")
        sink = active_audio_sink()
        if sink is None:
            raise NotAllowed("Audio capture requires an active virtual audio sink.")
        previous = self._read(request.recording_id)
        fingerprint = hashlib.sha256(
            request.model_dump_json(exclude={"epoch"}).encode()
        ).hexdigest()
        if previous:
            if previous["fingerprint"] != fingerprint:
                raise Conflict("This recording identity belongs to different work.")
            return self.status(
                RecordingStatusRequest.model_validate(request.model_dump(), extra="ignore")
            )
        if len(self._active) >= 4:
            raise Conflict("Four recordings are already active. Wait for one to finish.")
        self._storage.admit()
        descriptor, path = self._output(
            request.task_id, request.folder, request.recording_id, request.format, stem="audio"
        )
        record: dict[str, object] = {
            "fingerprint": fingerprint,
            "kind": "audio",
            "task_id": request.task_id,
            "folder": request.folder,
            "status": "running",
            "path": path,
            "size": 0,
            "digest": None,
            "partial": False,
            "detail": None,
        }
        try:
            self._save(request.recording_id, record)
            job = asyncio.create_task(self._run_audio(request, record, descriptor, sink.monitor))
        except BaseException:
            os.close(descriptor)
            raise
        self._active[request.recording_id] = job
        self._requests[request.recording_id] = request

        def finished(completed: asyncio.Task[None]) -> None:
            self._active.pop(request.recording_id, None)
            self._requests.pop(request.recording_id, None)
            if not record.get("_started", False):
                os.close(descriptor)
                record.update(
                    status="failed", path=None, detail="Stopped before audio capture started."
                )
                self._save(request.recording_id, record)
            if not completed.cancelled():
                completed.exception()

        job.add_done_callback(finished)
        return self._answer(record)

    async def _run_audio(
        self,
        request: AudioCaptureRequest,
        record: dict[str, object],
        descriptor: int,
        monitor: str,
    ) -> None:
        record["_started"] = True
        process: asyncio.subprocess.Process | None = None
        try:
            argv = audio_capture_fd_arguments(
                monitor,
                request.seconds,
                descriptor,
                options=AudioCaptureOptions(
                    audio_format=request.format,
                    max_bytes=request.max_bytes,
                    silence_seconds=request.silence_seconds,
                ),
            )
            launch = asyncio.create_task(
                asyncio.create_subprocess_exec(
                    *argv,
                    stdin=asyncio.subprocess.DEVNULL,
                    stdout=asyncio.subprocess.DEVNULL,
                    stderr=asyncio.subprocess.DEVNULL,
                    pass_fds=(descriptor,),
                )
            )
            try:
                process = await asyncio.shield(launch)
            except asyncio.CancelledError:
                process = await launch
                raise
            assert process is not None
            while process.returncode is None:
                self._storage.admit()
                try:
                    await asyncio.wait_for(process.wait(), 0.5)
                except TimeoutError:
                    continue
            record["status"] = "completed"
        except asyncio.CancelledError:
            record.update(
                status="partial",
                partial=True,
                detail="Audio capture stopped; captured audio was retained.",
            )
        except (BrowserRefusal, FileRefusal, ControlHeld, OSError, ValueError) as error:
            record.update(status="partial", partial=True, detail=str(error))
        finally:
            finishing = asyncio.create_task(
                self._finish_audio(request, record, descriptor, process)
            )
            await asyncio.shield(finishing)

    async def _finish_audio(
        self,
        request: AudioCaptureRequest,
        record: dict[str, object],
        descriptor: int,
        process: asyncio.subprocess.Process | None,
    ) -> None:
        try:
            if process is not None and not await stop_audio_process(process):
                record.update(status="partial", partial=True, detail="Audio encoder interrupted.")
        finally:
            os.close(descriptor)
        self._confirm(record, request.task_id, expected=True)
        self._save(request.recording_id, record)

    def start(self, request: RecordingRequest) -> CaptureResult:
        if request.task_id is None or self._browsers.current.display is None:
            raise NotAllowed("Recording requires a task-owned Linux display.")
        previous = self._read(request.recording_id)
        fingerprint = hashlib.sha256(
            request.model_dump_json(exclude={"epoch"}).encode()
        ).hexdigest()
        if previous:
            if previous["fingerprint"] != fingerprint:
                raise Conflict("This recording identity belongs to different work.")
            return self.status(
                RecordingStatusRequest.model_validate(request.model_dump(), extra="ignore")
            )
        if len(self._active) >= 4:
            raise Conflict("Four recordings are already active. Wait for one to finish.")
        self._storage.admit()
        descriptor, path = self._output(
            request.task_id, request.folder, request.recording_id, "mp4"
        )
        record: dict[str, object] = {
            "fingerprint": fingerprint,
            "task_id": request.task_id,
            "folder": request.folder,
            "status": "running",
            "path": path,
            "size": 0,
            "digest": None,
            "partial": False,
            "detail": None,
            "frames": 0,
        }
        try:
            self._save(request.recording_id, record)
            job = asyncio.create_task(self._run(request, record, descriptor))
        except BaseException:
            os.close(descriptor)
            raise
        self._active[request.recording_id] = job
        self._requests[request.recording_id] = request

        def finished(completed: asyncio.Task[None]) -> None:
            self._active.pop(request.recording_id, None)
            self._requests.pop(request.recording_id, None)
            if not record.get("_started", False):
                os.close(descriptor)
                record.update(status="failed", path=None, detail="Stopped before the first frame.")
                self._save(request.recording_id, record)
            if not completed.cancelled():
                completed.exception()

        job.add_done_callback(finished)
        return self._answer(record)

    async def _run(
        self, request: RecordingRequest, record: dict[str, object], descriptor: int
    ) -> None:
        record["_started"] = True
        process: asyncio.subprocess.Process | None = None
        frames = 0
        try:
            launch = asyncio.create_task(
                asyncio.create_subprocess_exec(
                    *encoder_arguments(descriptor),
                    stdin=asyncio.subprocess.PIPE,
                    stdout=asyncio.subprocess.DEVNULL,
                    stderr=asyncio.subprocess.DEVNULL,
                    pass_fds=(descriptor,),
                )
            )
            try:
                process = await asyncio.shield(launch)
            except asyncio.CancelledError:
                process = await launch
                raise
            assert process is not None and process.stdin is not None and request.task_id is not None
            until = asyncio.get_running_loop().time() + request.seconds
            while asyncio.get_running_loop().time() < until and process.returncode is None:
                self._storage.admit()
                before = asyncio.get_running_loop().time()
                picture = await self._frame_or_pause(request, record)
                until += asyncio.get_running_loop().time() - before if picture is None else 0
                if picture is None:
                    continue
                process.stdin.write(picture)
                await process.stdin.drain()
                frames += 1
                record["frames"] = frames
                await asyncio.sleep(0.5)
            record["status"] = "completed"
        except asyncio.CancelledError:
            record.update(
                status="partial",
                partial=True,
                detail="Recording stopped; guarded frames were retained.",
            )
        except (
            BrowserRefusal,
            FileRefusal,
            ControlHeld,
            OSError,
            ValueError,
            BrokenPipeError,
        ) as error:
            record.update(status="partial", partial=True, detail=str(error))
        finally:
            finishing = asyncio.create_task(
                self._finish(request, record, descriptor, process, frames)
            )
            await asyncio.shield(finishing)

    async def _frame_or_pause(
        self, request: RecordingRequest, record: dict[str, object]
    ) -> bytes | None:
        assert request.task_id is not None
        control = self._browsers.control(request.task_id)
        if saved := self._read(request.recording_id):
            record["status"] = saved["status"]
            record["detail"] = saved.get("detail")
        if record["status"] == "paused" or control.holder == "rep":
            record.update(status="paused", detail="Capture paused until safe explicit Hand back.")
            self._save(request.recording_id, record)
            await asyncio.sleep(0.5)
            return None
        self._browsers.leases.validate(request.task_id, request.epoch, browser=True)
        try:
            return await self.frame(request.task_id, request.epoch)
        except (BrowserRefusal, ControlHeld) as error:
            await control.take_over_safely()
            record.update(status="paused", detail=str(error))
            self._save(request.recording_id, record)
            return None

    def resume(self, request: RecordingStatusRequest) -> CaptureResult:
        """Resume existing paused capture only under a freshly admitted task execution."""
        answer = self.status(request)
        if answer.status != "paused":
            return answer
        self._browsers.leases.validate(request.task_id, request.epoch, browser=True)
        assert request.task_id is not None
        if self._browsers.control(request.task_id).holder != "atlas":
            raise ControlHeld("Hand back before resuming capture.")
        active = self._requests.get(request.recording_id)
        record = self._read(request.recording_id)
        if active is None or record is None:
            raise Conflict("Capture stopped; recover its retained frames instead.")
        active.epoch = request.epoch
        record.update(status="running", detail=None)
        self._save(request.recording_id, record)
        return self._answer(record)

    async def _finish(
        self,
        request: RecordingRequest,
        record: dict[str, object],
        descriptor: int,
        process: asyncio.subprocess.Process | None,
        frames: int,
    ) -> None:
        os.close(descriptor)
        if process:
            if process.stdin:
                process.stdin.close()
            try:
                await asyncio.wait_for(process.wait(), 10)
            except TimeoutError:
                process.kill()
                await process.wait()
                record.update(status="partial", partial=True, detail="Encoder interrupted.")
        self._confirm(record, request.task_id, frames > 0)
        self._save(request.recording_id, record)

    def _confirm(self, record: dict[str, object], task_id: str | None, expected: bool) -> None:
        try:
            folder = record.get("folder")
            files = self._workspaces.files(task_id, folder if isinstance(folder, str) else None)
            artifact = files.artifact(str(record["path"]))
            is_audio = record.get("kind") == "audio"
            valid = valid_audio(artifact.content) if is_audio else valid_video(artifact.content)
            if not expected or not valid:
                message = (
                    "No playable audio was saved."
                    if is_audio
                    else "No playable guarded frames were saved."
                )
                raise ValueError(message)
            record.update(size=len(artifact.content), digest=artifact.digest)
        except (OSError, ValueError, FileRefusal) as error:
            record.update(status="failed", path=None, digest=None, size=0, detail=str(error))

    def status(self, request: RecordingStatusRequest) -> CaptureResult:
        record = self._read(request.recording_id)
        if record is None or record["task_id"] != request.task_id:
            raise NoSuchFile("This task has no recording of that identity.")
        if record["status"] in {"running", "paused"} and request.recording_id not in self._active:
            record.update(
                status="partial",
                partial=True,
                detail="The capture service restarted; only confirmed saved frames remain.",
            )
            self._confirm(record, request.task_id, expected=True)
            self._save(request.recording_id, record)
        return self._answer(record)

    async def stop(self, request: RecordingStatusRequest) -> CaptureResult:
        if job := self._active.get(request.recording_id):
            record = self._read(request.recording_id)
            if record is None or record["task_id"] != request.task_id:
                raise NoSuchFile("This task has no recording of that identity.")
            if not job.cancelling():
                job.cancel()
            await asyncio.gather(job, return_exceptions=True)
        return self.status(request)

    async def stop_task(self, task_id: str) -> None:
        jobs = [
            job
            for identity, job in self._active.items()
            if (record := self._read(identity)) and record["task_id"] == task_id
        ]
        for job in jobs:
            if not job.cancelling():
                job.cancel()
        await asyncio.gather(*jobs, return_exceptions=True)

    async def close(self) -> None:
        jobs = list(self._active.values())
        for job in jobs:
            if not job.cancelling():
                job.cancel()
        await asyncio.gather(*jobs, return_exceptions=True)

    def _path(self, identity: str) -> Path:
        return self._records / (hashlib.sha256(identity.encode()).hexdigest() + ".json")

    def _read(self, identity: str) -> dict[str, object] | None:
        path = self._path(identity)
        return json.loads(path.read_text()) if path.exists() else None

    def _save(self, identity: str, record: dict[str, object]) -> None:
        path = self._path(identity)
        temporary = path.with_suffix(".next")
        temporary.write_text(json.dumps({k: v for k, v in record.items() if k != "_started"}))
        temporary.replace(path)

    def _answer(self, record: dict[str, object]) -> CaptureResult:
        control = self._browsers.control(str(record["task_id"]))
        return CaptureResult.model_validate(
            {
                **{key: record.get(key) for key in CaptureResult.model_fields if key != "epoch"},
                "epoch": self._browsers.leases.artifact_epoch(str(record["task_id"])),
                "control": ControlState(holder=control.holder, epoch=control.epoch),
            }
        )
