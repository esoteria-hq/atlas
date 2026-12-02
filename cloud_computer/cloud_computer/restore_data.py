"""Root-only cold restore reconciliation, before either guest execution user starts."""

import grp
import json
import os
import pwd
import re
import shutil
import subprocess
import sys
from pathlib import Path
from typing import Any

from cloud_computer.contracts import RecoveryStatus, RecoveryTask, RestorePlan
from cloud_computer.contracts_base import task_digest
from cloud_computer.leases import Leases
from cloud_computer.machine_recovery import Recovery
from cloud_computer.site_holds import SiteHolds
from cloud_computer.workload_keeper import ROOT, Keeper

APPLIED = Path("/var/lib/cloud-computer-control/restore-applied")
STATE = APPLIED.with_name("state.json")
DATA = Path("/data")


def restore(plan: RestorePlan) -> None:
    """Root applies current authority to an offline disk once per operation, before guest boot.

    Validation or reconciliation failure leaves services stopped and the machine held.
    """
    if os.getuid() != 0:
        raise PermissionError("Only root restores a data disk")
    if APPLIED.is_file() and APPLIED.read_text() == plan.operation_id:
        return
    validate_directories()
    for name in ("task-leases", "site-holds", "sign-ins"):
        if any(path.is_symlink() for path in (DATA / name).glob("*")):
            raise ValueError("Restore metadata cannot contain symbolic links")
    # Commands write the CLI logins as they please, so a link there is theirs: it is left as it
    # is and never followed (ownership below changes the link itself), not a reason to refuse.
    for link in (path for path in (DATA / "cli-logins").glob("*") if path.is_symlink()):
        print(f"Left the symbolic link {link.name} in the CLI logins as it is", file=sys.stderr)
    for unit in ("cloud-computer", "cloud-computer-terminal", "cloud-computer-control"):
        if subprocess.run(["systemctl", "is-active", "--quiet", unit], check=False).returncode == 0:
            raise ValueError("Stop the guest services and controller before cold restore")
    if ROOT.exists():
        for group in ROOT.iterdir():
            if group.is_dir():
                Keeper.kill(group)
    clear_profile_locks()
    identities = {task.task_id: task for task in plan.tasks}
    if len(identities) != len(plan.tasks):
        raise ValueError("Duplicate restore task")
    reconcile_data(plan, identities)
    Recovery.write_state(DATA / "idle-sleep", "restored\n")
    Recovery.write_state(
        DATA / "machine-recovery.json",
        RecoveryStatus(
            operation_id=plan.operation_id,
            mode="hibernate",
            phase="prepared",
            restore="cold",
            task_ids=list(identities),
        ).model_dump_json(),
    )
    # Service-owned state retains its UID; root-owned fence state is never writable by a guest.
    for name in (
        "idle-sleep",
        "machine-recovery.json",
        *[str(file.relative_to(DATA)) for file in (DATA / "task-leases").glob("*.json")],
        "site-holds",
        *[str(file.relative_to(DATA)) for file in (DATA / "site-holds").glob("*.json")],
    ):
        os.chown(
            DATA / name,
            pwd.getpwnam("cc-browser").pw_uid,
            grp.getgrnam("cc-browser").gr_gid,
            follow_symlinks=False,
        )
    Recovery.write_state(STATE, json.dumps({"held": True, "operation_id": plan.operation_id}))
    Recovery.write_state(APPLIED, plan.operation_id)


def validate_directories() -> None:
    """Allow only the provisioner's exact bounded-data links; reject redirected metadata."""
    bounded = DATA / "projects/.profile"
    if (DATA / "projects").is_symlink() or bounded.is_symlink():
        raise ValueError("Restore requires canonical bounded storage")
    for name in (
        "tasks",
        "task-leases",
        "site-accounts",
        "site-holds",
        "sign-ins",
        "cli-logins",
        "projects",
        "work",
        "browser-profile",
    ):
        path = DATA / name
        if path.is_symlink() and (
            name not in {"tasks", "work", "browser-profile"}
            or path.resolve() != bounded / name
            or (bounded / name).is_symlink()
        ):
            raise ValueError("Restore metadata has an unexpected symbolic link")


def clear_profile_locks() -> None:
    """Only root after killing all old writers may remove Chrome's cloned-host lock links."""
    tasks = DATA / "tasks"
    profiles = [DATA / "browser-profile", *tasks.glob("*/browser-profile")]
    for profile in profiles:
        if profile != DATA / "browser-profile" and (
            profile.parent.is_symlink() or profile.is_symlink()
        ):
            raise ValueError("A restored browser profile cannot redirect cleanup")
        if not profile.resolve().is_relative_to(DATA.resolve()):
            raise ValueError("A restored browser profile escaped its data disk")
        for name in ("SingletonLock", "SingletonCookie", "SingletonSocket", "DevToolsActivePort"):
            (profile / name).unlink(missing_ok=True)


def reconcile_data(plan: RestorePlan, identities: dict[str, RecoveryTask]) -> None:
    retained = {task_digest(task) for task in identities}
    for folder in (DATA / "tasks").glob("*"):
        if re.fullmatch("[a-f0-9]{64}", folder.name) and folder.name not in retained:
            if folder.is_symlink():
                folder.unlink()
            else:
                shutil.rmtree(folder)
    normalize_ownership(plan.operation_id)
    holds = SiteHolds(DATA)
    for task_id in holds.tasks_holding() - identities.keys():
        holds.hand_back(task_id)
    for file in (DATA / "task-leases").glob("*.json"):
        if re.fullmatch("[a-f0-9]{64}", file.stem) and file.stem not in retained:
            record = json.loads(file.read_text())
            record.update(stopped=True, deleted=True, lease_until=0, released=False)
            Recovery.write_state(file, json.dumps(record))
    leases = Leases(DATA / "task-leases")
    for task_id, task in identities.items():
        leases.restore_authority(
            task_id, task.epoch, stopped=task.state != "retained", deleted=task.state == "deleted"
        )


def normalize_ownership(identity: str) -> None:
    """Persist desired numeric owners before mutation; retries cannot remap overlapping UIDs."""
    browser = pwd.getpwnam("cc-browser").pw_uid
    terminal = pwd.getpwnam("cc-terminal").pw_uid
    shared = grp.getgrnam("cc-shared").gr_gid
    owners_file = Path("/var/lib/cloud-computer-control/source-owners.json")
    original = json.loads(owners_file.read_text())
    old_browser, old_terminal, old_shared = (
        original["browser"],
        original["terminal"],
        original["shared"],
    )
    if min(old_browser, old_terminal, old_shared) <= 0 or old_browser == old_terminal:
        raise ValueError("The source execution UIDs could not be verified")
    owners = {old_browser: browser, old_terminal: terminal}
    journal = owners_file.with_name("ownership-plan.json")
    saved: dict[str, Any] = json.loads(journal.read_text()) if journal.is_file() else {}
    rows: dict[str, tuple[int, int]]
    if saved.get("operation_id") == identity:
        rows = {str(path): (int(uid), int(gid)) for path, uid, gid in saved["rows"]}
    else:
        rows = {}
        for root, directories, files in os.walk(DATA, followlinks=False):
            if Path(root) == DATA:
                directories[:] = [name for name in directories if name != ".project-storage"]
            for path in [Path(root), *[Path(root) / name for name in files]]:
                info = path.lstat()
                uid = owners.get(info.st_uid, info.st_uid) if info.st_uid else 0
                gid = shared if info.st_gid == old_shared else info.st_gid
                if info.st_gid == original.get("browser_group", old_browser):
                    gid = grp.getgrnam("cc-browser").gr_gid
                rows[str(path.relative_to(DATA))] = (uid, gid)
        Recovery.write_state(
            journal,
            json.dumps(
                {"operation_id": identity, "rows": [[path, *owner] for path, owner in rows.items()]}
            ),
        )
    for relative, (uid, gid) in rows.items():
        path = DATA / relative
        if path.exists() or path.is_symlink():
            os.chown(path, uid, gid, follow_symlinks=False)


if __name__ == "__main__":
    restore(RestorePlan.model_validate_json(Path(sys.argv[1]).read_bytes()))
