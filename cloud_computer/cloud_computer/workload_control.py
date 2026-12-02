"""A root-owned workload freezer, reached over a bounded local authenticated Unix socket."""

import asyncio
import json
import os
import sys
from pathlib import Path
from typing import Any, Protocol, cast

SOCKET = Path("/run/cloud-computer-control/control.sock")
ENABLED = Path("/opt/cloud-computer/hibernation")


class WorkloadControl(Protocol):
    async def ask(
        self, operation: str, operation_id: str, groups: list[str]
    ) -> dict[str, object]: ...


class SocketControl:
    def __init__(self, socket: Path = SOCKET) -> None:
        self._socket = socket

    async def ask(self, operation: str, operation_id: str, groups: list[str]) -> dict[str, object]:
        """Refuse on a missing, incompatible or unresponsive privileged peer."""
        async with asyncio.timeout(15):
            reader, writer = await asyncio.open_unix_connection(self._socket, limit=65_536)
            try:
                writer.write(
                    json.dumps(
                        {"operation": operation, "operation_id": operation_id, "groups": groups}
                    ).encode()
                    + b"\n"
                )
                await writer.drain()
                raw: object = json.loads(await reader.readline())
                answer = cast(dict[str, object], raw)
                if not isinstance(raw, dict) or answer.get("ok") is not True:
                    raise OSError("The workload fence refused recovery.")
                return answer
            finally:
                writer.close()
                await writer.wait_closed()


def launch_arguments(
    arguments: list[str], group: str | None, ready_fd: int | None = None
) -> list[str]:
    """Register children before exec; tasks never receive the control socket in their mounts."""
    if not ENABLED.is_file():
        return arguments
    if group is None:
        raise OSError("Choose a task before launching a hibernation workload.")
    readiness = [] if ready_fd is None else ["--registered-fd", str(ready_fd)]
    return [sys.executable, "-m", "cloud_computer.workload_launch", group, *readiness, *arguments]


async def spawn_registered(
    arguments: list[str], group: str | None, **options: Any
) -> asyncio.subprocess.Process:
    """Pending native launches stay busy until root has fenced their process before exec."""
    if not await asyncio.to_thread(ENABLED.is_file):
        return await asyncio.create_subprocess_exec(*arguments, **options)
    reading, writing = os.pipe()
    loop = asyncio.get_running_loop()
    ready: asyncio.Future[bytes] = loop.create_future()

    def registered() -> None:
        if not ready.done():
            ready.set_result(os.read(reading, 1))

    process = None
    try:
        options["pass_fds"] = (*options.get("pass_fds", ()), writing)
        process = await asyncio.create_subprocess_exec(
            *launch_arguments(arguments, group, writing), **options
        )
        os.close(writing)
        writing = -1
        loop.add_reader(reading, registered)
        if await asyncio.wait_for(ready, 15) != b"1":
            raise OSError("The native app could not join its task's workload fence")
        return process
    except BaseException:
        if process is not None and process.returncode is None:
            process.kill()
            await process.wait()
        raise
    finally:
        loop.remove_reader(reading)
        os.close(reading)
        if writing >= 0:
            os.close(writing)
