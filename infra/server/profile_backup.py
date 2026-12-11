"""Every profile's daily backup, and putting one back: `profile-backup daily | take <name> | list
[<name>] | restore <backup> (--into <folder> | --profile <name>)`.

Root, installed as /usr/local/sbin/profile-backup and run daily by atlas-profile-backups.timer.
Backups land in `paths.PROFILE_BACKUPS/<name>/<UTC time>/` (`backups.take`), the newest `keep`
kept. With a bucket in `paths.BACKUP_SETTINGS` each also goes to S3 with the server's instance
role, encrypted there with KMS, and S3 holds the history; without one they stay on this disk only
(docs/adr/2026-10-25-a-deploy-copies-each-database-before-migrating.md).
"""

import argparse
import json
import os
import shutil
import sqlite3
import subprocess
import sys
from dataclasses import dataclass
from datetime import UTC, datetime
from pathlib import Path
from typing import Any, Protocol, cast

import backups
import profiles

from atlas import paths

# The database before the files, the manifest last: a manifest in the bucket means a whole backup.
UPLOADED = ("atlas.db.gz", "files.tar.gz", backups.MANIFEST)


# How many backups each profile keeps on this disk when `keep` isn't set: with a bucket, today's
# and yesterday's (a restore without fetching from S3, and one whole copy here while the next is
# taken); without one, a week, since this disk is all there is.
KEEP_WITH_BUCKET = 2
KEEP_WITHOUT_BUCKET = 7


@dataclass(frozen=True)
class Settings:
    """`/etc/atlas/backups.json`: how many backups each profile keeps here (`keep`, by default
    `KEEP_WITH_BUCKET` or `KEEP_WITHOUT_BUCKET`), and the S3 bucket (with its region, key prefix
    and KMS key) they also go to, when set."""

    keep: int | None = None
    bucket: str | None = None
    region: str | None = None
    prefix: str = "atlas-profiles/"
    kms_key_id: str | None = None

    @property
    def kept_here(self) -> int:
        if self.keep is not None:
            return self.keep
        return KEEP_WITH_BUCKET if self.bucket else KEEP_WITHOUT_BUCKET


class Bucket(Protocol):
    """The S3 client's one call the round makes (boto3's names)."""

    def upload_file(
        self,
        Filename: str,
        Bucket: str,
        Key: str,
        ExtraArgs: dict[str, Any],
    ) -> None: ...


def read_settings(file: Path = paths.BACKUP_SETTINGS) -> Settings:
    """The settings in `file`, or the defaults (no bucket, a week kept) when there is none."""
    try:
        written = json.loads(file.read_text())
    except FileNotFoundError:
        return Settings()
    return Settings(**written)


def daily(settings: Settings, bucket: Bucket | None) -> list[str]:
    """Every profile backed up (`back_up`); returns the names of those that failed, each said on
    stderr. One failing never stops the rest."""
    failed: list[str] = []
    for profile in profiles.registered_profiles():
        try:
            backup = back_up(profile, settings, bucket)
        except Exception as error:  # noqa: BLE001 - whatever stops one profile's backup (a full disk, S3 refusing) never stops the rest
            failed.append(profile.name)
            print(f"profile-backup: {profile.name} wasn't backed up: {error}", file=sys.stderr)
        else:
            print(f"{profile.name}: {backup}")
    return failed


def back_up(profile: profiles.Profile, settings: Settings, bucket: Bucket | None) -> Path:
    """One backup of `profile`, sent to the bucket when there is one. Before it, the unfinished
    backups go and the complete ones past one less than `settings.kept_here` (never the newest),
    so a day that fails can't leave more on the disk than one that works; after it, worked or
    not, those past `kept_here` and its own unfinished folder."""
    folder = paths.PROFILE_BACKUPS / profile.name
    backups.prune(folder, keep=max(settings.kept_here - 1, 1))
    try:
        backup = backups.take(
            profile.atlas_home, folder, release=backups.release(), profile=profile.name
        )
        if bucket is not None and settings.bucket is not None:
            encrypted = {"ServerSideEncryption": "aws:kms"}
            if settings.kms_key_id:
                encrypted["SSEKMSKeyId"] = settings.kms_key_id
            for name in UPLOADED:
                key = f"{settings.prefix}{profile.name}/{backup.name}/{name}"
                bucket.upload_file(str(backup / name), settings.bucket, key, ExtraArgs=encrypted)
    finally:
        backups.prune(folder, keep=settings.kept_here)
    return backup


def restore_profile(backup: Path, profile: profiles.Profile) -> Path:
    """`backup` put back into the live `profile`: checked whole in a staging folder first, then
    the profile stopped, its database and backed-up files moved aside into a folder in its home
    (returned), the backup's moved in, and the profile started again if it was running. What it
    replaces is what the backup was taken to carry (`backups.carried`), a reset's folders of files
    Atlas made, sent in chats and saved among them, each moved aside even when the backup has
    none of it. Everything else in the home (credentials; those folders, for a daily backup) is
    left as it is. Refused, with nothing touched, when `backup` is another profile's."""
    if (taken_of := backups.profile_of(backup)) != profile.name:
        raise backups.BackupError(f"{backup} is {taken_of}'s, not {profile.name}'s")
    home = profile.atlas_home
    stamp = datetime.now(UTC).strftime("%Y%m%dT%H%M%SZ")
    staging = home.parent / f".restoring-{stamp}"
    try:
        backups.restore_into(backup, staging)
    except backups.BackupError:
        shutil.rmtree(staging, ignore_errors=True)
        raise
    was_running = running(profile)
    profiles.run("systemctl", "stop", *profile.units)
    aside = home.parent / f"before-restore-{stamp}"
    aside.mkdir(mode=0o700)
    database = paths.database(home)
    replaced = [database, *backups.carried(backup, home)]
    for path in [*replaced, *(database.with_name(database.name + s) for s in backups.SIDE_FILES)]:
        if path.exists():
            path.rename(aside / path.name)
    for path in replaced:
        staged = staging / path.relative_to(home)
        if staged.exists():
            staged.rename(path)
            _own_like_home(path, home)
    shutil.rmtree(staging)
    if was_running:
        profiles.run("systemctl", "start", *profile.units)
    return aside


def running(profile: profiles.Profile) -> bool:
    found = subprocess.run(
        ["systemctl", "is-active", "--quiet", *profile.units], check=False
    ).returncode
    return found == 0


def _own_like_home(path: Path, home: Path) -> None:
    owner = home.stat()
    inside: list[Path] = list(path.rglob("*")) if path.is_dir() else []
    for each in [path, *inside]:
        if not each.is_symlink():
            os.chown(each, owner.st_uid, owner.st_gid)


def _bucket(settings: Settings) -> Bucket | None:
    if settings.bucket is None:
        return None
    import boto3  # pyright: ignore[reportMissingTypeStubs] - boto3 ships no type stubs

    client = boto3.client("s3", region_name=settings.region)  # pyright: ignore[reportUnknownMemberType, reportUnknownVariableType] - boto3 ships no stubs
    return cast(Bucket, client)


def main(argv: list[str] | None = None) -> None:
    args = _parser().parse_args(argv)
    settings = read_settings()
    try:
        if args.command == "daily":
            if failed := daily(settings, _bucket(settings)):
                sys.exit(f"profile-backup: not backed up: {', '.join(failed)}")
        elif args.command == "take":
            profile = profiles.Profile.named(args.name)
            folder = args.to if args.to is not None else paths.PROFILE_BACKUPS / profile.name
            print(
                backups.take(
                    profile.atlas_home, folder, release=backups.release(), profile=profile.name
                )
            )
        elif args.command == "list":
            for folder in sorted(paths.PROFILE_BACKUPS.glob(args.name or "*")):
                for backup in sorted([*folder.glob("*"), *folder.glob(f"{backups.RESETS}/*")]):
                    if (backup / backups.MANIFEST).is_file():
                        print(backup)
        elif args.into is not None:
            restored = backups.restore_into(args.backup, args.into)
            print(f"restored into {args.into}, checked: {json.dumps(restored.rows)}")
            print(f"files: {', '.join(restored.files) or 'none'}")
        else:
            aside = restore_profile(args.backup, profiles.Profile.named(args.profile))
            print(f"{args.profile} restored from {args.backup}; what it had is in {aside}")
    except (backups.BackupError, profiles.ProfileError, OSError, sqlite3.Error) as failed:
        sys.exit(f"profile-backup: {failed}")


def _parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(prog="profile-backup")
    commands = parser.add_subparsers(dest="command", required=True)
    commands.add_parser("daily", help="back up every profile (atlas-profile-backups.timer)")
    take = commands.add_parser("take", help="back up one profile now")
    take.add_argument("name")
    take.add_argument("--to", type=Path, help="a folder other than the profile's backups")
    listing = commands.add_parser("list", help="the backups kept on this server")
    listing.add_argument("name", nargs="?")
    restore = commands.add_parser("restore", help="put a backup down, checked against its manifest")
    restore.add_argument("backup", type=Path)
    where = restore.add_mutually_exclusive_group(required=True)
    where.add_argument("--into", type=Path, help="a new folder: a drill, or to look inside")
    where.add_argument("--profile", help="the live profile: stopped, replaced, started again")
    return parser


if __name__ == "__main__":
    main()
