"""The EC2 requests behind the broker's data-disk snapshots, and the server role's IAM policy that
lets the broker make and delete only those: both name the same tag, kind and value."""

import json
from datetime import UTC, datetime
from pathlib import Path
from typing import Any, cast

import boto3  # pyright: ignore[reportMissingTypeStubs] - boto3 ships no type stubs
import pytest
from botocore.stub import (  # pyright: ignore[reportMissingTypeStubs] - botocore ships no type stubs
    Stubber,
)

from atlas.machines.aws import BACKUP_KIND, DATA_DISK, INTERVAL, TAG, AwsSettings, Ec2Fleet
from atlas.machines.fleet import Snapshot

pytestmark = pytest.mark.anyio

POLICY = Path(__file__).parents[2] / "infra" / "server" / "cloud-computers-iam-policy.json"
SETTINGS = AwsSettings(
    region="us-east-2",
    image_id="ami-0123456789abcdef0",
    subnet_id="subnet-0123456789abcdef0",
    security_group_id="sg-0123456789abcdef0",
    private_address="10.0.0.5",
)


@pytest.fixture
def ec2() -> Any:
    client = boto3.client(  # pyright: ignore[reportUnknownMemberType, reportUnknownVariableType] - boto3 ships no type stubs
        "ec2", region_name="us-east-2", aws_access_key_id="test", aws_secret_access_key="test"
    )
    return cast(Any, client)


async def test_a_snapshot_is_tagged_as_the_profiles_interval_backup(ec2: Any) -> None:
    stub: Any = Stubber(ec2)
    with stub:
        stub.add_response(
            "describe_instances",
            {
                "Reservations": [
                    {
                        "Instances": [
                            {
                                "InstanceId": "i-0001",
                                "BlockDeviceMappings": [
                                    {"DeviceName": "/dev/sda1", "Ebs": {"VolumeId": "vol-root"}},
                                    {"DeviceName": DATA_DISK, "Ebs": {"VolumeId": "vol-data"}},
                                ],
                            }
                        ]
                    }
                ]
            },
            {"InstanceIds": ["i-0001"]},
        )
        stub.add_response(
            "create_snapshot",
            {"SnapshotId": "snap-1"},
            {
                "VolumeId": "vol-data",
                "Description": "Atlas: alice's cloud computer data disk",
                "TagSpecifications": [
                    {
                        "ResourceType": "snapshot",
                        "Tags": [
                            {"Key": TAG, "Value": "alice"},
                            {"Key": BACKUP_KIND, "Value": INTERVAL},
                            {"Key": "atlas:backup-source", "Value": "i-0001"},
                        ],
                    }
                ],
            },
        )

        await Ec2Fleet(SETTINGS, ec2).snapshot("alice", "i-0001")

        stub.assert_no_pending_responses()


async def test_only_the_profiles_interval_snapshots_are_listed_with_their_state(ec2: Any) -> None:
    started = datetime(2026, 10, 1, 9, 0, tzinfo=UTC)
    stub: Any = Stubber(ec2)
    with stub:
        stub.add_response(
            "describe_snapshots",
            {
                "Snapshots": [
                    {"SnapshotId": "snap-1", "StartTime": started, "State": "completed"},
                    {"SnapshotId": "snap-2", "StartTime": started, "State": "pending"},
                ]
            },
            {
                "OwnerIds": ["self"],
                "Filters": [
                    {"Name": f"tag:{TAG}", "Values": ["alice"]},
                    {"Name": f"tag:{BACKUP_KIND}", "Values": [INTERVAL]},
                ],
            },
        )
        stub.add_response("delete_snapshot", {}, {"SnapshotId": "snap-1"})
        fleet = Ec2Fleet(SETTINGS, ec2)

        listed = await fleet.snapshots_of("alice")
        await fleet.delete_snapshot("snap-1")

        stub.assert_no_pending_responses()
    assert listed == [
        Snapshot("snap-1", started.timestamp(), "completed"),
        Snapshot("snap-2", started.timestamp(), "pending"),
    ]


def test_the_iam_policy_allows_making_and_deleting_only_these_snapshots() -> None:
    policy = cast(dict[str, Any], json.loads(POLICY.read_text()))
    statements = {statement["Sid"]: statement for statement in policy["Statement"]}

    of_disks = statements["SnapshotOnlyCloudComputersDisks"]["Condition"]
    made = statements["MakeOnlyTaggedIntervalSnapshots"]["Condition"]
    deleted = statements["DeleteOnlyItsOwnIntervalSnapshots"]["Condition"]

    assert of_disks == {"StringLike": {f"aws:ResourceTag/{TAG}": "*"}}
    assert made == {
        "StringLike": {f"aws:RequestTag/{TAG}": "*"},
        "StringEquals": {f"aws:RequestTag/{BACKUP_KIND}": INTERVAL},
    }
    assert deleted == {
        "StringLike": {f"aws:ResourceTag/{TAG}": "*"},
        "StringEquals": {f"aws:ResourceTag/{BACKUP_KIND}": INTERVAL},
    }
    assert statements["DeleteOnlyItsOwnIntervalSnapshots"]["Action"] == "ec2:DeleteSnapshot"
