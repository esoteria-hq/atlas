"""Root fences lost process registries before a fresh HTTP guard can allocate another writer."""

import asyncio
import grp
import json
import os
import pwd
import uuid
from pathlib import Path

from cloud_computer.contracts import RecoveryStatus
from cloud_computer.contracts_base import task_digest
from cloud_computer.machine_recovery import Recovery
from cloud_computer.restore_data import clear_profile_locks, validate_directories
from cloud_computer.workload_control import ENABLED, SocketControl
from cloud_computer.workload_keeper import ROOT

DATA = Path("/data")


async def prepare() -> None:
    """Run as root before each guard start; kill orphaned groups behind a persisted cold hold.

    Actual memory resume never restarts the guard. Any failure prevents the fresh guard starting.
    """
    if not ENABLED.is_file():
        return
    if os.getuid() != 0:
        raise PermissionError("Only root prepares a fresh guard")
    validate_directories()
    file = DATA / "machine-recovery.json"
    status = (
        RecoveryStatus.model_validate_json(file.read_text()) if file.is_file() else RecoveryStatus()
    )
    groups = [group for group in ROOT.iterdir() if group.is_dir()]
    populated = any("populated 1" in (group / "cgroup.events").read_text() for group in groups)
    if not populated and status.phase == "awake":
        return
    task_ids = set(status.task_ids)
    if status.phase == "awake":
        for lease in (DATA / "task-leases").glob("*.json"):
            record = json.loads(lease.read_text())
            task_id = record.get("task_id")
            if isinstance(task_id, str) and task_digest(task_id) == lease.stem:
                task_ids.add(task_id)
        for identity_file in (DATA / "tasks").glob("*/task-id"):
            if identity_file.parent.is_symlink() or identity_file.is_symlink():
                raise ValueError("Task recovery inventory cannot redirect to another folder")
            task_id = identity_file.read_text()
            if task_digest(task_id) == identity_file.parent.name:
                task_ids.add(task_id)
    if len(task_ids) > 4096:
        raise ValueError("Offline batched recovery is required")
    identity = status.operation_id if status.phase != "awake" else uuid.uuid4().hex
    status = RecoveryStatus(
        operation_id=identity,
        phase="prepared",
        mode="hibernate",
        restore="cold",
        task_ids=sorted(task_ids),
    )
    for name, text in (
        ("machine-recovery.json", status.model_dump_json()),
        ("idle-sleep", "restart\n"),
    ):
        Recovery.write_state(DATA / name, text)
        os.chown(DATA / name, pwd.getpwnam("cc-browser").pw_uid, grp.getgrnam("cc-browser").gr_gid)
    control = SocketControl()
    await control.ask("freeze", identity, [])
    for group in groups:
        await control.ask("kill", identity, [group.name])
    clear_profile_locks()


if __name__ == "__main__":
    asyncio.run(prepare())
