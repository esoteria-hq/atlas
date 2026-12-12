"""`profilectl reset`: a test profile readied for another tester, as root (`infra/server/README.md`,
Resetting a test profile)."""

import sqlite3
import subprocess
from pathlib import Path

import backups
import profiles
from profiles import Profile, ProfileError, die

from atlas import paths
from atlas.gateway.accounts import normal_email


def reset(profile: Profile, *, email: str, next_tester: bool) -> Path:
    """A test profile reset, with `next_tester` for its next tester. Refused, nothing changed,
    unless its Account's email is `email` (in any case) and the disk has room for its backup.
    Then, with every unit of it stopped (`profiles.stopped`): a backup of it as it is
    (`backups.take`, into its own `RESETS` folder, which the daily backups never prune, with the
    files a reset for the next tester deletes, `backups.reset_files`); its own
    `atlas forget-everything` with the server's keys, as its units get them (with `--next-tester`,
    Atlas's own past work and every brief and file it made too); with `next_tester`, every
    computer it had signed out (`profiles.sign_out`); and `atlas compact`. The units that were
    running start again however that ends; then, with `next_tester` and its API running, it waits
    until the API answers with the new token. Every error says what was done and names the
    backup. Returns the backup. Running it again ends the same, with one more backup."""
    _check_email(profile, email)
    folder = paths.PROFILE_BACKUPS / profile.name / backups.RESETS
    _ensure_room(profile, folder)
    signed = " and its last tester is signed out" if next_tester else "; nobody was signed out"
    # Where the next tester's line comes from when a failure keeps this command from printing it.
    line = f"`profilectl rotate-token {profile.name}` prints one for the next tester. "
    line = line if next_tester else ""
    backup: Path | None = None
    token: str | None = None
    try:
        with profiles.stopped(profile) as running:
            backup = _back_up(profile, folder)
            _forget(profile, backup, next_tester=next_tester)
            if next_tester:
                token = _sign_out(profile, backup)
            _compact(profile, backup, said=f"{profile.name} is reset{signed}", line=line)
    except profiles.NotStartedAgain as not_started:
        die(f"{profile.name} is reset{signed}, but {not_started}. {line}{_from_before(backup)}")
    if token is not None and profile.unit in running:
        try:
            profiles.wait_until_reachable(profile, token)
        except ProfileError as failed:
            die(
                f"{profile.name} is reset{signed}, but {failed}: see `journalctl -u "
                f"{profile.unit}`; once it answers, {line}{_from_before(backup)}"
            )
    return backup


def _check_email(profile: Profile, email: str) -> None:
    with profiles.open_accounts() as accounts:
        account = accounts.account_of_profile(profile.name)
    held = account.email if account is not None else None
    if held is None or normal_email(held) != normal_email(email):
        die(
            f"{profile.name}'s Account email is {held or 'not set'}, not {email}: nothing was "
            "changed"
        )


def _ensure_room(profile: Profile, folder: Path) -> None:
    home = profile.atlas_home
    try:
        folder.mkdir(mode=0o700, parents=True, exist_ok=True)
        files = backups.size_of([*backups.kept_files(home), *backups.reset_files(home)])
        backups.ensure_room(folder, paths.database(home).stat().st_size + files)
    except (backups.BackupError, OSError) as refused:
        die(f"{profile.name} wasn't backed up, so nothing was changed: {refused}")


def _back_up(profile: Profile, folder: Path) -> Path:
    try:
        return backups.take(
            profile.atlas_home, folder, release=backups.release(), profile=profile.name,
            for_reset=True,
        )  # fmt: skip
    except (backups.BackupError, OSError, sqlite3.Error) as failed:
        die(f"{profile.name} wasn't backed up, so nothing was changed: {failed}")


def _forget(profile: Profile, backup: Path, *, next_tester: bool) -> None:
    also = ("--next-tester",) if next_tester else ()
    try:
        profiles.as_profile(profile, "forget-everything", *also, server_keys=True, to_stderr=True)
    except subprocess.CalledProcessError:
        die(
            f"{profile.name}'s `atlas forget-everything` failed (its error is above), so the "
            f"reset stopped there and nobody was signed out. {_from_before(backup)}"
        )


def _sign_out(profile: Profile, backup: Path) -> str:
    try:
        return profiles.sign_out(profile)
    except profiles.NotSignedOut as failed:
        die(
            f"{profile.name}'s Forget everything worked, but {failed}, and the reset stopped "
            f"there. Run `profilectl rotate-token {profile.name}` to sign them out. "
            f"{_from_before(backup)}"
        )


def _compact(profile: Profile, backup: Path, *, said: str, line: str) -> None:
    try:
        profiles.as_profile(profile, "compact", to_stderr=True)
    except subprocess.CalledProcessError:
        die(
            f"{said}, but `atlas compact` failed (its error is above), so its database keeps its "
            f"free pages: `profilectl compact {profile.name}` tries again. {line}"
            f"{_from_before(backup)}"
        )


def _from_before(backup: Path | None) -> str:
    return f"Its backup from before the reset is {backup}"
