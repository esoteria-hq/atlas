"""Root-only cgroup v2 fencing; child registration cannot thaw, kill or install software."""

import asyncio
import contextlib
import grp
import json
import logging
import os
import pwd
import re
import socket
import struct
import sys
import time
from pathlib import Path
from typing import Any, cast

from cloud_computer.workload_control import SOCKET

ROOT = (
    Path("/sys/fs/cgroup") / f"atlas-cloud-workloads-{Path('/etc/machine-id').read_text().strip()}"
)
STATE = Path("/var/lib/cloud-computer-control/state.json")
RELEASE = Path("/run/cloud-computer-control/release-ready")
_GROUP = re.compile(r"^[a-f0-9]{64}$")
_OPERATION = re.compile(r"^[a-f0-9]{32}$")
logger = logging.getLogger(__name__)


def suspend_offset() -> float:
    return time.clock_gettime(7) - time.monotonic()


def verified_release() -> str:
    if not RELEASE.is_file():
        return ""
    marker = json.loads(RELEASE.read_text())
    return (
        str(marker["release"])
        if abs(float(marker["suspend_offset"]) - suspend_offset()) < 1
        else ""
    )


class Keeper:
    def __init__(self) -> None:
        ROOT.mkdir(exist_ok=True)
        self._state: dict[str, Any] = json.loads(STATE.read_text()) if STATE.exists() else {}

    def _save(self) -> None:
        STATE.parent.mkdir(parents=True, exist_ok=True, mode=0o700)
        temporary = STATE.with_suffix(".next")
        descriptor = os.open(
            temporary, os.O_WRONLY | os.O_CREAT | os.O_TRUNC | os.O_NOFOLLOW, 0o600
        )
        with os.fdopen(descriptor, "w") as stream:
            json.dump(self._state, stream)
            stream.flush()
            os.fsync(stream.fileno())
        temporary.replace(STATE)

    def answer(self, request: dict[str, Any], pid: int, uid: int) -> dict[str, object]:
        raw_groups: object = request.get("groups", [])
        groups = cast(list[Any], raw_groups)
        if (
            not isinstance(raw_groups, list)
            or len(groups) > 128
            or any(not isinstance(group, str) or not _GROUP.fullmatch(group) for group in groups)
        ):
            raise ValueError("Invalid task groups")
        operation = request.get("operation")
        allowed = {pwd.getpwnam(name).pw_uid for name in ("cc-browser", "cc-terminal")}
        if operation == "register":
            if uid not in allowed or len(groups) != 1 or self._state.get("held"):
                raise ValueError("Workload registration is closed")
            group = ROOT / groups[0]
            group.mkdir(exist_ok=True)
            group = group / ("terminal" if uid == pwd.getpwnam("cc-terminal").pw_uid else "browser")
            group.mkdir(exist_ok=True)
            (group / "cgroup.procs").write_text(str(pid))
            return {"ok": True}
        if uid != 0 and not self._guard(pid, uid):
            raise ValueError("Only the service guard controls workload recovery")
        identity = request.get("operation_id", "")
        if operation == "status":
            attempts = STATE.with_name("resume-attempts.json")
            journal: dict[str, Any] = json.loads(attempts.read_text()) if attempts.is_file() else {}
            return {
                "ok": True,
                "release": verified_release(),
                "suspend_offset": suspend_offset(),
                "held": bool(self._state.get("held")),
                "operation_id": self._state.get("operation_id", ""),
                "recovery_failed": bool(journal.get("failed"))
                and journal.get("operation_id") == self._state.get("operation_id"),
            }
        if not isinstance(identity, str) or not _OPERATION.fullmatch(identity):
            raise ValueError("Invalid operation identity")
        if self._state.get("held") and self._state.get("operation_id") != identity:
            raise ValueError("A different sleep operation owns the fence")
        if operation == "freeze":
            self._state = {"held": True, "operation_id": identity}
            self._save()
            RELEASE.unlink(missing_ok=True)
            for group in ROOT.iterdir():
                if not group.is_dir():
                    continue
                (group / "cgroup.freeze").write_text("1")
            deadline = time.monotonic() + 5
            for group in ROOT.iterdir():
                if not group.is_dir():
                    continue
                while "frozen 1" not in (group / "cgroup.events").read_text():
                    if time.monotonic() >= deadline:
                        raise TimeoutError("Workload did not freeze")
                    time.sleep(0.01)
        elif operation == "kill":
            for identity in groups:
                self.kill(ROOT / identity)
        elif operation == "release":
            if not verified_release():
                raise ValueError("The trusted resume hook has not verified the release")
            for group in ROOT.iterdir():
                if group.name not in groups:
                    self.kill(group)
            for identity in groups:
                group = ROOT / identity
                if group.exists():
                    (group / "cgroup.freeze").write_text("0")
            self._state["held"] = False
            self._save()
        else:
            raise ValueError("Unknown workload operation")
        return {"ok": True}

    @staticmethod
    def kill(group: Path) -> None:
        """Root's caller must retain admission while every descendant drains, or fail held."""
        if group.is_dir():
            (group / "cgroup.kill").write_text("1")
            (group / "cgroup.freeze").write_text("0")
            deadline = time.monotonic() + 5
            while "populated 1" in (group / "cgroup.events").read_text():
                if time.monotonic() >= deadline:
                    raise TimeoutError("Old workload processes have not drained")
                time.sleep(0.01)

    @staticmethod
    def _guard(pid: int, uid: int) -> bool:
        if uid != pwd.getpwnam("cc-browser").pw_uid:
            return False
        return any(
            line.endswith("/cloud-computer.service")
            for line in Path(f"/proc/{pid}/cgroup").read_text().splitlines()
        )


async def serve() -> None:
    keeper = Keeper()
    lock = asyncio.Lock()

    async def handle(reader: asyncio.StreamReader, writer: asyncio.StreamWriter) -> None:
        try:
            peer = writer.get_extra_info("socket")
            pid, uid, _ = struct.unpack("3i", peer.getsockopt(socket.SOL_SOCKET, 17, 12))
            async with asyncio.timeout(10):
                request = json.loads(await reader.readline())
            async with lock:
                answer = await asyncio.to_thread(keeper.answer, request, pid, uid)
        except (OSError, ValueError, TimeoutError, KeyError, TypeError) as error:
            logger.warning("Workload control refused an operation (%s)", type(error).__name__)
            answer = {"ok": False}
        try:
            writer.write(json.dumps(answer).encode() + b"\n")
            await writer.drain()
        finally:
            writer.close()
            with contextlib.suppress(OSError):
                await writer.wait_closed()

    SOCKET.parent.mkdir(parents=True, exist_ok=True, mode=0o755)
    SOCKET.unlink(missing_ok=True)
    server = await asyncio.start_unix_server(handle, path=SOCKET, limit=65_536)
    os.chmod(SOCKET, 0o660)
    os.chown(SOCKET, 0, grp.getgrnam("cc-shared").gr_gid)
    async with server:
        await server.serve_forever()


def drain_terminal() -> None:
    """Root drains detached children before a runner publishes another writer generation."""
    if os.getuid() != 0:
        raise PermissionError("Only root drains a lost executor")
    if ROOT.exists():
        for group in ROOT.glob("*/terminal"):
            Keeper.kill(group)


if __name__ == "__main__":
    if "--drain-terminal" in sys.argv:
        drain_terminal()
    else:
        asyncio.run(serve())
