"""The fleet on AWS: each profile's cloud computer is an EC2 instance built from our machine
image, with a data disk, no instance role and instance metadata switched off.

Settings come from /etc/atlas/machines.json (`AwsSettings`); the server's instance role holds
the permissions, scoped to instances tagged as cloud computers
(`infra/server/cloud-computers-iam-policy.json`). Not tested against a pretend AWS: a fake EC2
would prove nothing real, so it is proven by hand on the real account (the cloud computer
spec's last ticket). Only the snapshot requests' shape, and the policy naming the same tags, are
checked with botocore's stubber (tests/machines/test_ec2_snapshots.py).
"""

import asyncio
import json
import math
from dataclasses import dataclass, fields
from pathlib import Path
from typing import Any, cast

import boto3  # pyright: ignore[reportMissingTypeStubs] - boto3 ships no type stubs
from botocore.exceptions import (  # pyright: ignore[reportMissingTypeStubs] - botocore ships no type stubs
    ClientError,
)

from atlas.machines.broker import AWAKE_HOURS_A_MONTH, SNAPSHOT_MAX_COUNT
from atlas.machines.fleet import MachineState, NewMachine, Snapshot

# Every cloud computer carries this tag, its profile's name as the value; the IAM policy lets
# the broker act only on instances and volumes that carry it.
TAG = "atlas:cloud-computer"
# The broker's own data-disk snapshots carry this kind; the operator's `machine-data` points are
# `daily` or `migration`, and the IAM policy lets the broker delete only its own.
BACKUP_KIND = "atlas:backup-kind"
INTERVAL = "interval"
# Where the data disk is attached: Chrome's profile, downloads and the home folder.
DATA_DISK = "/dev/sdf"

_STATES: dict[str, MachineState] = {
    "pending": "pending",
    "running": "running",
    "stopping": "stopping",
    "shutting-down": "stopping",
    "stopped": "stopped",
    "terminated": "gone",
}


@dataclass(frozen=True)
class AwsSettings:
    region: str
    # Our machine image (infra/cloud-computer/README.md, Building the machine image).
    image_id: str
    subnet_id: str
    # Inbound from the server only, on the service's port.
    security_group_id: str
    # The server's private address, where booting machines take their release (port 8791).
    private_address: str
    instance_type: str = "t3.medium"
    data_disk_gb: int = 20
    # Hibernate instead of stopping (needs an encrypted system disk and an image that supports
    # it): parked pages and open tabs then survive sleep. See infra/server/README.md.
    hibernate: bool = False
    root_disk_gb: int = 0
    root_work_gb: int = 24
    root_kms_key_id: str = ""
    # How long each machine may be awake in a month; past it, it sleeps and won't wake.
    awake_hours_a_month: int = AWAKE_HOURS_A_MONTH
    idle_grace_seconds: int = 300
    computer_hour_usd: float = 0.0
    storage_month_usd: float = 0.0
    server_month_usd: float = 0.0
    # Each machine's Chrome signs its requests with Atlas's Web Bot Auth key (`set-key
    # WEB_BOT_AUTH_KEY`) from its next boot; off until Cloudflare has the key directory registered.
    web_bot_auth: bool = False
    # The broker snapshots each awake machine's data disk this often, and once as it sleeps,
    # keeping all of the last `snapshot_keep_all_hours`, then one a day to `snapshot_keep_days`.
    snapshot_every_minutes: int = 15
    snapshot_keep_all_hours: int = 24
    snapshot_keep_days: int = 7
    snapshot_max_count: int = SNAPSHOT_MAX_COUNT

    def __post_init__(self) -> None:
        if self.root_work_gb < 1 or self.root_disk_gb < 0:
            raise ValueError("Invalid root disk capacity")
        if self.hibernate and self.root_disk_gb <= self.root_work_gb:
            raise ValueError("Hibernation needs explicit root disk capacity above OS/app use")
        if min(self.computer_hour_usd, self.storage_month_usd, self.server_month_usd) < 0:
            raise ValueError("Configured cost estimates cannot be negative")
        if not 60 <= self.idle_grace_seconds <= 3600:
            raise ValueError("idle_grace_seconds must be between 60 and 3600")
        if not 1 <= self.snapshot_every_minutes <= 1440:
            raise ValueError("snapshot_every_minutes must be between 1 and 1440")
        if not 1 <= self.snapshot_keep_days <= 365:
            raise ValueError("snapshot_keep_days must be between 1 and 365")
        if not 1 <= self.snapshot_keep_all_hours <= self.snapshot_keep_days * 24:
            raise ValueError("snapshot_keep_all_hours must be between 1 and the retention in hours")
        if not 1 <= self.snapshot_max_count <= 200:
            raise ValueError("snapshot_max_count must be between 1 and 200")

    @classmethod
    def load(cls, file: Path) -> "AwsSettings | None":
        """The settings in `file`; None when there is none yet. Raises ValueError for one that
        names a setting this doesn't know, misses one it needs, or gives one the wrong type."""
        if not file.is_file():
            return None
        document = cast(dict[str, Any], json.loads(file.read_text()))
        types = {field.name: field.type for field in fields(cls)}
        if unknown := set(document) - set(types):
            raise ValueError(f"{file}: unknown settings {sorted(unknown)}")
        for name, value in document.items():
            if type(value) is not types[name]:
                raise ValueError(f"{file}: {name} should be a {types[name]}, not {value!r}")
        try:
            return cls(**document)
        except TypeError as error:
            raise ValueError(f"{file}: {error}") from error


class Ec2Fleet:
    def __init__(self, settings: AwsSettings, ec2: Any = None) -> None:
        """`ec2` is an EC2 client in `settings.region`, made here when not given."""
        self._settings = settings
        self._ec2: Any = ec2 or boto3.client("ec2", region_name=settings.region)  # pyright: ignore[reportUnknownMemberType] - boto3 ships no type stubs

    async def create(self, profile: str, *, token: str = "", snapshot_id: str = "") -> NewMachine:
        if self._settings.hibernate:
            await asyncio.to_thread(self._check_hibernation)
        launch = await asyncio.to_thread(self._launch, profile, snapshot_id)
        if token:
            launch["ClientToken"] = token
        answer = await asyncio.to_thread(self._ec2.run_instances, **launch)
        instance = answer["Instances"][0]
        return NewMachine(
            str(instance["InstanceId"]),
            str(instance["PrivateIpAddress"]),
            self._settings.hibernate,
            self._settings.image_id,
        )

    async def delete(self, machine_id: str) -> None:
        # Both disks were made to go with the instance (DeleteOnTermination).
        await asyncio.to_thread(self._ec2.terminate_instances, InstanceIds=[machine_id])

    async def cancel_creation(self, profile: str, token: str) -> None:
        answer = await asyncio.to_thread(
            self._ec2.describe_instances,
            Filters=[
                {"Name": "client-token", "Values": [token]},
                {"Name": f"tag:{TAG}", "Values": [profile]},
            ],
        )
        for reservation in answer["Reservations"]:
            for machine in reservation["Instances"]:
                if machine["State"]["Name"] != "terminated":
                    await self.delete(str(machine["InstanceId"]))

    async def start(self, machine_id: str) -> None:
        await asyncio.to_thread(self._ec2.start_instances, InstanceIds=[machine_id])

    async def reboot(self, machine_id: str) -> None:
        await asyncio.to_thread(self._ec2.reboot_instances, InstanceIds=[machine_id])

    async def sleep(self, machine_id: str) -> None:
        await asyncio.to_thread(self._ec2.stop_instances, InstanceIds=[machine_id], Hibernate=False)

    async def hibernate(self, machine_id: str) -> None:
        await asyncio.to_thread(self._ec2.stop_instances, InstanceIds=[machine_id], Hibernate=True)

    def _check_hibernation(self) -> None:
        settings = self._settings
        images = self._ec2.describe_images(ImageIds=[settings.image_id])["Images"]
        types = self._ec2.describe_instance_types(InstanceTypes=[settings.instance_type])[
            "InstanceTypes"
        ]
        if len(images) != 1 or len(types) != 1:
            raise ValueError("The hibernation image or instance type is unavailable")
        image, machine = images[0], types[0]
        tags = {tag["Key"]: tag["Value"] for tag in image.get("Tags", [])}
        if (
            image.get("Architecture") != "x86_64"
            or image.get("RootDeviceType") != "ebs"
            or image.get("VirtualizationType") != "hvm"
            or tags.get("atlas:hibernation-image") != "ubuntu-22.04"
            or image.get("State") != "available"
            or not machine.get("HibernationSupported")
        ):
            raise ValueError("Use an accepted Ubuntu 22.04 hibernation image and supported type")
        memory = math.ceil(machine["MemoryInfo"]["SizeInMiB"] / 1024)
        if settings.root_disk_gb < settings.root_work_gb + memory + 1:
            raise ValueError("The root disk cannot hold OS/apps and the complete RAM image")

    async def state(self, machine_id: str) -> MachineState:
        instance = await self._instance(machine_id)
        return "gone" if instance is None else _STATES.get(instance["State"]["Name"], "gone")

    async def inspect(self, machine_id: str) -> dict[str, object]:
        instance = await self._instance(machine_id) or {}
        role = instance.get("IamInstanceProfile", {}).get("Arn")
        metadata = instance.get("MetadataOptions", {}).get("HttpEndpoint", "unknown")
        return {"instance_role": role, "metadata": metadata}

    async def snapshot(self, profile: str, machine_id: str) -> None:
        instance = await self._instance(machine_id)
        if instance is None:
            raise ValueError(f"{machine_id} is gone: there is no data disk to snapshot")
        disk = next(
            mapping["Ebs"]["VolumeId"]
            for mapping in instance["BlockDeviceMappings"]
            if mapping["DeviceName"] == DATA_DISK
        )
        tags = {TAG: profile, BACKUP_KIND: INTERVAL, "atlas:backup-source": machine_id}
        await asyncio.to_thread(
            self._ec2.create_snapshot,
            VolumeId=disk,
            Description=f"Atlas: {profile}'s cloud computer data disk",
            TagSpecifications=[
                {
                    "ResourceType": "snapshot",
                    "Tags": [{"Key": key, "Value": value} for key, value in tags.items()],
                }
            ],
        )

    async def snapshots_of(self, profile: str) -> list[Snapshot]:
        def described() -> list[dict[str, Any]]:
            pages = self._ec2.get_paginator("describe_snapshots").paginate(
                OwnerIds=["self"],
                Filters=[
                    {"Name": f"tag:{TAG}", "Values": [profile]},
                    {"Name": f"tag:{BACKUP_KIND}", "Values": [INTERVAL]},
                ],
            )
            return [snapshot for page in pages for snapshot in page["Snapshots"]]

        return [
            Snapshot(
                str(snapshot["SnapshotId"]), snapshot["StartTime"].timestamp(), snapshot["State"]
            )
            for snapshot in await asyncio.to_thread(described)
        ]

    async def delete_snapshot(self, snapshot_id: str) -> None:
        await asyncio.to_thread(self._ec2.delete_snapshot, SnapshotId=snapshot_id)

    async def _instance(self, machine_id: str) -> dict[str, Any] | None:
        try:
            answer = await asyncio.to_thread(self._ec2.describe_instances, InstanceIds=[machine_id])
        except ClientError as error:
            if "NotFound" in str(error):
                return None
            raise
        reservations = answer["Reservations"]
        return reservations[0]["Instances"][0] if reservations else None

    def _launch(self, profile: str, snapshot_id: str = "") -> dict[str, Any]:
        settings = self._settings
        tags = [
            {"Key": TAG, "Value": profile},
            {"Key": "Name", "Value": f"atlas-cloud-computer-{profile}"},
            {"Key": "atlas:backup", "Value": "daily"},
        ]
        launch: dict[str, Any] = {
            "ImageId": settings.image_id,
            "InstanceType": settings.instance_type,
            "MinCount": 1,
            "MaxCount": 1,
            # A public address for going out to the web; the security group lets nothing in
            # but the server.
            "NetworkInterfaces": [
                {
                    "DeviceIndex": 0,
                    "SubnetId": settings.subnet_id,
                    "Groups": [settings.security_group_id],
                    "AssociatePublicIpAddress": True,
                }
            ],
            # The data disk: Chrome's profile, downloads and the terminal's work folder.
            "BlockDeviceMappings": [
                {
                    "DeviceName": DATA_DISK,
                    "Ebs": {
                        "VolumeSize": settings.data_disk_gb,
                        "VolumeType": "gp3",
                        "Encrypted": True,
                        "DeleteOnTermination": True,
                    },
                }
            ],
            # No IamInstanceProfile: the machine holds no AWS credentials. Without metadata it
            # can't learn anything about the account either.
            "MetadataOptions": {"HttpEndpoint": "disabled"},
            "HibernationOptions": {"Configured": settings.hibernate},
            "TagSpecifications": [
                {"ResourceType": "instance", "Tags": tags},
                {"ResourceType": "volume", "Tags": tags},
            ],
        }
        if snapshot_id:
            snapshot = self._ec2.describe_snapshots(SnapshotIds=[snapshot_id], OwnerIds=["self"])[
                "Snapshots"
            ][0]
            snapshot_tags = {tag["Key"]: tag["Value"] for tag in snapshot.get("Tags", [])}
            if (
                snapshot_tags.get(TAG) != profile
                or not snapshot["Encrypted"]
                or snapshot["State"] != "completed"
            ):
                raise ValueError("Restore only a completed encrypted snapshot of this Profile")
            launch["BlockDeviceMappings"][0]["Ebs"].update(
                {
                    "SnapshotId": snapshot_id,
                    "VolumeSize": max(settings.data_disk_gb, snapshot["VolumeSize"]),
                }
            )
        if settings.root_disk_gb:
            image = self._ec2.describe_images(ImageIds=[settings.image_id])["Images"][0]
            root: dict[str, object] = {
                "VolumeSize": settings.root_disk_gb,
                "VolumeType": "gp3",
                "Encrypted": True,
                "DeleteOnTermination": True,
            }
            if settings.root_kms_key_id:
                root["KmsKeyId"] = settings.root_kms_key_id
            launch["BlockDeviceMappings"].append(
                {"DeviceName": image["RootDeviceName"], "Ebs": root}
            )
        return launch
