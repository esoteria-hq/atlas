"""The broker's AWS settings (/etc/atlas/machines.json): none until an admin writes them, and a
file with a setting the broker doesn't know, or without one it needs, is refused."""

import json
from pathlib import Path

import pytest

from atlas.machines.aws import AwsSettings

NEEDED = {
    "region": "us-east-2",
    "image_id": "ami-0123456789abcdef0",
    "subnet_id": "subnet-0123456789abcdef0",
    "security_group_id": "sg-0123456789abcdef0",
    "private_address": "10.0.0.5",
}


def test_no_file_means_no_settings_yet(tmp_path: Path) -> None:
    assert AwsSettings.load(tmp_path / "machines.json") is None


@pytest.mark.parametrize(
    "changed",
    [
        {"snapshot_every_minutes": 0},
        {"snapshot_keep_days": 0},
        {"snapshot_keep_all_hours": 0},
        {"snapshot_keep_days": 1, "snapshot_keep_all_hours": 25},
        {"snapshot_max_count": 0},
        {"snapshot_max_count": 201},
    ],
)
def test_snapshots_that_never_come_or_never_stay_are_refused(
    tmp_path: Path, changed: dict[str, int]
) -> None:
    file = tmp_path / "machines.json"
    file.write_text(json.dumps({**NEEDED, **changed}))

    with pytest.raises(ValueError, match="snapshot"):
        AwsSettings.load(file)


def test_hibernation_requires_reserved_root_capacity(tmp_path: Path) -> None:
    file = tmp_path / "machines.json"
    file.write_text(json.dumps({**NEEDED, "hibernate": True}))

    with pytest.raises(ValueError, match="root"):
        AwsSettings.load(file)
