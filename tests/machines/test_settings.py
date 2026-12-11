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


def test_the_settings_an_admin_wrote_with_the_defaults_for_the_rest(tmp_path: Path) -> None:
    file = tmp_path / "machines.json"
    file.write_text(json.dumps(NEEDED))

    settings = AwsSettings.load(file)

    assert settings == AwsSettings(
        region="us-east-2",
        image_id="ami-0123456789abcdef0",
        subnet_id="subnet-0123456789abcdef0",
        security_group_id="sg-0123456789abcdef0",
        private_address="10.0.0.5",
        instance_type="t3.medium",
        data_disk_gb=20,
        hibernate=False,
    )


@pytest.mark.parametrize(
    "document",
    [
        {**NEEDED, "instance_tpye": "t3.large"},
        {"region": "us-east-2"},
        {**NEEDED, "data_disk_gb": "20"},
    ],
)
def test_a_misspelt_missing_or_mistyped_setting_is_refused(
    tmp_path: Path, document: dict[str, object]
) -> None:
    file = tmp_path / "machines.json"
    file.write_text(json.dumps(document))

    with pytest.raises(ValueError):
        AwsSettings.load(file)


def test_data_disk_snapshots_default_to_every_15_minutes_all_kept_a_day_and_daily_7_days(
    tmp_path: Path,
) -> None:
    file = tmp_path / "machines.json"
    file.write_text(json.dumps(NEEDED))

    settings = AwsSettings.load(file)

    assert settings is not None
    assert (
        settings.snapshot_every_minutes,
        settings.snapshot_keep_all_hours,
        settings.snapshot_keep_days,
        settings.snapshot_max_count,
    ) == (15, 24, 7, 12)


def test_an_admin_may_change_how_often_snapshots_are_taken_and_kept(tmp_path: Path) -> None:
    file = tmp_path / "machines.json"
    file.write_text(json.dumps({**NEEDED, "snapshot_every_minutes": 30, "snapshot_keep_days": 3}))

    settings = AwsSettings.load(file)

    assert settings is not None
    assert (settings.snapshot_every_minutes, settings.snapshot_keep_days) == (30, 3)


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
