"""The terminal: commands Atlas runs on its cloud computer, for files and data."""

import asyncio
import contextlib
import json
import os
import secrets
import shlex
import signal
from collections.abc import Callable
from contextvars import ContextVar
from dataclasses import dataclass
from pathlib import Path
from typing import Annotated, Any, Protocol, cast

from pydantic import AfterValidator, TypeAdapter

from cloud_computer import cli_logins, command_secrets, repository_terminal
from cloud_computer.commands import OUTPUT_LIMIT, Commands
from cloud_computer.contracts import (
    Command,
    CommandStatusRequest,
    ManagedCommand,
    ManagedRunRequest,
    NativeApp,
    RepositoryRequest,
)
from cloud_computer.contracts_base import TaskFolder, task_digest
from cloud_computer.files import FileRefusal, NoSuchFile
from cloud_computer.native_idle import drained
from cloud_computer.rep_clock import RepClock
from cloud_computer.storage import Storage
from cloud_computer.terminal_sandbox import (
    APP_FILES,
    InHome,
    OldFolders,
    SeenLogins,
    app_arguments,
    clean_environment,
    sandbox_arguments,
    seen_logins,
)
from cloud_computer.workload_control import ENABLED, spawn_registered
from cloud_computer.workspaces import Workspaces

_CHUNK = 65_536
LONGEST_MANAGED_SECONDS = 24 * 60 * 60
_GUI: ContextVar[int | None] = ContextVar("terminal_display", default=None)
_SUSPENDABLE: ContextVar[str | None] = ContextVar("suspendable_app", default=None)
_TASK_FOLDER: TypeAdapter[str | None] = TypeAdapter(TaskFolder)
_SECRETS: TypeAdapter[dict[str, str]] = TypeAdapter(
    Annotated[dict[str, str], AfterValidator(command_secrets.checked)]
)
_APPS_A_PERSON_LOGS_IN_FROM = frozenset({"terminal"})


class Terminal(Protocol):
    async def run(
        self,
        session_id: str,
        command: str,
        time_limit: int,
        task_id: str | None = None,
        *,
        cli_logins: bool = False,
        folder: str | None = None,
        secrets: dict[str, str] | None = None,
        coding_job: cli_logins.CodingJobScope = False,
    ) -> Command:
        """Run `command`; a `coding_job`'s sees none of the user's logins but its coding agents'
        own folders (`terminal_sandbox.seen_logins`)."""
        ...

    async def repository(self, request: RepositoryRequest) -> dict[str, str]: ...

    async def stop(self, session_id: str, command_id: str | None = None) -> None: ...

    async def start(self, request: ManagedRunRequest) -> ManagedCommand: ...

    async def start_long(
        self,
        request: ManagedRunRequest,
        time_limit: int,
        *,
        coding_job: cli_logins.CodingJobScope = False,
    ) -> ManagedCommand:
        """Start a managed command the service itself keeps longer than the terminal's hour
        (a coding job's server), up to `LONGEST_MANAGED_SECONDS`; a `coding_job`'s sees logins
        as `run` says."""
        ...

    async def status(self, request: CommandStatusRequest) -> ManagedCommand: ...

    async def active(self, *, include_apps: bool = False) -> bool: ...

    async def task_active(self, task_id: str) -> bool:
        """Whether a command or app of `task_id` is running."""
        ...

    async def aclose(self) -> None: ...

    async def quiesce(self) -> None: ...

    async def recover(self) -> None: ...

    async def stop_task(self, task_id: str) -> None: ...

    async def open_app(
        self,
        session_id: str,
        task_id: str,
        display: int,
        app: NativeApp,
        path: str | None,
        folder: str | None = None,
    ) -> ManagedCommand: ...

    async def stop_apps(self, session_id: str) -> None: ...

    async def forget(self, session_id: str, task_id: str) -> None: ...


class LocalTerminal:
    """Runs commands as this process's own user, in `work`, on the user's clock."""

    def __init__(
        self, work: Path, *, sandbox: bool = False, rep_clock: RepClock | None = None
    ) -> None:
        self._work = work
        self._sandbox = sandbox
        self.rep_clock = rep_clock or RepClock()
        self._workspaces = Workspaces(work.parent)
        self._commands = Commands(self, work.parent / "commands")
        self._storage = Storage(work.parent)
        self._full: set[int] = set()
        self._calls: dict[asyncio.Task[object], tuple[str, str | None]] = {}
        self._running: dict[str, set[asyncio.subprocess.Process]] = {}
        self._stopped: set[int] = set()
        self._apps: set[int] = set()
        self._quiet_apps: set[int] = set()
        self._quiet_commands: set[str] = set()
        self._app_launches: dict[tuple[str, str, str | None], str] = {}

    def folder(self, task_id: str, name: str) -> Path:
        return self._workspaces.folder(task_id, name)

    @property
    def workspaces(self) -> Workspaces:
        return self._workspaces

    async def repository(self, request: RepositoryRequest) -> dict[str, str]:
        return await repository_terminal.work(self, request, self._work.parent, self._sandbox)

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
        coding_job: cli_logins.CodingJobScope = False,
    ) -> Command:
        caller = asyncio.current_task()
        if caller is not None:
            self._calls[cast(asyncio.Task[object], caller)] = (session_id, task_id)
        try:
            return await self._execute(
                session_id,
                command,
                time_limit,
                task_id,
                on_output,
                cli_logins,
                folder,
                secrets,
                coding_job,
            )
        finally:
            if caller is not None:
                self._calls.pop(cast(asyncio.Task[object], caller), None)

    async def _execute(
        self,
        session_id: str,
        command: str,
        time_limit: int,
        task_id: str | None,
        on_output: Callable[[bytes, bool], None] | None,
        cli_logins: bool,
        folder: str | None,
        secrets: dict[str, str] | None = None,
        coding_job: cli_logins.CodingJobScope = False,
    ) -> Command:
        self._storage.admit()
        process, display = await self._launch(
            command, task_id, cli_logins, folder, secrets, coding_job
        )
        self._running.setdefault(session_id, set()).add(process)
        if display is not None:
            self._apps.add(process.pid)
            if quiet_command := _SUSPENDABLE.get():
                self._quiet_apps.add(process.pid)
                self._quiet_commands.add(quiet_command)
        output = asyncio.ensure_future(_read(process, on_output))
        watching = asyncio.create_task(self._watch_storage(process))
        timed_out = False
        try:
            await asyncio.wait_for(process.wait(), time_limit)
        except TimeoutError:
            timed_out = True
            _kill(process)
            await process.wait()
        except asyncio.CancelledError:
            _kill(process)
            await process.wait()
            await output
            raise
        finally:
            _kill(process)
            watching.cancel()
            await asyncio.gather(watching, return_exceptions=True)
            self._running[session_id].discard(process)
            self._apps.discard(process.pid)
            self._quiet_apps.discard(process.pid)
            if quiet_command := _SUSPENDABLE.get():
                self._quiet_commands.discard(quiet_command)
        kept, cut = await output
        stopped = process.pid in self._stopped
        self._stopped.discard(process.pid)
        full = process.pid in self._full
        self._full.discard(process.pid)
        if full:
            kept += b"\nStorage is full or at its reserve. The command paused; saved files remain."
        killed = timed_out or stopped or full
        return Command(
            exit_code=None if killed else process.returncode,
            output=kept.decode(errors="replace"),
            timed_out=timed_out,
            stopped=stopped or full,
            cut=cut,
        )

    async def _launch(
        self,
        command: str,
        task_id: str | None,
        with_logins: bool,
        folder: str | None = None,
        secrets: dict[str, str] | None = None,
        coding_job: cli_logins.CodingJobScope = False,
    ) -> tuple[asyncio.subprocess.Process, int | None]:
        transfer = repository_terminal.INPUT.get()
        if folder is not None:
            work = self._workspaces.task_folder(folder)
            seen: InHome | OldFolders = InHome(self._workspaces.home(), work)
        else:
            work = self._workspaces.folder(task_id, "work")
            seen = OldFolders(work, self._workspaces.folder(task_id, "downloads"))
        signed_in = (with_logins or folder is not None) and transfer is None
        logins = (
            seen_logins(self._work.parent, seen, sandboxed=self._sandbox, coding_job=coding_job)
            if signed_in
            else SeenLogins()
        )
        descriptor: int | None = None
        try:
            arguments = (
                sandbox_arguments(seen, command, logins.bound, logins.folders, logins.hidden)
                if self._sandbox
                else ["/bin/bash", "-c", command]
            )
            if transfer is not None and self._sandbox:
                arguments = [
                    *arguments[:-3],
                    "--ro-bind-data",
                    str(transfer),
                    "/run/repository.json",
                    *arguments[-3:],
                ]
            if (display := _GUI.get()) is not None:
                apps = self._workspaces.task_root(task_id) / "apps" if folder else None
                arguments, descriptor = app_arguments(
                    arguments, self._workspaces, task_id, display, apps
                )
            launch = asyncio.create_task(
                spawn_registered(
                    arguments,
                    task_digest(task_id) if task_id else None,
                    cwd=work,
                    stdout=asyncio.subprocess.PIPE,
                    stderr=asyncio.subprocess.STDOUT,
                    stdin=asyncio.subprocess.DEVNULL,
                    start_new_session=True,
                    env={
                        **clean_environment(seen.home(sandboxed=self._sandbox)),
                        **command_secrets.environment(None if transfer is not None else secrets),
                        **logins.environment,
                        **self.rep_clock.environment(),
                    },
                    pass_fds=tuple(
                        fd for fd in (descriptor, transfer, *logins.descriptors()) if fd is not None
                    ),
                )
            )
            try:
                process = await asyncio.shield(launch)
            except asyncio.CancelledError:
                process = await launch
                _kill(process)
                await process.communicate()
                raise
        finally:
            for opened in (descriptor, *logins.descriptors()):
                if opened is not None:
                    os.close(opened)
        return process, display

    async def _watch_storage(self, process: asyncio.subprocess.Process) -> None:
        while process.returncode is None:
            await asyncio.sleep(0.2)
            try:
                await asyncio.to_thread(self._storage.admit)
            except FileRefusal:
                self._full.add(process.pid)
                _kill(process)
                return

    async def stop(self, session_id: str, command_id: str | None = None) -> None:
        """Kill the session's running commands, or only the managed command `command_id`."""
        if command_id is None:
            for process in list(self._running.get(session_id, ())):
                self._stopped.add(process.pid)
                _kill(process)
        await self._commands.cancel(session_id, only=command_id)

    async def open_app(
        self,
        session_id: str,
        task_id: str,
        display: int,
        app: NativeApp,
        path: str | None,
        folder: str | None = None,
    ) -> ManagedCommand:
        """Open a native app on the task's display: given its task folder, in the home folder as
        its commands run; otherwise in its old `/work` and `/downloads`."""
        if not self._sandbox or not 100 <= display <= 107:
            raise FileRefusal("Native apps require the Linux task sandbox and owned display.")
        if folder is not None:
            start = self._workspaces.task_folder(folder)
            target = shlex.quote(str(self._in_home(task_id, folder, path))) if path else ""
            untitled, browsed = str(start / "untitled.txt"), str(start)
            (self._workspaces.task_root(task_id) / "apps").mkdir(
                parents=True, exist_ok=True, mode=0o700
            )
            profiles = f"file://{APP_FILES}"
        else:
            if path is not None and (
                ".." in path.split("/") or not path.startswith(("work/", "downloads/"))
            ):
                raise FileRefusal("Open a file in this task's own folders.")
            target = shlex.quote("/" + path) if path else ""
            untitled, browsed, profiles = "/work/untitled.txt", "/work", "file:///work"
        commands = {
            "terminal": "/usr/bin/xfce4-terminal --disable-server --show-menubar "
            "--execute /bin/bash --rcfile /opt/cloud-computer/infra/desktop/bashrc",
            "editor": "/usr/bin/mousepad --disable-server " + (target or shlex.quote(untitled)),
            "document": "/usr/bin/libreoffice --nologo --norestore --writer",
            "spreadsheet": "/usr/bin/libreoffice --nologo --norestore --calc",
            "files": "/usr/bin/thunar " + (target or shlex.quote(browsed)),
        }
        command = (
            "/usr/bin/dbus-run-session --config-file "
            "/opt/cloud-computer/infra/desktop/native-session.conf -- " + commands[app]
        )
        if app in {"document", "spreadsheet"}:
            profile = f"{profiles}/.office-{app}-private"
            command += " " + shlex.quote("-env:UserInstallation=" + profile) + " " + target
        launch = (task_id, app, path)
        command_id = self._app_launches.get(launch, f"ui:{task_id}:{app}:{path}")
        try:
            previous = self._commands.status(
                CommandStatusRequest(
                    session_id=session_id, task_id=task_id, trigger="chat", command_id=command_id
                )
            )
        except NoSuchFile:
            pass
        else:
            if previous.status != "running":
                command_id = f"ui:{task_id}:{app}:{secrets.token_hex(8)}"
        self._app_launches[launch] = command_id
        request = ManagedRunRequest(
            session_id=session_id,
            trigger="chat",
            task_id=task_id,
            command_id=command_id,
            command=command,
            timeout=3600,
            cli_logins=app in _APPS_A_PERSON_LOGS_IN_FROM,
            folder=folder,
        )
        token = _GUI.set(display)
        quiet = _SUSPENDABLE.set(
            request.command_id if app in {"editor", "document", "spreadsheet"} else None
        )
        try:
            return await self.start(request)
        finally:
            _GUI.reset(token)
            _SUSPENDABLE.reset(quiet)

    def _in_home(self, task_id: str, folder: str, path: str) -> Path:
        found = self._workspaces.files(task_id, folder).in_home(path)
        if found is None:
            raise FileRefusal("Open a file in the home folder.")
        return self._workspaces.home().joinpath(*found[0])

    async def stop_apps(self, session_id: str) -> None:
        for process in list(self._running.get(session_id, ())):
            if process.pid in self._apps:
                self._stopped.add(process.pid)
                _kill(process)

        await self._commands.cancel(session_id, apps_only=True)

    async def forget(self, session_id: str, task_id: str) -> None:
        await self.stop_task(task_id)
        self._app_launches = {
            launch: identity
            for launch, identity in self._app_launches.items()
            if launch[0] != task_id
        }
        self._commands.forget(task_id)
        self._workspaces.forget_terminal_files(task_id)

    async def start(self, request: ManagedRunRequest) -> ManagedCommand:
        self._storage.admit()
        return self._commands.start(request)

    async def start_long(
        self,
        request: ManagedRunRequest,
        time_limit: int,
        *,
        coding_job: cli_logins.CodingJobScope = False,
    ) -> ManagedCommand:
        if not 1 <= time_limit <= LONGEST_MANAGED_SECONDS:
            raise FileRefusal(f"A long command runs at most {LONGEST_MANAGED_SECONDS} seconds.")
        self._storage.admit()
        return self._commands.start(request, time_limit=time_limit, coding_job=coding_job)

    async def status(self, request: CommandStatusRequest) -> ManagedCommand:
        return self._commands.status(request)

    async def active(self, *, include_apps: bool = False) -> bool:
        if include_apps or not ENABLED.is_file():
            return self._commands.active or any(self._running.values())
        busy = self._commands.active_except(self._quiet_commands) or any(
            process.pid not in self._quiet_apps
            for processes in self._running.values()
            for process in processes
        )
        return busy or not await drained(set(self._quiet_apps))

    async def task_active(self, task_id: str) -> bool:
        return any(owner == task_id for _, owner in self._calls.values())

    async def stop_task(self, task_id: str) -> None:
        await self._commands.cancel_task(task_id)
        calls = [call for call, owner in list(self._calls.items()) if owner[1] == task_id]
        for call in calls:
            if not call.cancelling():
                call.cancel()
        await asyncio.gather(*calls, return_exceptions=True)

    async def quiesce(self) -> None:
        await self.aclose()

    async def recover(self) -> None:
        await self._commands.expire(self._quiet_commands)

    async def aclose(self) -> None:
        calls = list(self._calls)
        for call in calls:
            if not call.cancelling():
                call.cancel()
        await asyncio.gather(*calls, return_exceptions=True)
        for session in list(self._running):
            await self.stop(session)
        await self._commands.aclose()


class RunnerTerminal:
    """Runs commands in `terminal-runner`, the terminal user's process, over its socket; each ask
    carries the user's clock, which the runner checks again before it keeps it."""

    def __init__(self, socket: Path, *, rep_clock: RepClock | None = None) -> None:
        self._socket = socket
        self._rep_clock = rep_clock or RepClock()

    async def repository(self, request: RepositoryRequest) -> dict[str, str]:
        return {
            k: str(v)
            for k, v in (await self._ask({"op": "repository", **request.model_dump()})).items()
        }

    async def run(
        self,
        session_id: str,
        command: str,
        time_limit: int,
        task_id: str | None = None,
        *,
        cli_logins: bool = False,
        folder: str | None = None,
        secrets: dict[str, str] | None = None,
        coding_job: cli_logins.CodingJobScope = False,
    ) -> Command:
        answer = await self._ask(
            {
                "op": "run",
                "session_id": session_id,
                "command": command,
                "time_limit": time_limit,
                "task_id": task_id,
                "cli_logins": cli_logins,
                "folder": folder,
                "secrets": secrets or {},
                "coding_job": coding_job,
            }
        )
        return Command.model_validate(answer)

    async def stop(self, session_id: str, command_id: str | None = None) -> None:
        await self._ask({"op": "stop", "session_id": session_id, "command_id": command_id})

    async def start(self, request: ManagedRunRequest) -> ManagedCommand:
        return ManagedCommand.model_validate(
            await self._ask({"op": "start", **request.model_dump()})
        )

    async def start_long(
        self,
        request: ManagedRunRequest,
        time_limit: int,
        *,
        coding_job: cli_logins.CodingJobScope = False,
    ) -> ManagedCommand:
        asked = {"op": "start_long", "time_limit": time_limit, "coding_job": coding_job}
        return ManagedCommand.model_validate(await self._ask({**asked, **request.model_dump()}))

    async def status(self, request: CommandStatusRequest) -> ManagedCommand:
        return ManagedCommand.model_validate(
            await self._ask({"op": "status", **request.model_dump()})
        )

    async def open_app(
        self,
        session_id: str,
        task_id: str,
        display: int,
        app: NativeApp,
        path: str | None,
        folder: str | None = None,
    ) -> ManagedCommand:
        return ManagedCommand.model_validate(
            await self._ask(
                {
                    "op": "app",
                    "session_id": session_id,
                    "task_id": task_id,
                    "display": display,
                    "app": app,
                    "path": path,
                    "folder": folder,
                }
            )
        )

    async def stop_apps(self, session_id: str) -> None:
        await self._ask({"op": "stop_apps", "session_id": session_id})

    async def forget(self, session_id: str, task_id: str) -> None:
        await self._ask({"op": "forget", "session_id": session_id, "task_id": task_id})

    async def active(self, *, include_apps: bool = False) -> bool:
        return bool((await self._ask({"op": "active", "include_apps": include_apps})).get("active"))

    async def task_active(self, task_id: str) -> bool:
        return bool((await self._ask({"op": "task_active", "task_id": task_id})).get("active"))

    async def stop_task(self, task_id: str) -> None:
        await self._ask({"op": "stop_task", "task_id": task_id})

    async def quiesce(self) -> None:
        await self._ask({"op": "quiesce"})

    async def recover(self) -> None:
        await self._ask({"op": "recover"})

    async def aclose(self) -> None:
        """Closing the connection leaves managed work running in the runner."""

    async def _ask(self, request: dict[str, object]) -> dict[str, object]:
        reader, writer = await asyncio.open_unix_connection(self._socket, limit=2 * OUTPUT_LIMIT)
        try:
            asked = {**request, "timezone": self._rep_clock.zone}
            writer.write(json.dumps(asked).encode() + b"\n")
            await writer.drain()
            answer = json.loads(await reader.readline())
            if "error" in answer:
                if answer.get("not_found") is True:
                    raise NoSuchFile(str(answer["error"]))
                raise FileRefusal(str(answer["error"]))
            return answer
        finally:
            writer.close()


def run_runner(socket: Path, work: Path, *, sandbox: bool = False) -> None:
    """`terminal-runner`: run each request's command with a `LocalTerminal`, one JSON line in and
    one out per connection, until the process is stopped."""
    socket.unlink(missing_ok=True)
    asyncio.run(_serve_runner(socket, LocalTerminal(work, sandbox=sandbox)))


async def _serve_runner(socket: Path, terminal: LocalTerminal) -> None:
    async def answer(reader: asyncio.StreamReader, writer: asyncio.StreamWriter) -> None:
        try:
            request = json.loads(await reader.readline())
            terminal.rep_clock.heard(request.pop("timezone", None))
            operation = request.pop("op")
            if operation == "repository":
                reply = await terminal.repository(RepositoryRequest.model_validate(request))
            elif operation == "app":
                app = request["app"]
                if app not in ("terminal", "editor", "document", "spreadsheet", "files"):
                    raise FileRefusal("Choose a supported native app.")
                reply = (
                    await terminal.open_app(
                        str(request["session_id"]),
                        str(request["task_id"]),
                        int(request["display"]),
                        app,
                        request.get("path"),
                        _rechecked(request).folder,
                    )
                ).model_dump()
            elif operation == "forget":
                await terminal.forget(str(request["session_id"]), str(request["task_id"]))
                reply = {}
            elif operation == "stop_apps":
                await terminal.stop_apps(str(request["session_id"]))
                reply = {}
            elif operation == "start":
                reply = (
                    await terminal.start(ManagedRunRequest.model_validate(request))
                ).model_dump()
            elif operation == "start_long":
                limit = int(request.pop("time_limit"))
                coding_job = coding_job_flag(request.pop("coding_job", None))
                reply = (
                    await terminal.start_long(
                        ManagedRunRequest.model_validate(request), limit, coding_job=coding_job
                    )
                ).model_dump()
            elif operation == "status":
                reply = (
                    await terminal.status(CommandStatusRequest.model_validate(request))
                ).model_dump()
            elif operation == "active":
                reply = {
                    "active": await terminal.active(
                        include_apps=request.get("include_apps") is True
                    )
                }
            elif operation == "task_active":
                reply = {"active": await terminal.task_active(str(request["task_id"]))}
            elif operation == "stop_task":
                await terminal.stop_task(str(request["task_id"]))
                reply = {"stopped": True}
            elif operation == "quiesce":
                await terminal.quiesce()
                reply = {"stopped": True}
            elif operation == "recover":
                await terminal.recover()
                reply = {}
            elif operation == "stop":
                only = request.get("command_id")
                await terminal.stop(str(request["session_id"]), str(only) if only else None)
                reply = {}
            else:
                rechecked = _rechecked(request)
                ran = await terminal.run(
                    str(request["session_id"]),
                    str(request["command"]),
                    int(request["time_limit"]),
                    request.get("task_id"),
                    cli_logins=request.get("cli_logins") is True,
                    folder=rechecked.folder,
                    secrets=rechecked.secrets,
                    coding_job=coding_job_flag(request.get("coding_job")),
                )
                reply = ran.model_dump()
            writer.write(json.dumps(reply).encode() + b"\n")
            await writer.drain()
        except (FileRefusal, OSError, ValueError) as error:
            failed: dict[str, object] = {"error": str(error)}
            if isinstance(error, NoSuchFile):
                failed["not_found"] = True
            writer.write(json.dumps(failed).encode() + b"\n")
            await writer.drain()
        finally:
            writer.close()

    server = await asyncio.start_unix_server(answer, path=socket, limit=70_000_000)
    os.chmod(socket, 0o660)
    async with server:
        await server.serve_forever()


@dataclass(frozen=True)
class _Rechecked:
    folder: str | None
    secrets: dict[str, str]


def _rechecked(request: dict[str, Any]) -> _Rechecked:
    """A request's task folder and secrets checked again by the runner: it binds the folder
    writable, so it must stay in the home folder, and the service forwarding both runs as the
    browser's user."""
    return _Rechecked(
        _TASK_FOLDER.validate_python(request.get("folder")),
        _SECRETS.validate_python(request.get("secrets") or {}),
    )


async def _read(
    process: asyncio.subprocess.Process,
    on_output: Callable[[bytes, bool], None] | None = None,
) -> tuple[bytes, bool]:
    assert process.stdout is not None
    kept = bytearray()
    cut = False
    while chunk := await process.stdout.read(_CHUNK):
        room = OUTPUT_LIMIT - len(kept)
        changed = room > 0 or not cut
        kept += chunk[:room]
        cut = cut or len(chunk) > room
        if changed and on_output:
            on_output(bytes(kept), cut)
    return bytes(kept), cut


def coding_job_flag(value: object) -> cli_logins.CodingJobScope:
    """Validate the `coding_job` scope crossing the runner Unix socket."""
    if value is True:
        return True
    if isinstance(value, str) and value in ("atlas", "pi", "claude_code", "codex"):
        return value
    if isinstance(value, dict):
        entry = cast(dict[str, object], value)
        if entry.get("agent") != "acp":
            return False
        raw_id = entry.get("id")
        raw_dirs = entry.get("state_dirs", [])
        if not isinstance(raw_id, str) or not isinstance(raw_dirs, list):
            return False
        items = cast(list[object], raw_dirs)
        if not all(isinstance(each, str) for each in items):
            return False
        try:
            slug = cli_logins.validate_harness_slug(raw_id)
            dirs = [cli_logins.validate_harness_state_dir(each) for each in cast(list[str], items)]
        except ValueError:
            return False
        if len(dirs) > 4:
            return False
        return {"agent": "acp", "id": slug, "state_dirs": dirs}
    return False


def _kill(process: asyncio.subprocess.Process) -> None:
    with contextlib.suppress(ProcessLookupError):
        os.killpg(process.pid, signal.SIGKILL)
