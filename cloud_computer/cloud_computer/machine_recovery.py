"""Persist sleep identity and reconcile authority before thawing retained task processes."""

import asyncio
import os
import uuid
from pathlib import Path
from typing import Protocol

from cloud_computer.activity import Activity
from cloud_computer.browsers import Browsers
from cloud_computer.computer import Computer
from cloud_computer.contracts import MachineRecovery, RecoveryStatus, TaskClaimRequest
from cloud_computer.contracts_base import task_digest
from cloud_computer.file_flags import NOFOLLOW, sync_folder
from cloud_computer.screen import Tickets
from cloud_computer.site_holds import SiteHolds
from cloud_computer.terminal import Terminal
from cloud_computer.workload_control import WorkloadControl
from cloud_computer.workspaces import Workspaces


class RecoveryService(Protocol):
    @property
    def site_holds(self) -> SiteHolds: ...
    @property
    def activity(self) -> Activity: ...
    @property
    def browsers(self) -> Browsers: ...
    @property
    def computer(self) -> Computer: ...
    @property
    def tickets(self) -> Tickets: ...
    @property
    def terminal(self) -> Terminal: ...
    @property
    def workspaces(self) -> Workspaces: ...


def _boot_id() -> str:
    path = Path("/proc/sys/kernel/random/boot_id")
    return path.read_text().strip() if path.is_file() else "development"


class Recovery:
    def __init__(self, data: Path, control: WorkloadControl | None, release: str) -> None:
        self._file = data / "machine-recovery.json"
        self.lock = asyncio.Lock()
        self._control, self._release = control, release
        self._boot, self._service = _boot_id(), uuid.uuid4().hex
        self._status = (
            RecoveryStatus.model_validate_json(self._file.read_text())
            if self._file.is_file()
            else RecoveryStatus()
        )
        self._origin = ""
        offset = data / "machine-sleep-offset"
        self._offset = float(offset.read_text()) if offset.is_file() else 0
        identity = data / "machine-sleep-origin"
        if identity.is_file():
            self._origin = identity.read_text()

    @property
    def available(self) -> bool:
        return self._control is not None

    async def healthy(self, *, sleeping: bool) -> bool:
        if self._control is None:
            return True
        try:
            state = await self._control.ask("status", self._status.operation_id, [])
            return sleeping or state.get("held") is False
        except (OSError, ValueError, TimeoutError):
            return False

    @property
    def status(self) -> RecoveryStatus:
        return self._status.model_copy(deep=True)

    def prepare_ordinary_stop(self) -> None:
        """A new ordinary stop must not acknowledge an earlier completed RAM recovery."""
        if self._status.phase == "awake" and self._status.mode == "hibernate":
            self._status = RecoveryStatus()
            self._save()

    async def prepare(self, service: RecoveryService, identity: str) -> None:
        """With lock held and admission closed, persist identity before freezing every task.

        Retrying the same identity is safe; failures leave admission closed for recovery.
        """
        if self._control is None or len(identity) != 32:
            raise ValueError("This machine has no verified workload fence.")
        if self._status.phase != "awake":
            if self._status.operation_id == identity:
                await self._control.ask("freeze", identity, [])
                return
            raise ValueError("A previous sleep operation still needs recovery.")
        service.browsers.checkpoint()
        checked = await self._control.ask("status", identity, [])
        self._offset = float(str(checked.get("suspend_offset", 0)))
        self.write_state(self._file.with_name("machine-sleep-offset"), str(self._offset))
        self._status = RecoveryStatus(
            operation_id=identity,
            phase="prepared",
            mode="hibernate",
            task_ids=service.browsers.retained(),
        )
        self._origin = f"{self._boot}:{self._service}"
        self.write_state(self._file.with_name("machine-sleep-origin"), self._origin)
        self._save()
        await self._control.ask("freeze", identity, [])
        service.browsers.invalidate()
        service.computer.invalidate()
        service.tickets.clear()

    async def resume(self) -> RecoveryStatus:
        """With lock held, verify root's release/time gate without releasing any task process."""
        if self._status.mode != "hibernate" or self._status.phase == "awake":
            return self.status
        if self._control is None:
            raise ValueError("The trusted workload fence is unavailable.")
        checked = await self._control.ask("status", self._status.operation_id, [])
        if checked.get("recovery_failed"):
            self._status.phase = "failed"
            self.fail()
            return self.status
        if checked.get("release") != self._release:
            self._status.phase = "updating"
            self._status.reason = "Checking updates before your computer continues…"
            self._save()
            return self.status
        self._status.phase = "reconciling"
        elapsed = float(str(checked.get("suspend_offset", 0))) - self._offset
        self._status.restore = (
            "cold"
            if self._origin != f"{self._boot}:{self._service}"
            else ("memory" if elapsed > 1 else "cancelled")
        )
        self._status.reason = (
            "Restoring your cloud computer…"
            if self._status.restore == "memory"
            else (
                "Sleep was cancelled. Checking your computer before continuing."
                if self._status.restore == "cancelled"
                else "The computer restarted. Saved files remain; unsaved changes may be lost."
            )
        )
        self._save()
        return self.status

    async def reconcile(self, service: RecoveryService, request: MachineRecovery) -> RecoveryStatus:
        """Under lock, apply complete current authority before thaw; cold recovery kills orphans.

        A failed step retains the hold. Repeating a completed reconciliation is idempotent.
        """
        if request.operation_id != self._status.operation_id:
            raise ValueError("This recovery belongs to a different sleep operation.")
        if self._status.phase == "awake":
            service.activity.resume()
            return self.status
        if self._status.phase != "reconciling" or self._control is None:
            raise ValueError("The computer is not ready for authority reconciliation.")
        states = {task.task_id: task for task in request.tasks}
        if len(states) != len(request.tasks) or set(states) != set(self._status.task_ids):
            raise ValueError("Reconcile every retained task exactly once.")
        retained: list[str] = []
        await service.terminal.recover()
        for task_id in self._status.task_ids:
            task = states[task_id]
            valid = task.state == "retained"
            group = task_digest(task_id)
            if self._status.restore == "cold":
                await self._control.ask("kill", request.operation_id, [group])
                await service.terminal.stop_task(task_id)
            if valid:
                valid = service.browsers.leases.restore_execution(
                    task_id, task.epoch, active=task.active
                )
            if valid:
                if self._status.restore != "cold":
                    retained.append(group)
            else:
                await self._control.ask("kill", request.operation_id, [group])
                await service.terminal.stop_task(task_id)
                await service.browsers.forget(task_id)
                if task.state == "deleted" or service.browsers.leases.deleted(task_id):
                    epoch = max(task.epoch, service.browsers.leases.artifact_epoch(task_id) or 0)
                    service.browsers.leases.delete(task_id, epoch)
                    service.site_holds.hand_back(task_id)
                    await service.terminal.forget(task.session_id, task_id)
                    service.workspaces.forget(task_id)
                else:
                    service.browsers.leases.stop(task_id, task.epoch)
        for task_id in self._status.task_ids:
            group = task_digest(task_id)
            if group in retained and (
                service.browsers.leases.stopped(task_id) or service.browsers.leases.deleted(task_id)
            ):
                retained.remove(group)
                await self._control.ask("kill", request.operation_id, [group])
        await self._control.ask("release", request.operation_id, retained)
        service.browsers.invalidate()
        service.computer.invalidate()
        service.tickets.clear()
        self._status.phase = "awake"
        self._status.reason = (
            "Your computer resumed."
            if self._status.restore == "memory"
            else "The computer restarted. Saved files remain; unsaved changes may be lost."
            if self._status.restore == "cold"
            else "Your computer is ready."
        )
        self._save()
        service.activity.resume()
        return self.status

    async def revoke(
        self, service: RecoveryService, request: TaskClaimRequest, *, deleted: bool
    ) -> None:
        """Record revocations behind the admission hold without thawing or waiting on Chrome."""
        leases = service.browsers.leases
        if deleted:
            leases.delete(request.task_id, request.epoch)
        elif not leases.stop(request.task_id, request.epoch, browser_only=request.browser_only):
            return
        if not deleted and request.browser_only:
            return
        async with self.lock:
            if self._status.mode == "hibernate" and self._status.phase != "awake":
                if request.task_id not in self._status.task_ids:
                    self._status.task_ids.append(request.task_id)
                self._save()
                return
            if self._control is not None and self._status.operation_id:
                group = task_digest(request.task_id)
                await self._control.ask("kill", self._status.operation_id, [group])
            await service.terminal.stop_task(request.task_id)
            await service.browsers.forget(request.task_id)
            if deleted:
                await service.terminal.forget(request.session_id, request.task_id)
                service.workspaces.forget(request.task_id)
                service.site_holds.hand_back(request.task_id)

    def fail(self) -> None:
        self._status.reason = "Cloud computer recovery needs attention. Saved files remain."
        self._save()

    def _save(self) -> None:
        self.write_state(self._file, self._status.model_dump_json())

    @staticmethod
    def write_state(path: Path, text: str) -> None:
        path.parent.mkdir(parents=True, exist_ok=True)
        temporary = path.with_suffix(".next")
        descriptor = os.open(temporary, os.O_WRONLY | os.O_CREAT | os.O_TRUNC | NOFOLLOW, 0o600)
        with os.fdopen(descriptor, "w") as stream:
            stream.write(text)
            stream.flush()
            os.fsync(stream.fileno())
        temporary.replace(path)
        sync_folder(path.parent)
