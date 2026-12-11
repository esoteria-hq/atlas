"""The daily backup round backs up every profile, sends each backup to the S3 bucket encrypted
when one is set, keeps the newest locally, and an admin can put one back into a live profile."""

import json
import sqlite3
from pathlib import Path
from typing import Any

import pytest

from atlas import paths
from infra.server import profile_backup

profiles = profile_backup.profiles

SAM, KIM = profiles.Profile("sam"), profiles.Profile("kim")


class Bucket:
    """S3, as far as the round uses it: what was uploaded where, and how."""

    def __init__(self) -> None:
        self.uploaded: list[tuple[str, str, dict[str, Any]]] = []

    # boto3's names.
    def upload_file(self, Filename: str, Bucket: str, Key: str, ExtraArgs: dict[str, Any]) -> None:
        self.uploaded.append((Bucket, Key, ExtraArgs))


class Server:
    def __init__(self, root: Path) -> None:
        self.root = root
        self.ran: list[tuple[str, ...]] = []
        self.running: set[str] = set()

    def home(self, profile: profiles.Profile) -> Path:
        return profile.atlas_home

    def notes(self, profile: profiles.Profile) -> list[str]:
        with sqlite3.connect(paths.database(profile.atlas_home)) as reading:
            found = [body for (body,) in reading.execute("SELECT body FROM notes")]
        reading.close()
        return found


@pytest.fixture
def server(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Server:
    made = Server(tmp_path)
    monkeypatch.setattr(paths, "PROFILE_HOMES", tmp_path / "profiles")
    monkeypatch.setattr(paths, "PROFILE_BACKUPS", tmp_path / "backups")
    monkeypatch.setattr(profile_backup.backups, "SPARE_DISK", 0.0)
    for profile in (SAM, KIM):
        home = profile.atlas_home
        (home / "memories").mkdir(parents=True)
        (home / "memories" / "USER.md").write_text(f"{profile.name} sells.\n")
        with sqlite3.connect(paths.database(home)) as writing:
            writing.execute("PRAGMA journal_mode=WAL")
            writing.execute("CREATE TABLE notes (body TEXT)")
            writing.execute("INSERT INTO notes VALUES ('before')")
        writing.close()

    def read_registry() -> dict[str, Any]:
        return {"profiles": {"sam": {}, "kim": {}}}

    def run(*command: str) -> None:
        made.ran.append(command)

    def running(profile: profiles.Profile) -> bool:
        return profile.name in made.running

    monkeypatch.setattr(profiles, "read_registry", read_registry)
    monkeypatch.setattr(profiles, "run", run)
    monkeypatch.setattr(profile_backup, "running", running)
    return made


def test_each_profile_is_backed_up_and_sent_encrypted_with_its_manifest_last(
    server: Server,
) -> None:
    bucket = Bucket()
    settings = profile_backup.Settings(bucket="esoteria-atlas-backups", kms_key_id="alias/atlas")

    failed = profile_backup.daily(settings, bucket)

    assert failed == []
    assert [len(list((paths.PROFILE_BACKUPS / name).iterdir())) for name in ("kim", "sam")] == [
        1,
        1,
    ]
    sam = [key for _, key, _ in bucket.uploaded if key.startswith("atlas-profiles/sam/")]
    assert [key.rsplit("/", 1)[1] for key in sam] == [
        "atlas.db.gz",
        "files.tar.gz",
        "manifest.json",
    ]
    assert {bucket for bucket, _, _ in bucket.uploaded} == {"esoteria-atlas-backups"}
    assert all(
        extra == {"ServerSideEncryption": "aws:kms", "SSEKMSKeyId": "alias/atlas"}
        for _, _, extra in bucket.uploaded
    )


def test_without_a_bucket_backups_stay_on_the_server(server: Server) -> None:
    assert profile_backup.daily(profile_backup.Settings(), None) == []

    assert sorted(path.name for path in paths.PROFILE_BACKUPS.iterdir()) == ["kim", "sam"]


def test_one_profile_failing_still_backs_up_the_rest_and_says_which(server: Server) -> None:
    paths.database(SAM.atlas_home).unlink()

    failed = profile_backup.daily(profile_backup.Settings(), None)

    assert failed == ["sam"]
    assert profiles_backed_up() == ["kim"]


def profiles_backed_up() -> list[str]:
    return sorted(
        folder.name
        for folder in paths.PROFILE_BACKUPS.iterdir()
        if any((backup / "manifest.json").is_file() for backup in folder.iterdir())
    )


def old_backups(profile: profiles.Profile, days: int, *, unfinished: int = 0) -> Path:
    """`days` complete backups of `profile` from October, and `unfinished` cut short."""
    folder = paths.PROFILE_BACKUPS / profile.name
    for day in range(1, days + 1):
        (folder / f"202610{day:02}T021500Z").mkdir(parents=True)
        (folder / f"202610{day:02}T021500Z" / "manifest.json").write_text("{}")
    for day in range(1, unfinished + 1):
        (folder / f"202610{day:02}T021600Z.partial").mkdir(parents=True)
    return folder


def test_a_failing_backup_still_clears_unfinished_ones_and_those_past_the_limit(
    server: Server,
) -> None:
    """When a backup is refused or fails, unfinished folders and backups past the retention limit
    are still pruned rather than piling up."""
    folder = old_backups(SAM, 9, unfinished=3)
    paths.database(SAM.atlas_home).unlink()

    assert profile_backup.daily(profile_backup.Settings(), None) == ["sam"]

    # Without a bucket a week is kept: six while the seventh is taken, here refused.
    assert sorted(path.name for path in folder.iterdir()) == [
        f"202610{day:02}T021500Z" for day in range(4, 10)
    ]


def test_with_a_bucket_two_backups_stay_on_the_server(server: Server) -> None:
    sam, kim = old_backups(SAM, 9), old_backups(KIM, 9)

    profile_backup.daily(profile_backup.Settings(bucket="esoteria-atlas-backups"), Bucket())

    assert [len(list(folder.iterdir())) for folder in (sam, kim)] == [2, 2]
    assert sorted(path.name for path in sam.iterdir())[0] == "20261009T021500Z"


def test_the_last_complete_backup_stays_while_a_new_one_is_taken(server: Server) -> None:
    folder = old_backups(SAM, 2)
    paths.database(SAM.atlas_home).unlink()

    profile_backup.daily(profile_backup.Settings(keep=1), None)

    assert [path.name for path in folder.iterdir()] == ["20261002T021500Z"]


def test_settings_come_from_the_servers_backup_file(tmp_path: Path) -> None:
    file = tmp_path / "backups.json"
    file.write_text(json.dumps({"bucket": "b", "region": "us-east-2", "keep": 3}))

    settings = profile_backup.read_settings(file)

    assert settings == profile_backup.Settings(bucket="b", region="us-east-2", keep=3)
    assert profile_backup.read_settings(tmp_path / "missing.json") == profile_backup.Settings()


def test_restoring_a_live_profile_stops_it_sets_its_files_aside_and_starts_it_again(
    server: Server,
) -> None:
    server.running.add("sam")
    backup = profile_backup.back_up(SAM, profile_backup.Settings(), None)
    with sqlite3.connect(paths.database(SAM.atlas_home)) as writing:
        writing.execute("INSERT INTO notes VALUES ('after')")
    writing.close()
    (SAM.atlas_home / "memories" / "USER.md").write_text("changed\n")

    aside = profile_backup.restore_profile(backup, SAM)

    assert server.notes(SAM) == ["before"]
    assert (SAM.atlas_home / "memories" / "USER.md").read_text() == "sam sells.\n"
    assert (aside / "memories" / "USER.md").read_text() == "changed\n"
    assert server.ran == [("systemctl", "stop", *SAM.units), ("systemctl", "start", *SAM.units)]


def test_another_profiles_backup_is_never_put_into_a_profile(server: Server) -> None:
    backup = profile_backup.back_up(KIM, profile_backup.Settings(), None)
    # Fetched back from the bucket into a folder that doesn't name the profile.
    (server.root / "downloaded").mkdir()
    moved = backup.rename(server.root / "downloaded" / backup.name)

    with pytest.raises(profile_backup.backups.BackupError, match="kim's, not sam's"):
        profile_backup.restore_profile(moved, SAM)

    assert server.ran == []
    assert server.notes(SAM) == ["before"]


def test_a_stopped_profile_stays_stopped_after_its_restore(server: Server) -> None:
    backup = profile_backup.back_up(KIM, profile_backup.Settings(), None)

    profile_backup.restore_profile(backup, KIM)

    assert server.ran == [("systemctl", "stop", *KIM.units)]
