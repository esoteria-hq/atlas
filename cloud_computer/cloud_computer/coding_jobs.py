"""Coding jobs: Atlas's coding agent (OpenCode 2, `opencode.py`) working in a repository in the
home folder, outside the terminal's hour, and the receipt each job keeps (`coding_receipts.py`,
which every coding agent's jobs share).

A job starts at once (`starting`), or waits its turn (`waiting`) while its coding agent already runs
as many jobs as it may (`coding_receipts.MOST_RUNNING`), and goes on in the service: its repository
is put on its Work branch, OpenCode is served as a terminal command of the job's task (so it runs
in the task's sandbox, and is killed after a day, `terminal.LONGEST`) with the job's brief as its
`atlas` agent's system text, told the prompt in a session of that agent, and watched through its
event stream until the turn settles; after each of its steps the receipt takes the job's change
counts and the artifacts it saved so far, and after `quiet` seconds with no news the server's
command is checked on. Then the receipt says how it ended (done, stopped, or failed with
OpenCode's error), its branch, the commits made there since the job started, its change counts
and the coding agent's last words; the transcript is kept beside it and written whole to the home
folder for Atlas to read (`coding_files.py`, also on asking: `dump`), and the server stops.

A follow-up told while it works goes into OpenCode's own inbox: taken after the current reply
(`queue`), or at its next step so the turn changes course without starting again (`steer`); one
that interrupts stops the turn and is told next. One told before the server answers (the job
waiting its turn included) waits in memory and is queued once it does. One told after the end
serves OpenCode again on the same session, once its turn comes, and may come from a later task of
the job's chat, which takes the job over. A start or a
follow-up may hand over images and files from the home folder, checked and copied into the
repository's `uploads/` (`coding_files.py`) before anything else happens. Cancel interrupts the
turn and stops the server. A restart watches the jobs still working again, and one whose server
went meanwhile ends `unknown`. The task's Stop or deletion stops the server as it stops any
command, and the job then ends `stopped`.

Each job's end happens once: one lock per job holds a follow-up, a cancel and the watch's last
look and end apart, so a follow-up told as the turn settles is either in the turn the watch then
sees running, or told after the end, serving OpenCode again; and a cancel that waited on an end
answers that end. What the user and Atlas read of a failure says what happened in plain words;
OpenCode's own words go to the service's log.
"""

import asyncio
import contextlib
import logging
import secrets
import socket
import time
from pathlib import Path
from typing import Any, cast

from cloud_computer.coding_files import Delivered, shown, told, with_temporary_folder
from cloud_computer.coding_receipts import ENDED, LOST, UNEXPECTED, Receipts, answer
from cloud_computer.contracts import ManagedCommand, ManagedRunRequest
from cloud_computer.contracts_coding import (
    CodingDump,
    CodingJob,
    CodingJobFile,
    CodingJobReply,
    CodingJobRequest,
    CodingJobStart,
    CodingTranscript,
    ModelRelay,
)
from cloud_computer.files import Artifact, Conflict, FileRefusal
from cloud_computer.opencode import (
    BINARY,
    PASSWORD_VARIABLE,
    TOKEN_VARIABLE,
    OpenCode,
    OpenCodeDown,
    Outcome,
    command,
)
from cloud_computer.terminal import LONGEST, Terminal
from cloud_computer.workspaces import Workspaces

# How each way a turn settles ends the job.
_ENDS: dict[Outcome, str] = {"succeeded": "done", "failed": "failed", "interrupted": "stopped"}
# How long the watch waits again after the server didn't answer, or while a reply interrupts.
_AGAIN = 0.2
# What a job's failure says when its coding agent didn't start or stopped answering.
COULDNT_START = "Atlas's coding agent couldn't start on the cloud computer."
NOT_TAKEN = "Atlas's coding agent stopped answering before it took the work."
NO_FOLLOW_UP = "Atlas's coding agent didn't take the follow-up. Send it again in a moment."
# Said of follow-ups that waited for a turn that never started.
UNTOLD = " The follow-up sent meanwhile wasn't told to it: send it again."

logger = logging.getLogger(__name__)


class CodingJobs:
    def __init__(
        self,
        terminal: Terminal,
        workspaces: Workspaces,
        data_dir: Path,
        binary: Path = BINARY,
        quiet: float = 30.0,
        ready_within: float = 60.0,
    ) -> None:
        """Jobs whose receipts are kept in `data_dir`'s `coding-jobs/`, running `binary`
        (OpenCode's server), checked on after `quiet` seconds with no news from it, each given
        `ready_within` seconds to start answering."""
        self._terminal = terminal
        self._receipts = Receipts(terminal, workspaces, data_dir / "coding-jobs", self._failed)
        self._binary = binary
        self._quiet = quiet
        self._ready_within = ready_within
        # Follow-ups told before a job's server answered, and the jobs whose turn a reply is
        # interrupting: both only while the service runs.
        self._waiting: dict[str, list[dict[str, Any]]] = {}
        self._interrupting: set[str] = set()
        self._locks: dict[str, asyncio.Lock] = {}

    async def start(self, request: CodingJobStart) -> CodingJob:
        """Start the job, or answer its receipt when this very start came before."""
        fields: dict[str, Any] = {
            "brief": request.brief,
            "session": None,
            "served": 0,
            "server": None,
        }

        async def first(record: dict[str, Any], handed: list[Delivered]) -> None:
            message = {"text": told(request.prompt, handed), "files": shown(handed)}
            await self._first(record, request, message)

        return await self._receipts.start(request, fields, first)

    def status(self, request: CodingJobRequest) -> CodingJob:
        return answer(self._receipts.owned(request))

    def output(self, request: CodingJobFile) -> Artifact:
        return self._receipts.output(request)

    async def transcript(self, request: CodingJobRequest) -> CodingTranscript:
        messages = await self._messages(self._receipts.owned(request))
        return self._receipts.transcript(request, messages)

    async def dump(self, request: CodingJobRequest) -> CodingDump:
        """Write the job's full transcript as it stands to the home folder."""
        messages = await self._messages(self._receipts.owned(request))
        return self._receipts.dump(request, messages)

    async def _messages(self, record: dict[str, Any]) -> list[dict[str, Any]]:
        """What was said in the job: its server's messages while it works, else those kept."""
        if record["state"] not in ENDED and record["session"] and (server := _server(record)):
            with contextlib.suppress(OpenCodeDown):
                return await server.messages(str(record["session"]))
        return self._receipts.kept_transcript(record["job_id"])

    async def reply(self, request: CodingJobReply) -> CodingJob:
        """Tell the job `request`'s follow-up as its mode says; one told while the job's end is
        being written waits for that end and serves OpenCode again."""
        async with self._lock(request.job_id):
            return await self._replied(request)

    async def _replied(self, request: CodingJobReply) -> CodingJob:
        receipts = self._receipts
        record = receipts.taken_over(request) if request.from_task_id else receipts.owned(request)
        if record["state"] in ENDED and request.model_relay is None:
            raise Conflict("The job has ended: a follow-up needs its model relay again.")
        handed = receipts.handed(request, Path(record["directory"]))
        message: dict[str, Any] = {"text": told(request.text, handed), "files": shown(handed)}
        if record["state"] in ENDED:
            relay = request.model_relay
            assert relay is not None
            record.update(ended_at=None, error=None)
            receipts.take_turn(
                record, lambda: self._turn(request.job_id, message, relay, request.secrets)
            )
            return answer(record)
        if record["state"] in ("waiting", "starting"):
            self._waiting.setdefault(request.job_id, []).append(message)
            return answer(record)
        server, session = _server(record), str(record["session"])
        assert server is not None
        try:
            if request.mode == "interrupt":
                self._interrupting.add(request.job_id)
                await server.interrupt(session)
            delivery = "steer" if request.mode == "steer" else "queue"
            await server.prompt(session, message["text"], message["files"], delivery)
        except OpenCodeDown as down:
            logger.warning("coding job %s didn't take a follow-up: %s", request.job_id, down)
            raise Conflict(NO_FOLLOW_UP) from down
        finally:
            self._interrupting.discard(request.job_id)
        return answer(record)

    async def cancel(self, request: CodingJobRequest) -> CodingJob:
        """Stop the job's turn and end it stopped; a job that ended first, its end written while
        the cancel waited, answers that end."""
        async with self._lock(request.job_id):
            record = self._receipts.owned(request)
            if record["state"] in ENDED:
                return answer(record)
            await self._receipts.stop_driving(request.job_id)
            record = self._receipts.owned(request)
            if record["state"] in ENDED:
                return answer(record)
            await self._stopped(record)
            return answer(record)

    async def _stopped(self, record: dict[str, Any]) -> None:
        """End the job stopped, its turn interrupted and what was said in it kept."""
        messages: list[dict[str, Any]] = []
        if (server := _server(record)) is not None and record["session"]:
            try:
                await server.interrupt(str(record["session"]))
                messages = await server.messages(str(record["session"]))
            except OpenCodeDown:
                pass
        await self._end(record, "stopped", messages)

    def recover(self) -> None:
        """Watch again the jobs a restart left working; one left starting never got its server."""
        self._receipts.recover(self._watched)

    async def aclose(self) -> None:
        """Stop watching; the jobs' servers are the terminal's and outlive the service."""
        await self._receipts.aclose()

    async def _failed(self, job_id: str) -> None:
        """End the job failed, its watch having broken on an error nobody foresaw."""
        async with self._lock(job_id):
            record = self._receipts.loaded(job_id)
            if record["state"] not in ENDED:
                await self._end(record, "failed", [], error=UNEXPECTED)

    async def _first(
        self, record: dict[str, Any], request: CodingJobStart, message: dict[str, Any]
    ) -> None:
        try:
            before = await self._receipts.prepare(record)
        except FileRefusal as refused:
            async with self._lock(request.job_id):
                await self._end(record, "failed", [], error=str(refused))
            return
        async with self._lock(request.job_id):
            record.update(before=before, prepared=True)
            self._receipts.save(record)
        assert request.model_relay is not None  # the contract holds it for Atlas's coding agent
        await self._turn(request.job_id, message, request.model_relay, request.secrets)

    async def _turn(
        self,
        job_id: str,
        message: dict[str, Any],
        relay: ModelRelay,
        named_secrets: dict[str, str] | None = None,
    ) -> None:
        """Serve OpenCode, with the user's `named_secrets` the launch or follow-up named set for its
        commands, tell it `message` (its text and files) and the follow-ups that waited for it, and
        watch the turn to its end."""
        record = self._receipts.loaded(job_id)
        try:
            server = await self._serve(record, relay, named_secrets or {})
            session = record["session"] or await server.new_session(job_id)
            await server.prompt(session, message["text"], message["files"])
        except (OpenCodeDown, FileRefusal) as down:
            logger.warning("coding job %s didn't start its turn: %s", job_id, down)
            error = (
                str(down)
                if isinstance(down, FileRefusal)
                else COULDNT_START
                if isinstance(down, _NotStarted)
                else NOT_TAKEN
            )
            async with self._lock(job_id):
                await self._end(record, "failed", [], error=error)
            return
        async with self._lock(job_id):
            record.update(session=session, state="working")
            self._receipts.save(record)
            for waited in self._waiting.pop(job_id, []):
                with contextlib.suppress(OpenCodeDown):
                    await server.prompt(session, waited["text"], waited["files"], "queue")
        await self._watched(job_id)

    async def _serve(
        self, record: dict[str, Any], relay: ModelRelay, named_secrets: dict[str, str]
    ) -> OpenCode:
        port, password = _free_port(), secrets.token_urlsafe(24)
        self._receipts.hide(record["job_id"], [*named_secrets.values(), relay.token, password])
        record["served"] += 1
        record["server"] = {"port": port, "password": password, "command": _command_id(record)}
        self._receipts.save(record)
        await self._terminal.start_long(
            ManagedRunRequest(
                session_id=record["session_id"],
                trigger=record["trigger"],
                task_id=record["task_id"],
                folder=record["folder"],
                command_id=_command_id(record),
                command=with_temporary_folder(
                    record["job_id"],
                    command(self._binary, port, relay, str(record.get("brief") or "")),
                ),
                timeout=3600,
                secrets={**named_secrets, TOKEN_VARIABLE: relay.token, PASSWORD_VARIABLE: password},
            ),
            LONGEST,
            coding_job=True,
        )
        server = OpenCode(port, password, record["directory"])
        deadline = time.monotonic() + self._ready_within
        while not await server.answering():
            ran = await self._command(record)
            if ran is not None and ran.status != "running":
                raise _NotStarted(f"OpenCode ended before it answered: {ran.output[-2000:]}")
            if time.monotonic() > deadline:
                raise _NotStarted("OpenCode didn't answer within a minute.")
            await asyncio.sleep(0.2)
        return server

    async def _watched(self, job_id: str) -> None:
        """Watch the job's turn until it settles, taking its progress after each step; its last
        look and its end hold the job's lock, so no follow-up or cancel comes between them."""
        while True:
            record = self._receipts.loaded(job_id)
            if record["state"] in ENDED:
                return
            ran = await self._command(record)
            if ran is None or ran.status != "running":
                state = "stopped" if ran is not None and ran.status == "stopped" else "unknown"
                async with self._lock(job_id):
                    record = self._receipts.loaded(job_id)
                    if record["state"] not in ENDED:
                        error = None if state == "stopped" else LOST
                        await self._end(record, state, [], error=error)
                return
            server = _server(record)
            assert server is not None
            try:
                news = await server.news(str(record["session"]), self._quiet)
            except OpenCodeDown:
                await asyncio.sleep(_AGAIN)
                continue
            if news is None or news == "stepped":
                await self._receipts.progress(record)
                continue
            if job_id in self._interrupting:
                await asyncio.sleep(_AGAIN)
                continue
            if await self._settled(job_id, news):
                return

    async def _settled(self, job_id: str, news: Outcome) -> bool:
        """End the job as its turn settled (`news`), unless a follow-up started the next turn
        meanwhile; whether it ended."""
        async with self._lock(job_id):
            record = self._receipts.loaded(job_id)
            if record["state"] in ENDED:
                return True
            server = _server(record)
            assert server is not None
            # The outcome may predate a follow-up told since: the turn it started is no end.
            settled: Outcome | None = news
            with contextlib.suppress(OpenCodeDown):
                settled = await server.settled(str(record["session"]))
            if settled is None:
                return False
            try:
                messages = await server.messages(str(record["session"]))
            except OpenCodeDown:
                messages = []
            error = _error(messages) if settled == "failed" else None
            await self._end(record, _ENDS[settled], messages, error=error)
            return True

    async def _end(
        self,
        record: dict[str, Any],
        state: str,
        messages: list[dict[str, Any]],
        *,
        error: str | None = None,
    ) -> None:
        """Write the job's receipt as it ended (`Receipts.end`), saying so of follow-ups that waited
        for a turn that never started; then stop its server. Called holding the job's lock."""
        if self._waiting.pop(record["job_id"], None) and state != "done":
            error = f"{error or ''}{UNTOLD}".strip()
        await self._receipts.end(record, state, messages, error=error)
        if (server := record.get("server")) is not None:
            await self._terminal.stop(record["session_id"], server["command"])
            # The server is gone; its password is kept nowhere after it.
            record["server"] = {**server, "password": ""}
            self._receipts.save(record)

    async def _command(self, record: dict[str, Any]) -> ManagedCommand | None:
        """The job's server's command receipt; None when the terminal has none."""
        server = record.get("server")
        return await self._receipts.command(record, None if server is None else server["command"])

    def _lock(self, job_id: str) -> asyncio.Lock:
        return self._locks.setdefault(job_id, asyncio.Lock())


class _NotStarted(OpenCodeDown):
    """OpenCode's server ended, or never answered, before it took the job's work."""


def _command_id(record: dict[str, Any]) -> str:
    return f"coding:{record['job_id']}:{record['served']}"


def _server(record: dict[str, Any]) -> OpenCode | None:
    server = record.get("server")
    if server is None:
        return None
    return OpenCode(server["port"], server["password"], record["directory"])


def _free_port() -> int:
    with socket.socket() as probe:
        probe.bind(("127.0.0.1", 0))
        return int(probe.getsockname()[1])


def _error(messages: list[dict[str, Any]]) -> str:
    """Why OpenCode said the turn failed: the last error its messages carry."""
    for message in reversed(messages):
        if error := cast(dict[str, Any], message["info"].get("error") or {}):
            return str(error.get("data", {}).get("message") or error.get("name"))
    return "Atlas's coding agent failed without saying why."
