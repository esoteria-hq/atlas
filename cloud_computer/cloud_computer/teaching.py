"""Explicit silent human demonstrations, recorded as video the way Grok Bot records them, and
published to the home folder for Atlas to learn from; private takeover never grants observation
(docs/adr/2026-11-02-teaching-records-the-screen-as-grok-bot-does.md). One still recording when
the service stops, or found so at its start after a crash, is dropped as Grok Bot drops the one
its host stops, and the task it gave the user goes back to Atlas (`_give_back`). The user's
Discard only deletes the recording, as Grok Bot's does: the user keeps the task."""

import asyncio
import hashlib
import json
import os
import shutil
import signal
import time
import uuid
from collections.abc import Callable, Coroutine
from contextlib import suppress
from pathlib import Path
from typing import Any

from cloud_computer.browser import BrowserRefusal, NotAllowed, RepTookOver
from cloud_computer.browsers import Browsers, OwnedBrowser
from cloud_computer.capture_video import screen_recording_arguments, video_seconds
from cloud_computer.contracts import ControlState, TeachingCapture, TeachingRequest
from cloud_computer.files import Conflict, FileRefusal, NoSuchFile
from cloud_computer.storage import Storage

# The recording, private until Stop publishes it with its session file in the home folder.
VIDEO = "demo.mp4"
SESSIONS = "teach-sessions"
# How early ffmpeg, given whole seconds, may finish a recording that ran to its limit.
_LIMIT_SLACK = 2.0
STOPPED = "Recording service stopped. Observation did not resume."
RESTARTED = "Recording service restarted. Observation did not resume."


class Teaching:
    def __init__(self, data: Path, browsers: Browsers, home: Callable[[], Path]) -> None:
        self._root = data / "demonstrations"
        self._root.mkdir(mode=0o700, exist_ok=True)
        self._browsers, self._home = browsers, home
        self._storage = Storage(data)
        self._jobs: dict[str, asyncio.Task[None]] = {}
        self._finishing: set[str] = set()
        self._admission = asyncio.Lock()
        self._starting: dict[str, bool] = {}
        for path in self._root.glob("*/state.json"):
            if json.loads(path.read_text())["status"] == "recording":
                self._discarded(path.parent, RESTARTED, give_back=True)

    @property
    def active(self) -> bool:
        return bool(self._jobs)

    def _folder(self, identity: str) -> Path:
        return self._root / hashlib.sha256(identity.encode()).hexdigest()

    def _read(self, identity: str, task_id: str) -> dict[str, Any]:
        path = self._folder(identity) / "state.json"
        if not path.exists():
            raise NoSuchFile("This task has no demonstration of that identity.")
        record = json.loads(path.read_text())
        if record["task_id"] != task_id:
            raise NoSuchFile("This task has no demonstration of that identity.")
        return record

    def _save(self, identity: str, record: dict[str, Any]) -> None:
        _write(self._folder(identity) / "state.json", record)

    async def start(self, request: TeachingRequest) -> TeachingCapture:
        """Start only explicit teaching; never observe private Take over or resume an old id."""
        async with self._admission:
            self._starting[request.task_id] = False
            try:
                return await self._start(request)
            finally:
                self._starting.pop(request.task_id, None)

    async def _start(self, request: TeachingRequest) -> TeachingCapture:
        previous = self._folder(request.id) / "state.json"
        if previous.exists():
            record = self._read(request.id, request.task_id)
            if record["epoch"] != request.epoch:
                raise Conflict("This demonstration belongs to an earlier execution.")
            return self.status(request)
        self._browsers.leases.validate(request.task_id, request.epoch)
        if len(self._jobs) >= 4:
            raise Conflict("Four demonstrations are already active.")
        async with self._browsers.select(request.task_id) as owner:
            await self._admit(owner)
            assert owner.display is not None
            await owner.control.take_over_safely()
            # As at Take over, what Atlas's private fills typed is the user's from now on: no
            # Hand back's page check follows a give-back (`_give_back`).
            await owner.browser.suspend_dialogs()
            async with owner.mutex:
                self._browsers.leases.validate(request.task_id, request.epoch)
                if self._starting[request.task_id] or owner.control.holder != "rep":
                    raise RepTookOver(
                        "Teaching admission was interrupted. Start a new demonstration."
                    )
            folder = self._folder(request.id)
            folder.mkdir(mode=0o700)
            now = time.time()
            record: dict[str, Any] = {
                "task_id": request.task_id,
                "epoch": request.epoch,
                "control_epoch": owner.control.epoch,
                "status": "recording",
                "partial": False,
                "detail": None,
                "started_at": now,
                "deadline": now + request.seconds,
                "pages": [],
                "session": None,
            }
            self._save(request.id, record)
        job = asyncio.create_task(self._record(request))
        self._jobs[request.id] = job
        job.add_done_callback(lambda _: self._jobs.pop(request.id, None))
        return self.status(request)

    async def _admit(self, owner: OwnedBrowser) -> None:
        """Refuses teaching before it takes the screen: storage at its reserve, no display of the
        task's own, or the user still holding it."""
        self._storage.admit()
        async with owner.mutex:
            if owner.display is None:
                raise NotAllowed("Teaching requires a task-owned Linux display.")
            if owner.control.holder != "atlas":
                raise RepTookOver(
                    "Finish private sign-in and explicitly Hand back before teaching."
                )

    async def _record(self, request: TeachingRequest) -> None:
        """Grok Bot's capture: ffmpeg grabs the task's own display as video while the user holds
        it, and the task's browser pages are logged; nothing is checked or cut out."""
        process: asyncio.subprocess.Process | None = None
        record = self._read(request.id, request.task_id)
        video = self._folder(request.id) / VIDEO
        try:
            async with self._browsers.select(request.task_id, create=False) as owner:
                if owner.display is None:
                    raise NotAllowed("The task's display is unavailable.")
                environment = owner.display.environment
            left = max(1, round(record["deadline"] - time.time()))
            process = await asyncio.create_subprocess_exec(
                *screen_recording_arguments(environment["DISPLAY"], left, video),
                env={**os.environ, **environment},
                stdin=asyncio.subprocess.DEVNULL,
                stdout=asyncio.subprocess.DEVNULL,
                stderr=asyncio.subprocess.DEVNULL,
            )
            while time.time() < record["deadline"] and process.returncode is None:
                self._storage.admit()
                self._browsers.leases.renew(request.task_id, request.epoch)
                await self._follow(request, record)
                await asyncio.sleep(1)
            record.update(how_it_ended(record["deadline"], time.time()))
        except asyncio.CancelledError:
            finished = request.id in self._finishing
            record.update(
                status="captured",
                partial=not finished,
                detail="Recording finished by the rep."
                if finished
                else "Recording was interrupted; review the missing steps.",
            )
        except (BrowserRefusal, FileRefusal, OSError, ValueError) as error:
            record.update(status="captured", partial=True, detail=str(error))
        finally:
            # Stop or Discard pressed while it wraps up must not cut the save short.
            await to_the_end(self._wrap_up(request.id, record, process, video))

    async def _wrap_up(
        self,
        identity: str,
        record: dict[str, Any],
        process: asyncio.subprocess.Process | None,
        video: Path,
    ) -> None:
        """Closes the video and saves how the recording ended; one that won't play is never
        published (`playable`)."""
        if process is not None:
            await _finish_encoder(process)
        record["ended_at"] = time.time()
        record["playable"] = await asyncio.to_thread(video_seconds, video) is not None
        if not record["playable"]:
            record.update(
                partial=True,
                detail=record.get("detail") or "The recording could not be finalized.",
            )
        self._save(identity, record)

    async def _follow(self, request: TeachingRequest, record: dict[str, Any]) -> None:
        """The user still holds the screen; the page each tab is on, logged as it changes."""
        async with self._browsers.select(request.task_id, create=False) as owner:
            self._browsers.leases.validate(request.task_id, request.epoch)
            if owner.control.holder != "rep" or owner.control.epoch != record["control_epoch"]:
                raise RepTookOver("Control changed; the recording stopped.")
            tabs = await owner.browser.tabs()
        at = round(min(600.0, time.time() - record["started_at"]), 1)
        seen = {(page["tab"], page["url"]) for page in _latest(record["pages"])}
        for tab in tabs:
            if (tab.tab, tab.url) not in seen and len(record["pages"]) < 2000:
                record["pages"].append(
                    {"at": at, "tab": tab.tab, "url": tab.url, "title": tab.title[:300]}
                )
        self._save(request.id, record)

    def _publish(self, identity: str, record: dict[str, Any]) -> None:
        """Puts a finished recording and its session file in the home folder's teach-sessions,
        where Atlas's learning turn reads it, as Grok Bot keeps its own in /workspace."""
        video = self._folder(identity) / VIDEO
        if (
            record.get("session")
            or record["status"] != "captured"
            or not record.get("playable")
            or not video.exists()
        ):
            return
        stamp = time.strftime("%Y%m%dT%H%M%SZ", time.gmtime(record["started_at"]))
        name = f"teach-{stamp}-{uuid.uuid4()}"
        sessions = self._home() / SESSIONS
        sessions.mkdir(mode=0o770, exist_ok=True)
        folder = sessions / name
        folder.mkdir(mode=0o770)
        os.chmod(video, 0o660)
        video.replace(folder / VIDEO)
        ended = record.get("ended_at") or time.time()
        session = {
            "startedAt": _iso(record["started_at"]),
            "endedAt": _iso(ended),
            "videoPath": f"~/{SESSIONS}/{name}/{VIDEO}",
            "partial": record["partial"],
            "pages": record["pages"],
        }
        descriptor = os.open(
            folder / "session.json", os.O_WRONLY | os.O_CREAT | os.O_EXCL | os.O_NOFOLLOW, 0o660
        )
        with os.fdopen(descriptor, "w") as file:
            json.dump(session, file)
        record["session"] = f"~/{SESSIONS}/{name}"
        self._save(identity, record)

    def _unpublish(self, record: dict[str, Any]) -> None:
        if session := record.get("session"):
            shutil.rmtree(self._home() / str(session).removeprefix("~/"), ignore_errors=True)
            record["session"] = None

    def status(self, request: TeachingRequest) -> TeachingCapture:
        """Retained status never allocates a display or restarts observation."""
        record = self._read(request.id, request.task_id)
        if record["status"] == "recording" and request.id not in self._jobs:
            # Its recorder ended without saving how (`_wrap_up` failed); the user still holds
            # the task, as after Stop, until their Hand back.
            record.update(
                status="captured",
                partial=True,
                detail="The recording stopped without saving how it ended.",
            )
            self._save(request.id, record)
        if record["epoch"] != request.epoch:
            raise Conflict("This demonstration belongs to an earlier execution.")
        control = self._browsers.control(request.task_id)
        return TeachingCapture.model_validate(
            {
                "status": record["status"],
                "partial": record["partial"],
                "detail": record["detail"],
                "session": record.get("session"),
                "control": ControlState(holder=control.holder, epoch=control.epoch),
            }
        )

    async def finish(self, request: TeachingRequest) -> TeachingCapture:
        """Stop recording once and publish the video with its session file to the home folder
        (`session` in the answer), leaving human control held."""
        self._read(request.id, request.task_id)
        if job := self._jobs.get(request.id):
            if not job.done() and not job.cancelling():
                self._finishing.add(request.id)
                job.cancel()
            try:
                await asyncio.gather(job, return_exceptions=True)
            finally:
                self._finishing.discard(request.id)
        record = self._read(request.id, request.task_id)
        if record["epoch"] == request.epoch:
            self._publish(request.id, record)
        return self.status(request)

    async def delete(self, request: TeachingRequest, *, give_back: bool = False) -> None:
        """Idempotently stop the encoder before removing the recording, published or not. The
        user's Discard leaves the task with whoever holds it, as Grok Bot's does; `give_back`
        (the engine's restart dropping one it cut off) gives back one still recording
        (`_give_back`)."""
        try:
            self._read(request.id, request.task_id)
        except NoSuchFile:
            return
        await self._discard(self._folder(request.id), give_back=give_back)

    async def stop_task(
        self,
        task_id: str | None,
        detail: str = "Teaching was interrupted.",
        *,
        discard: bool = False,
    ) -> None:
        """Ends `task_id`'s recording under way, which the user keeps holding until their Hand
        back; with `discard` (the task deleted), removes every demonstration of the task."""
        if task_id in self._starting:
            self._starting[task_id] = True
        for path in list(self._root.glob("*/state.json")):
            record = json.loads(path.read_text())
            if record["task_id"] != task_id or record["status"] == "cancelled":
                continue
            if discard:
                await self._discard(path.parent, detail, give_back=True)
            elif record["status"] == "recording":
                await self._stop_recorder(path.parent)
                record = json.loads(path.read_text())
                if record["status"] != "cancelled":
                    record.update(status="captured", partial=True, detail=detail)
                    _write(path, record)

    async def close(self) -> None:
        """The service stopping: admission under way stops, and a demonstration still recording
        is dropped (`_discard`); a finished one stays for the engine to learn from."""
        for task_id in self._starting:
            self._starting[task_id] = True
        for path in list(self._root.glob("*/state.json")):
            if json.loads(path.read_text())["status"] == "recording":
                await self._discard(path.parent, STOPPED, give_back=True)

    async def _stop_recorder(self, folder: Path) -> None:
        if identity := next((i for i in self._jobs if self._folder(i) == folder), None):
            job = self._jobs[identity]
            job.cancel()
            await asyncio.gather(job, return_exceptions=True)

    async def _discard(self, folder: Path, detail: str | None = None, *, give_back: bool) -> None:
        """Stops the recorder, then `_discarded`, giving the task back only for one still
        recording; whether it was is read before the recorder's own wrap-up saves it as
        captured."""
        unfinished = json.loads((folder / "state.json").read_text())["status"] == "recording"
        await self._stop_recorder(folder)
        self._discarded(folder, detail, give_back=give_back and unfinished)

    def _discarded(self, folder: Path, detail: str | None, *, give_back: bool) -> None:
        """Removes the demonstration's recording, published or not, and marks it `cancelled`;
        with `give_back`, the task goes back to Atlas (`_give_back`)."""
        path = folder / "state.json"
        record = json.loads(path.read_text())
        for member in folder.iterdir():
            if member != path:
                if member.is_dir():
                    shutil.rmtree(member)
                else:
                    member.unlink(missing_ok=True)
        self._unpublish(record)
        record.update(status="cancelled", pages=[])
        if detail:
            record.update(partial=True, detail=detail)
        _write(path, record)
        if give_back:
            self._give_back(record)

    def _give_back(self, record: dict[str, Any]) -> None:
        """Atlas takes back the task an unfinished demonstration gave the user, unless control
        switched since its start: the user then holds it by their own Take over, which only their
        Hand back ends. Take over ends a recording before it switches, and Atlas holding the task
        never inputs while the user holds it, so this needs no wait for input to drain."""
        control = self._browsers.control(record["task_id"])
        held_since_start = control.epoch == record.get("control_epoch")
        if control.holder == "rep" and held_since_start:  # allow-word: rep - the service's word
            control.hand_back()


def how_it_ended(deadline: float, now: float) -> dict[str, Any]:
    """A recording whose encoder stopped by itself: at its time limit, or before it, cut short."""
    if now >= deadline - _LIMIT_SLACK:
        return {
            "status": "captured",
            "partial": False,
            "detail": "Recording finished at its time limit.",
        }
    return {"status": "captured", "partial": True, "detail": "The recording stopped by itself."}


async def to_the_end(work: Coroutine[Any, Any, None]) -> None:
    """Runs `work` to its end however often its caller is cancelled meanwhile, then passes the
    cancel on."""
    job = asyncio.ensure_future(work)
    cancelled = False
    while True:
        try:
            await asyncio.shield(job)
            break
        except asyncio.CancelledError:
            if job.done():
                raise
            cancelled = True
    if cancelled:
        raise asyncio.CancelledError


async def _finish_encoder(process: asyncio.subprocess.Process) -> None:
    """ffmpeg closes the mp4 on SIGINT, as Grok Bot stops its own; one that hangs is killed."""
    if process.returncode is None:
        with suppress(ProcessLookupError):
            process.send_signal(signal.SIGINT)
    try:
        await asyncio.wait_for(process.wait(), 10)
    except TimeoutError:
        with suppress(ProcessLookupError):
            process.kill()
        await process.wait()


def _latest(pages: list[dict[str, Any]]) -> list[dict[str, Any]]:
    """Each tab's newest logged page."""
    newest: dict[int, dict[str, Any]] = {}
    for page in pages:
        newest[page["tab"]] = page
    return list(newest.values())


def _iso(seconds: float) -> str:
    return time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime(seconds))


def _write(path: Path, record: dict[str, Any]) -> None:
    temporary = path.with_suffix(".next")
    temporary.write_text(json.dumps(record))
    os.chmod(temporary, 0o600)
    temporary.replace(path)
