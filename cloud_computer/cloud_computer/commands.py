"""Persisted, owner-bound commands that survive a disconnected engine request. A command started
with a `watch` keeps the first complete output line holding its text in its receipt, so whoever
reads the receipt later (the engine telling the run) sees it without having watched the output.
A watch is plain text (`ManagedRunRequest`), each line read once and only its first
`WATCH_LINE_LONGEST` characters, so watching costs little on the service's event loop whatever
the command prints."""

import asyncio
import hashlib
import json
import os
import time
from collections.abc import Callable
from pathlib import Path
from typing import Protocol

from cloud_computer import command_secrets
from cloud_computer.contracts import (
    Command,
    CommandStatusRequest,
    ManagedCommand,
    ManagedRunRequest,
)
from cloud_computer.files import Conflict, NoSuchFile

OUTPUT_LIMIT = 1_000_000


class Executor(Protocol):
    async def run(
        self,
        session_id: str,
        command: str,
        time_limit: int,
        task_id: str | None = None,
        *,
        on_output: Callable[[bytes, bool], None] | None = None,
        cli_logins: bool = False,
        folder: str | None = None,
        secrets: dict[str, str] | None = None,
        coding_job: bool = False,
    ) -> Command: ...
    async def stop(self, session_id: str) -> None: ...


class Commands:
    def __init__(self, executor: Executor, records: Path) -> None:
        self._executor = executor
        self._records = records
        records.mkdir(parents=True, exist_ok=True, mode=0o700)
        self._active: dict[str, asyncio.Task[None]] = {}
        self._live: dict[str, dict[str, object]] = {}
        # Each running command's secrets, held in memory only, so every save of its receipt keeps
        # out a value it printed (`_save`).
        self._hiding: dict[str, dict[str, str]] = {}

    @property
    def active(self) -> bool:
        return any(not task.done() for task in self._active.values())

    def active_except(self, identities: set[str]) -> bool:
        return any(
            not task.done() for identity, task in self._active.items() if identity not in identities
        )

    def start(
        self, request: ManagedRunRequest, *, time_limit: int | None = None, coding_job: bool = False
    ) -> ManagedCommand:
        """Start the command, or answer its receipt when it was started before. It is killed
        after `time_limit` seconds, its request's `timeout` unless the service gives a longer one
        (a coding job's server, `coding_jobs.py`); a `coding_job`'s runs as the executor's
        `run` says."""
        limit = time_limit or request.timeout
        previous = self._read(request.command_id)
        # The user's secrets stay out of the receipt, even as a digest (`command_secrets.py`).
        fingerprint = hashlib.sha256(
            request.model_dump_json(exclude={"secrets"}).encode()
        ).hexdigest()
        if previous is not None:
            if previous["fingerprint"] != fingerprint:
                raise Conflict("This command identity already belongs to different work.")
            return self.status(
                CommandStatusRequest.model_validate(request.model_dump(), extra="ignore")
            )
        record: dict[str, object] = {
            "deadline": time.time() + limit,
            "session_id": request.session_id,
            "task_id": request.task_id,
            "fingerprint": fingerprint,
            "command_id": request.command_id,
            "status": "running",
            "exit_code": None,
            "output": "",
            "timed_out": False,
            "stopped": False,
            "cut": False,
            "watched": None,
        }
        if request.secrets:
            self._hiding[request.command_id] = request.secrets
        self._save(request.command_id, record)
        task = asyncio.create_task(self._run(request, record, limit, coding_job))
        self._active[request.command_id] = task
        self._live[request.command_id] = record

        def finished(_task: asyncio.Task[None]) -> None:
            self._active.pop(request.command_id, None)
            self._live.pop(request.command_id, None)
            self._hiding.pop(request.command_id, None)

        task.add_done_callback(finished)
        return self._answer(record)

    def status(self, request: CommandStatusRequest) -> ManagedCommand:
        record = self._live.get(request.command_id) or self._read(request.command_id)
        if record is None or (record["session_id"], record["task_id"]) != (
            request.session_id,
            request.task_id,
        ):
            raise NoSuchFile("No command of that identity belongs to this task.")
        if record["status"] == "running" and request.command_id not in self._active:
            _unknown(
                record,
                "The command executor restarted. Its outcome is unknown; it was not recreated.",
            )
            self._save(request.command_id, record)
        if request.command_id in self._live:
            self._save(request.command_id, record)
        return self._answer(record)

    async def cancel(
        self, session_id: str, *, apps_only: bool = False, only: str | None = None
    ) -> None:
        """Cancel the session's running commands: its apps' with `apps_only`, or the one
        command `only` names."""
        selected: list[asyncio.Task[None]] = []
        for command_id, task in list(self._active.items()):
            record = self._read(command_id)
            if (
                record is not None
                and record["session_id"] == session_id
                and (not apps_only or command_id.startswith("ui:"))
                and (only is None or command_id == only)
            ):
                selected.append(task)
                if not task.cancelling():
                    task.cancel()
        await asyncio.gather(*selected, return_exceptions=True)

    async def cancel_task(self, task_id: str) -> None:
        selected: list[asyncio.Task[None]] = []
        for command_id, task in list(self._active.items()):
            record = self._read(command_id)
            if record is not None and record["task_id"] == task_id:
                selected.append(task)
                if not task.cancelling():
                    task.cancel()
        await asyncio.gather(*selected, return_exceptions=True)

    async def expire(self, retained_apps: set[str]) -> None:
        """Drain shell wall deadlines; retained apps keep their existing awake-runtime limit."""
        expired: list[tuple[str, asyncio.Task[None]]] = []
        for identity, task in list(self._active.items()):
            record = self._read(identity)
            if (
                identity not in retained_apps
                and record is not None
                and float(str(record.get("deadline", 0))) <= time.time()
            ):
                expired.append((identity, task))
                task.cancel()
        await asyncio.gather(*(task for _, task in expired), return_exceptions=True)
        for identity, _ in expired:
            record = self._read(identity)
            if record is not None:
                record.update(timed_out=True, output="The command deadline passed while asleep.")
                self._save(identity, record)

    def forget(self, task_id: str) -> None:
        for path in self._records.glob("*.json"):
            record = json.loads(path.read_text())
            if record.get("task_id") == task_id:
                path.unlink()

    async def stop(self, session_id: str) -> None:
        await self._executor.stop(session_id)

    async def aclose(self) -> None:
        sessions: set[str] = set()
        for command_id, task in self._active.items():
            if not task.done() and (record := self._read(command_id)) is not None:
                sessions.add(str(record["session_id"]))
        for session in sessions:
            await self._executor.stop(session)
        await asyncio.gather(*self._active.values(), return_exceptions=True)

    async def _run(
        self,
        request: ManagedRunRequest,
        record: dict[str, object],
        limit: int,
        coding_job: bool,
    ) -> None:
        saved_at = 0.0
        watching = _Watch(request.watch) if request.watch else None

        def on_output(output: bytes, cut: bool) -> None:
            nonlocal saved_at
            newly_cut = cut and not record["cut"]
            text = output.decode(errors="replace")
            record.update(output=text, cut=cut)
            newly_watched = False
            if watching is not None and record["watched"] is None:
                record["watched"] = watching.first_match(text)
                newly_watched = record["watched"] is not None
            now = time.monotonic()
            if now - saved_at >= 0.25 or newly_cut or newly_watched:
                self._save(request.command_id, record)
                saved_at = now

        try:
            result = await self._executor.run(
                request.session_id,
                request.command,
                limit,
                request.task_id,
                on_output=on_output,
                cli_logins=request.cli_logins,
                folder=request.folder,
                secrets=request.secrets,
                coding_job=coding_job,
            )
            record.update(result.model_dump())
            if watching is not None and record["watched"] is None:
                record["watched"] = watching.first_match(result.output, ended=True)
            record["status"] = (
                "stopped" if result.stopped else "completed" if result.exit_code == 0 else "failed"
            )
        except asyncio.CancelledError:
            record.update(
                status="stopped",
                stopped=True,
                exit_code=None,
                output=record["output"] or "The task stopped this command.",
            )
        except (OSError, ValueError, RuntimeError) as error:
            _unknown(record, f"Command outcome unknown: {type(error).__name__}.")
        finally:
            self._save(request.command_id, record)

    def _path(self, command_id: str) -> Path:
        return self._records / (hashlib.sha256(command_id.encode()).hexdigest() + ".json")

    def _read(self, command_id: str) -> dict[str, object] | None:
        file = self._path(command_id)
        return json.loads(file.read_text()) if file.is_file() else None

    def _save(self, command_id: str, record: dict[str, object]) -> None:
        """The receipt saved private to the terminal's user, with the secrets its running command
        holds out of its output: a command that prints one leaves no copy on disk
        (`command_secrets.hidden`)."""
        if values := self._hiding.get(command_id, {}).values():
            record = {
                **record,
                "output": command_secrets.hidden(str(record.get("output") or ""), values),
                "watched": None
                if record.get("watched") is None
                else command_secrets.hidden(str(record["watched"]), values),
            }
        file = self._path(command_id)
        temporary = file.with_suffix(".tmp")
        descriptor = os.open(
            temporary, os.O_WRONLY | os.O_CREAT | os.O_TRUNC | os.O_NOFOLLOW, 0o600
        )
        with os.fdopen(descriptor, "w") as out:
            os.fchmod(out.fileno(), 0o600)
            out.write(json.dumps(record))
        temporary.replace(file)

    @staticmethod
    def _answer(record: dict[str, object]) -> ManagedCommand:
        # Receipts saved before `watched` existed have none.
        return ManagedCommand.model_validate(
            {key: record.get(key) for key in ManagedCommand.model_fields}
        )


# The most of one output line a watch reads, and keeps as the line it matched.
WATCH_LINE_LONGEST = 4000


class _Watch:
    """The first complete line of a command's growing output holding any of its watch's texts,
    in any case. Each line is read once, only its first `WATCH_LINE_LONGEST` characters; the
    unfinished last line waits for its end, or for the command's (`ended`)."""

    def __init__(self, watch: str) -> None:
        self._texts = [each.strip().casefold() for each in watch.split("|") if each.strip()]
        # Where the first line not yet read starts, and how far a line's end has been looked for.
        self._read = 0
        self._looked = 0

    def first_match(self, output: str, *, ended: bool = False) -> str | None:
        while self._read < len(output):
            end = output.find("\n", max(self._read, self._looked))
            if end == -1:
                self._looked = len(output)
                if not ended:
                    return None
                end = len(output)
            line = output[self._read : min(end, self._read + WATCH_LINE_LONGEST)].rstrip("\r")
            self._read = self._looked = end + 1
            folded = line.casefold()
            if any(text in folded for text in self._texts):
                return line
        return None


def _unknown(record: dict[str, object], reason: str) -> None:
    previous = str(record.get("output") or "")
    heading = reason + "\n\nCaptured output:\n" if previous else reason
    encoded = previous.encode()
    kept = encoded[: OUTPUT_LIMIT - len(heading.encode())].decode(errors="ignore")
    record.update(
        status="unknown",
        output=heading + kept,
        cut=record.get("cut") is True or kept != previous,
    )
