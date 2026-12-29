"""Root operator: independent EBS backup, held replacement, current-data rollback and retirement.

No guest receives AWS credentials. Run `machine-data --help`; see EC2 lifecycle runbook.
"""

import argparse
import asyncio
import fcntl
import hashlib
import json
import os
import secrets
import sqlite3
import subprocess
import time
from dataclasses import asdict
from dataclasses import replace as with_settings
from datetime import UTC, datetime
from pathlib import Path
from typing import Any, cast

import boto3  # pyright: ignore[reportMissingTypeStubs] - boto3 ships no type stubs
import httpx
from profilectl import Profile, as_profile, ask_broker

from atlas import paths
from atlas.machines.aws import TAG, AwsSettings, Ec2Fleet
from atlas.store import tasks

STATE = Path("/var/lib/atlas-machine-data")
POLICY = Path("/etc/atlas/cloud-data.json")


def broker(profile: str, action: str, **values: Any) -> dict[str, Any]:
    answer = ask_broker({"op": "maintenance", "profile": profile, "action": action, **values})
    if answer is None or "error" in answer:
        raise ValueError("The machine broker refused maintenance; the Profile remains held")
    return answer


def save(profile: str, state: dict[str, Any]) -> None:
    STATE.mkdir(mode=0o700, parents=True, exist_ok=True)
    target = STATE / f"{profile}.json"
    staged = target.with_suffix(".next")
    descriptor = os.open(staged, os.O_CREAT | os.O_WRONLY | os.O_TRUNC | os.O_NOFOLLOW, 0o600)
    with os.fdopen(descriptor, "w") as stream:
        json.dump(state, stream)
        stream.flush()
        os.fsync(stream.fileno())
    staged.replace(target)
    directory = os.open(target.parent, os.O_RDONLY | os.O_DIRECTORY)
    try:
        os.fsync(directory)
    finally:
        os.close(directory)


def run(*arguments: str) -> None:
    subprocess.run(arguments, check=True, timeout=120)


def guest(machine: dict[str, Any], path: str, body: dict[str, Any] | None) -> dict[str, Any]:
    with httpx.Client(timeout=30) as http:
        response = http.request(
            "GET" if body is None else "POST",
            f"http://{machine['address']}:8790/machine/{path}",
            json=body,
            headers={"Authorization": f"Bearer {machine['key']}"},
        )
        response.raise_for_status()
        return response.json()


def backup(ec2: Any, profile: str, machine: str, identity: str, *, consistent: bool) -> str:
    filters = [
        {"Name": f"tag:{TAG}", "Values": [profile]},
        {"Name": "tag:atlas:backup-operation", "Values": [identity]},
    ]
    existing = ec2.describe_snapshots(OwnerIds=["self"], Filters=filters)["Snapshots"]
    if existing:
        return str(existing[0]["SnapshotId"])
    instance = ec2.describe_instances(InstanceIds=[machine])["Reservations"][0]["Instances"][0]
    if consistent and instance["State"]["Name"] != "stopped":
        raise ValueError("A consistent migration point requires an observed ordinary stop")
    disk = next(
        mapping["Ebs"]["VolumeId"]
        for mapping in instance["BlockDeviceMappings"]
        if mapping["DeviceName"] == "/dev/sdf"
    )
    volume = ec2.describe_volumes(VolumeIds=[disk])["Volumes"][0]
    if not volume["Encrypted"]:
        raise ValueError("Backup requires an encrypted data disk")
    tags = {
        TAG: profile,
        "atlas:backup-operation": identity,
        "atlas:backup-consistency": "stopped" if consistent else "crash",
        "atlas:backup-source": machine,
        "atlas:backup-kind": "migration" if consistent else "daily",
    }
    attempts = STATE / "backup-attempts" / profile
    attempts.mkdir(parents=True, exist_ok=True, mode=0o700)
    receipt = attempts / hashlib.sha256(identity.encode()).hexdigest()
    try:
        descriptor = os.open(receipt, os.O_WRONLY | os.O_CREAT | os.O_EXCL | os.O_NOFOLLOW, 0o600)
    except FileExistsError:
        raise ValueError(
            "Backup outcome is unknown. Inspect its recorded AWS operation before retrying."
        ) from None
    with os.fdopen(descriptor, "w") as stream:
        json.dump({"operation": identity, "machine_id": machine, "at": time.time()}, stream)
        stream.flush()
        os.fsync(stream.fileno())
    answer = ec2.create_snapshot(
        VolumeId=disk,
        Description="Atlas independent data recovery point",
        TagSpecifications=[
            {
                "ResourceType": "snapshot",
                "Tags": [{"Key": key, "Value": value} for key, value in tags.items()],
            }
        ],
    )
    return str(answer["SnapshotId"])


def restore_plan(profile: Profile, identity: str) -> dict[str, Any]:
    database = profile.home / ".atlas/atlas.db"
    with sqlite3.connect(f"file:{database}?mode=ro", uri=True) as connection:
        connection.execute("BEGIN")
        current = tasks.list_tasks(connection)
        if len(current) > 4096:
            raise ValueError("This Profile needs an offline batched restore")
        states = [
            {
                "task_id": task.id,
                "session_id": task.session_id,
                "epoch": task.epoch,
                "state": "stopped"
                if task.stop_requested or task.superseded or task.status in {"stopped", "failed"}
                else "retained",
            }
            for task in current
        ]
        return {"operation_id": identity, "tasks": states}


def replace(
    profile: Profile,
    settings: AwsSettings,
    policy: dict[str, Any],
    state: dict[str, Any],
    snapshot: str,
) -> None:
    """Under the Profile file lock, resume the durable phase journal without a second writer.

    Failures retain maintenance and stopped Profile units; retry uses the same creation token.
    """
    ec2 = cast(Any, boto3.client("ec2", region_name=settings.region))  # pyright: ignore[reportUnknownMemberType] - boto3 ships no type stubs
    fleet = Ec2Fleet(settings)
    if "phase" not in state:
        source = broker(profile.name, "status")["machine"]
        state.update(
            phase="holding",
            source=source,
            identity=secrets.token_hex(16),
            retired=[],
            requested_snapshot=snapshot,
        )
        save(profile.name, state)
    if state["phase"] != "ready" and state.get("requested_snapshot", "") != snapshot:
        raise ValueError("The selected recovery point changed; keep the existing operation held")
    broker(profile.name, "hold")
    run("systemctl", "stop", *profile.units)
    if state["phase"] == "ready":
        if (
            broker(profile.name, "status")["machine"]["machine_id"]
            != state["candidate"]["machine_id"]
        ):
            raise ValueError("The replacement binding changed; keep the Profile held")
        bind_profile(profile, state["candidate"])
    if state["phase"] == "holding":
        if snapshot:
            if asyncio.run(fleet.state(state["source"]["machine_id"])) != "gone":
                asyncio.run(fleet.sleep(state["source"]["machine_id"]))
                ec2.get_waiter("instance_stopped").wait(InstanceIds=[state["source"]["machine_id"]])
        else:
            drain_source(profile, fleet, ec2, state["source"], state["identity"])
        state["snapshot"] = snapshot or backup(
            ec2, profile.name, state["source"]["machine_id"], state["identity"], consistent=True
        )
        state["phase"] = "snapshot"
        save(profile.name, state)
    if state["phase"] == "snapshot":
        ec2.get_waiter("snapshot_completed").wait(SnapshotIds=[state["snapshot"]])
        made = asyncio.run(
            fleet.create(profile.name, token=state["identity"], snapshot_id=state["snapshot"])
        )
        state["candidate"] = {**asdict(made), "key": secrets.token_hex(32)}
        state["plan"] = restore_plan(profile, state["identity"])
        state["phase"] = "staging"
        save(profile.name, state)
    if state["phase"] == "staging":
        broker(
            profile.name,
            "stage",
            expected=state["source"]["machine_id"],
            candidate=state["candidate"],
            restore_plan=state["plan"],
        )
        state["phase"] = "validating"
        save(profile.name, state)
    cutover(profile, fleet, ec2, policy, state)
    if state["phase"] == "ready":
        broker(profile.name, "release")
        run("systemctl", "start", *profile.units)


def drain_source(
    profile: Profile, fleet: Ec2Fleet, ec2: Any, machine: dict[str, Any], identity: str
) -> None:
    status = asyncio.run(fleet.state(machine["machine_id"]))
    if status in {"pending", "stopping"}:
        raise ValueError("The source is transitioning; keep the Profile held and retry")
    if status == "stopped":
        asyncio.run(fleet.start(machine["machine_id"]))
    elif status != "running":
        raise ValueError(
            "The source is unavailable; restore needs a separately verified recovery point"
        )
    ec2.get_waiter("instance_running").wait(InstanceIds=[machine["machine_id"]])
    deadline = time.monotonic() + 600
    while True:
        try:
            resumed = guest(machine, "resume", {})
            if resumed.get("phase") == "reconciling":
                current = restore_plan(profile, identity)
                known = {task["task_id"]: task for task in current["tasks"]}
                reconciled = [
                    known.get(task, {"task_id": task, "epoch": 0, "state": "deleted"})
                    for task in resumed["task_ids"]
                ]
                guest(
                    machine,
                    "reconcile",
                    {"operation_id": resumed["operation_id"], "tasks": reconciled},
                )
            break
        except httpx.HTTPError:
            if time.monotonic() > deadline:
                raise ValueError("The source cannot recover safely; it remains held") from None
            time.sleep(5)
    if not guest(machine, "prepare-sleep", {"idle_for": 0}).get("prepared"):
        raise ValueError("Active work is still draining; retry after it finishes")
    asyncio.run(fleet.sleep(machine["machine_id"]))
    ec2.get_waiter("instance_stopped").wait(InstanceIds=[machine["machine_id"]])


def cutover(
    profile: Profile, fleet: Ec2Fleet, ec2: Any, policy: dict[str, Any], state: dict[str, Any]
) -> None:
    """Bind only a stopped source to a verified held candidate; persist ready before release.

    Repeating after a partial bind repairs configuration before admitting the Profile again.
    """
    if state["phase"] == "validating":
        candidate = state["candidate"]
        ec2.get_waiter("instance_running").wait(InstanceIds=[candidate["machine_id"]])
        inspected = asyncio.run(fleet.inspect(candidate["machine_id"]))
        if inspected != {"instance_role": None, "metadata": "disabled"}:
            raise ValueError("The replacement failed isolation checks")
        deadline = time.monotonic() + 600
        while True:
            try:
                status = guest(candidate, "resume", {})
                if (
                    status.get("operation_id") == state["identity"]
                    and status.get("phase") == "reconciling"
                ):
                    break
            except (httpx.HTTPError, ValueError):
                pass
            if time.monotonic() > deadline:
                raise ValueError("The replacement is held; inspect its release and restore logs")
            time.sleep(5)
        state["phase"] = "cutover"
        save(profile.name, state)
    if state["phase"] == "cutover":
        candidate = state["candidate"]
        broker(profile.name, "bind", expected=state["source"]["machine_id"])
        bind_profile(profile, candidate)
        state["retired"].append(
            {
                "machine_id": state["source"]["machine_id"],
                "after": time.time() + int(policy.get("rollback_days", 7)) * 86400,
                "snapshot": state["snapshot"],
            }
        )
        state["phase"] = "ready"
        state["ready_at"] = time.time()
        save(profile.name, state)


def bind_profile(profile: Profile, candidate: dict[str, Any]) -> None:
    address = f"http://{candidate['address']}:8790"
    as_profile(profile, "cloud-computer", "set", address, stdin=candidate["key"])
    run("sync", "-f", str(profile.home / ".atlas"))
    profile.unit_drop_ins.mkdir(exist_ok=True)
    target = profile.unit_drop_ins / "cloud-computer.conf"
    temporary = target.with_suffix(".next")
    descriptor = os.open(temporary, os.O_WRONLY | os.O_CREAT | os.O_TRUNC | os.O_NOFOLLOW, 0o644)
    with os.fdopen(descriptor, "w") as stream:
        stream.write(f"[Service]\nIPAddressAllow={candidate['address']}/32\n")
        stream.flush()
        os.fsync(stream.fileno())
    temporary.replace(target)
    directory = os.open(target.parent, os.O_RDONLY | os.O_DIRECTORY)
    try:
        os.fsync(directory)
    finally:
        os.close(directory)
    run("systemctl", "daemon-reload")


def daily(ec2: Any, profile: str, policy: dict[str, Any]) -> dict[str, Any]:
    machine = broker(profile, "status")["machine"]
    identity = datetime.now(UTC).strftime("%Y-%m-%d") + ":" + machine["machine_id"]
    snapshot = backup(ec2, profile, machine["machine_id"], identity, consistent=False)
    ec2.get_waiter("snapshot_completed").wait(SnapshotIds=[snapshot])
    filters = [
        {"Name": f"tag:{TAG}", "Values": [profile]},
        {"Name": "tag:atlas:backup-kind", "Values": ["daily"]},
    ]
    points: list[dict[str, Any]] = []
    for page in ec2.get_paginator("describe_snapshots").paginate(
        OwnerIds=["self"], Filters=filters
    ):
        points.extend(page["Snapshots"])
    completed = sorted(
        (point for point in points if point["State"] == "completed"),
        key=lambda point: point["StartTime"],
        reverse=True,
    )
    for point in completed[int(policy.get("daily_points", 7)) :]:
        ec2.delete_snapshot(SnapshotId=point["SnapshotId"])
    return {
        "snapshot": snapshot,
        "machine_id": machine["machine_id"],
        "consistency": "crash",
        "completed_at": time.time(),
    }


def retire(ec2: Any, profile: str, state: dict[str, Any]) -> None:
    now = time.time()
    if state.get("phase") != "ready":
        raise ValueError("Finish recovery before retiring sources")
    backup = state.get("last_backup", {})
    if (
        backup.get("machine_id") != state.get("candidate", {}).get("machine_id")
        or backup.get("completed_at", 0) < state.get("ready_at", 0)
        or now - backup.get("completed_at", 0) > 172800
    ):
        raise ValueError("Complete a fresh independent backup before retiring migration resources")
    expired: list[dict[str, Any]] = []
    remaining: list[dict[str, Any]] = []
    for retired in state.get("retired", []):
        if now < retired["after"]:
            remaining.append(retired)
            continue
        machine = ec2.describe_instances(InstanceIds=[retired["machine_id"]])["Reservations"][0][
            "Instances"
        ][0]
        tags = {tag["Key"]: tag["Value"] for tag in machine.get("Tags", [])}
        if tags.get(TAG) != profile or machine["State"]["Name"] not in {"stopped", "terminated"}:
            raise ValueError("A recorded source is not safely stopped and bound to this Profile")
        ec2.terminate_instances(InstanceIds=[retired["machine_id"]])
        expired.append(retired)
    state.setdefault("cleanup_pending", []).extend(expired)
    state["retired"] = remaining
    save(profile, state)


def require_acceptance(policy: dict[str, Any], image_id: str) -> None:
    file = policy.get("acceptance_report")
    if not file:
        raise ValueError(
            "Record designated AWS acceptance for this image before migration/retirement"
        )
    report = json.loads(Path(file).read_text())
    if report.get("accepted") is not True or report.get("image_id") != image_id:
        raise ValueError("The designated AWS acceptance does not cover this image")


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument(
        "action",
        choices=[
            "backup",
            "backup-all",
            "migrate",
            "restore",
            "rollback",
            "status",
            "retire",
            "ordinary",
        ],
    )
    parser.add_argument("profile", nargs="?", default="")
    parser.add_argument("--snapshot", default="")
    args = parser.parse_args()
    if os.getuid() != 0:
        parser.error("Run as root on the Atlas server")
    if args.action == "backup-all":
        listed = ask_broker({"op": "list"})
        if listed is None or "error" in listed:
            raise ValueError("The broker cannot list backup owners")
        failed = False
        for item in listed["machines"]:
            result = subprocess.run(
                ["/usr/local/sbin/machine-data", "backup", item["profile"]], check=False
            )
            failed = failed or result.returncode != 0
        raise SystemExit(1 if failed else 0)
    profile = Profile.named(args.profile)
    policy: dict[str, Any] = json.loads(POLICY.read_text()) if POLICY.is_file() else {}
    if (
        not 1 <= int(policy.get("daily_points", 7)) <= 365
        or not 1 <= int(policy.get("rollback_days", 7)) <= 30
    ):
        raise ValueError("Bound backup retention to 1–365 points and rollback to 1–30 days")
    settings = AwsSettings.load(paths.MACHINE_SETTINGS)
    if settings is None:
        raise ValueError("Configure AWS first")
    STATE.mkdir(mode=0o700, parents=True, exist_ok=True)
    with (STATE / f"{profile.name}.lock").open("a") as lock:
        fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
        file = STATE / f"{profile.name}.json"
        state: dict[str, Any] = json.loads(file.read_text()) if file.exists() else {}
        ec2 = cast(Any, boto3.client("ec2", region_name=settings.region))  # pyright: ignore[reportUnknownMemberType] - boto3 ships no type stubs
        if args.action == "backup":
            try:
                state["last_backup"] = daily(ec2, profile.name, policy)
                state.pop("backup_error", None)
            except Exception as error:
                state["backup_error"] = type(error).__name__
                save(profile.name, state)
                raise
            save(profile.name, state)
        elif args.action == "status":
            print(
                json.dumps(
                    {
                        "profile": profile.name,
                        "phase": state.get("phase", "none"),
                        "retired": state.get("retired", []),
                        "last_backup": state.get("last_backup"),
                        "backup_error": state.get("backup_error"),
                    }
                )
            )
        elif args.action == "retire":
            require_acceptance(policy, state.get("candidate", {}).get("image_id", ""))
            retire(ec2, profile.name, state)
        elif args.action == "ordinary":
            broker(profile.name, "hold")
            run("systemctl", "stop", *profile.units)
            machine = broker(profile.name, "status")["machine"]
            drain_source(profile, Ec2Fleet(settings), ec2, machine, secrets.token_hex(16))
            broker(profile.name, "ordinary")
            broker(profile.name, "release")
            run("systemctl", "start", *profile.units)
        else:
            require_acceptance(policy, settings.image_id)
            if args.action == "restore" and not args.snapshot:
                raise ValueError("Choose an independent recovery point with --snapshot")
            if args.action in {"rollback", "restore"} and state.get("phase") == "ready":
                # Rollback is another replacement from CURRENT data, never the stale old disk.
                old = state
                state = {
                    "phase": "holding",
                    "identity": secrets.token_hex(16),
                    "source": broker(profile.name, "status")["machine"],
                    "retired": old.get("retired", []),
                    "requested_snapshot": args.snapshot,
                }
                save(profile.name, state)
            if args.action == "rollback":
                settings = with_settings(settings, hibernate=False)
            replace(profile, settings, policy, state, args.snapshot)


if __name__ == "__main__":
    main()
