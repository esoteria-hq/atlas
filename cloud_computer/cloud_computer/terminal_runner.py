"""The terminal runner client and Unix-socket server (`terminal-runner`), separated from
`LocalTerminal` so both stay focused and under the file size limit."""

from __future__ import annotations

import asyncio
import json
import os
from collections.abc import Sequence
from dataclasses import dataclass
from pathlib import Path
from typing import TYPE_CHECKING, Annotated, Any, cast

from pydantic import AfterValidator, TypeAdapter

from cloud_computer import cli_logins, command_secrets
from cloud_computer.commands import OUTPUT_LIMIT
from cloud_computer.contracts import (
    Command,
    CommandStatusRequest,
    ManagedCommand,
    ManagedRunRequest,
    NativeApp,
    RepositoryRequest,
)
from cloud_computer.contracts_base import TaskFolder
from cloud_computer.contracts_egress import EgressAllowlist, ProxyCredentialList
from cloud_computer.egress_proxy import EgressPolicy, ProxyCredential
from cloud_computer.files import FileRefusal, NoSuchFile
from cloud_computer.rep_clock import RepClock

if TYPE_CHECKING:
    from cloud_computer.terminal import LocalTerminal

_TASK_FOLDER: TypeAdapter[str | None] = TypeAdapter(TaskFolder)
_SECRETS: TypeAdapter[dict[str, str]] = TypeAdapter(
    Annotated[dict[str, str], AfterValidator(command_secrets.checked)]
)
_PROXY_CREDENTIALS: TypeAdapter[ProxyCredentialList] = TypeAdapter(ProxyCredentialList)
_EGRESS_ALLOWLIST: TypeAdapter[EgressAllowlist] = TypeAdapter(EgressAllowlist)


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
        proxy_credentials: Sequence[ProxyCredential] | None = None,
        egress_allowlist: Sequence[str] | None = None,
        egress_policy: EgressPolicy | None = None,
    ) -> Command:
        if egress_policy is not None:
            raise FileRefusal(
                "Custom EgressPolicy objects are only supported in-process; use egress_allowlist."
            )
        serialized_creds = [
            {
                "name": cred.name,
                "host": cred.host,
                "secret_value": cred.secret_value,
                "header_name": cred.header_name,
                "header_prefix": cred.header_prefix,
                "scheme": cred.scheme,
                "port": cred.port,
                "path_prefix": cred.path_prefix,
            }
            for cred in (proxy_credentials or ())
        ]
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
                "proxy_credentials": serialized_creds,
                "egress_allowlist": list(egress_allowlist)
                if egress_allowlist is not None
                else None,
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
    from cloud_computer.terminal import LocalTerminal

    socket.unlink(missing_ok=True)
    asyncio.run(_serve_runner(socket, LocalTerminal(work, sandbox=sandbox)))


async def _dispatch_runner(
    terminal: LocalTerminal, operation: str, request: dict[str, Any]
) -> dict[str, Any]:
    if operation == "repository":
        return await terminal.repository(RepositoryRequest.model_validate(request))
    if operation == "app":
        app = request["app"]
        if app not in ("terminal", "editor", "document", "spreadsheet", "files"):
            raise FileRefusal("Choose a supported native app.")
        return (
            await terminal.open_app(
                str(request["session_id"]),
                str(request["task_id"]),
                int(request["display"]),
                app,
                request.get("path"),
                _rechecked(request).folder,
            )
        ).model_dump()
    if operation == "forget":
        await terminal.forget(str(request["session_id"]), str(request["task_id"]))
        return {}
    if operation == "stop_apps":
        await terminal.stop_apps(str(request["session_id"]))
        return {}
    if operation == "start":
        return (await terminal.start(ManagedRunRequest.model_validate(request))).model_dump()
    if operation == "start_long":
        limit = int(request.pop("time_limit"))
        coding_job = coding_job_flag(request.pop("coding_job", None))
        return (
            await terminal.start_long(
                ManagedRunRequest.model_validate(request), limit, coding_job=coding_job
            )
        ).model_dump()
    if operation == "status":
        return (await terminal.status(CommandStatusRequest.model_validate(request))).model_dump()
    if operation == "active":
        return {"active": await terminal.active(include_apps=request.get("include_apps") is True)}
    if operation == "task_active":
        return {"active": await terminal.task_active(str(request["task_id"]))}
    if operation == "stop_task":
        await terminal.stop_task(str(request["task_id"]))
        return {"stopped": True}
    if operation == "quiesce":
        await terminal.quiesce()
        return {"stopped": True}
    if operation == "recover":
        await terminal.recover()
        return {}
    if operation == "stop":
        only = request.get("command_id")
        await terminal.stop(str(request["session_id"]), str(only) if only else None)
        return {}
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
        proxy_credentials=rechecked.proxy_credentials,
        egress_allowlist=rechecked.egress_allowlist,
    )
    return ran.model_dump()


async def _serve_runner(socket: Path, terminal: LocalTerminal) -> None:
    async def answer(reader: asyncio.StreamReader, writer: asyncio.StreamWriter) -> None:
        try:
            request = json.loads(await reader.readline())
            terminal.rep_clock.heard(request.pop("timezone", None))
            operation = str(request.pop("op"))
            reply = await _dispatch_runner(terminal, operation, request)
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
    proxy_credentials: tuple[ProxyCredential, ...]
    egress_allowlist: list[str] | None


def _rechecked(request: dict[str, Any]) -> _Rechecked:
    """A request's task folder, secrets, and egress credentials checked again by the runner: it
    binds the folder writable, so it must stay in the home folder, and the service forwarding
    them runs as the browser's user."""
    specs = _PROXY_CREDENTIALS.validate_python(request.get("proxy_credentials") or [])
    return _Rechecked(
        _TASK_FOLDER.validate_python(request.get("folder")),
        _SECRETS.validate_python(request.get("secrets") or {}),
        tuple(spec.to_credential() for spec in specs),
        _EGRESS_ALLOWLIST.validate_python(request.get("egress_allowlist")),
    )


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
