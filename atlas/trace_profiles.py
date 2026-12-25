"""The profiles an Admin's `atlas trace` reads: this one, one user's or every user's on the server,
each opened read-only where it lies. Test-set Reruns alone record experiment lifecycle metadata in
the source profile so its worker can delete those copies."""

import os
import re
import sqlite3
from collections.abc import Generator
from contextlib import contextmanager
from dataclasses import dataclass
from datetime import UTC, datetime, timedelta
from pathlib import Path

from atlas import config, paths
from atlas.gateway.registry import PROFILE_NAME
from atlas.langfuse_config import LangfuseSettings, langfuse_settings
from atlas.store import db


@dataclass(frozen=True)
class Profile:
    """A profile's name and its database, open for reading; `other` when it is not this one."""

    name: str
    database: sqlite3.Connection
    other: bool


def named(profile: Profile, line: str) -> str:
    """A line, led by its profile's name when it is another profile's."""
    return f"{profile.name}  {line}\n" if profile.other else f"{line}\n"


class NoProfile(Exception):
    """The user named has no profile under the root."""


@contextmanager
def opened(
    *, rep: str | None, every: bool, root: Path, writable: bool = False
) -> Generator[list[Profile]]:
    """With `every`, each profile under `root` (`root/<name>/.atlas/atlas.db`), by name; with
    `rep` (allow-word: rep), that user's; otherwise this profile. `writable` is only for test-set
    lifecycle metadata. Raises NoProfile for a user with no database."""
    if not every and rep is None:
        own = _own(writable=writable)
        try:
            yield [Profile(config.profile_name(), own, other=False)]
        finally:
            own.close()
        return
    databases = (
        _every_database(root) if every else [_database(root, rep or "")]  # allow-word: rep
    )
    found = [
        Profile(
            path.parent.parent.name, _read_write(path) if writable else _read_only(path), other=True
        )
        for path in databases
    ]
    try:
        yield found
    finally:
        for profile in found:
            profile.database.close()


@contextmanager
def one(name: str, *, root: Path, writable: bool = False) -> Generator[sqlite3.Connection]:
    """The database of the profile `name`: this one when it is this profile's name, else the
    user's under `root`, read-only unless `writable` records experiment lifecycle metadata.
    Raises NoProfile."""
    own = name == config.profile_name()
    with opened(
        rep=None if own else name,  # allow-word: rep
        every=False,
        root=root,
        writable=writable,
    ) as found:
        yield found[0].database


def langfuse(name: str | None, *, root: Path) -> LangfuseSettings | None:
    """Where Traces go: the Langfuse this profile's config.yaml names, or profile `name`'s."""
    theirs = paths.config_file(paths.profile_atlas_home(name, root)) if name else None
    return langfuse_settings(theirs)


def server_keys(keys: Path = paths.SERVER_KEYS) -> None:
    """For an Admin's command on the server (root): the server's keys (OpenAI's, Langfuse's) from
    its key file into the environment, as systemd gives them to each profile's services, each
    unless already set. One `NAME=value` per line (`set-key` writes it); a file that can't be read
    gives none."""
    try:
        lines = keys.read_text().splitlines()
    except OSError:
        return
    for line in lines:
        name, equals, value = line.partition("=")
        if equals and re.fullmatch(r"[A-Z][A-Z0-9_]*", name):
            os.environ.setdefault(name, value)


def since(text: str, *, now: datetime) -> float:
    """`24h` or `7d` before now, or a date or time (`2026-10-09`, `2026-10-09T15:30`), in UTC
    unless an offset is written (`2026-10-09T17:30+02:00`, `2026-10-09T15:30Z`), as Unix seconds.
    Raises ValueError for anything else."""
    relative = re.fullmatch(r"(\d+)([hd])", text)
    if relative:
        hours = int(relative[1]) * (24 if relative[2] == "d" else 1)
        return (now - timedelta(hours=hours)).timestamp()
    written = datetime.fromisoformat(text)
    return (written if written.tzinfo else written.replace(tzinfo=UTC)).timestamp()


def _every_database(root: Path) -> list[Path]:
    """Each profile's atlas.db under `root`, in the order of the profiles' names."""
    if not root.is_dir():
        return []
    homes = (paths.profile_atlas_home(folder.name, root) for folder in sorted(root.iterdir()))
    return [path for home in homes if (path := paths.database(home)).is_file()]


def _database(root: Path, name: str) -> Path:
    path = paths.database(paths.profile_atlas_home(name, root))
    if not PROFILE_NAME.fullmatch(name) or not path.is_file():
        raise NoProfile(name)
    return path


def _own(*, writable: bool) -> sqlite3.Connection:
    if writable:
        return db.connect()
    path = paths.database()
    if not path.is_file():
        raise NoProfile(config.profile_name())
    return _read_only(path)


def _read_only(path: Path) -> sqlite3.Connection:
    return sqlite3.connect(f"{path.resolve().as_uri()}?mode=ro", uri=True, check_same_thread=False)


def _read_write(path: Path) -> sqlite3.Connection:
    database = sqlite3.connect(path, check_same_thread=False)
    try:
        database.execute("PRAGMA foreign_keys=ON")
        db.migrate(database)
    except BaseException:
        database.close()
        raise
    return database
