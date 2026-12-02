"""A profile's own random secrets, each 32 bytes in a 0600 file of its own under credentials/,
made the first time one is asked for and the same after: kept with the profile's other local
secrets, never in the database, whose rows go into backups."""

import contextlib
import os
import secrets
from pathlib import Path

SECRET_BYTES = 32

# Each secret as this process read it, with the file it read it from: asked for on every keyed
# request, read again only when the file is another (made again, replaced).
_read: dict[Path, tuple[tuple[int, int] | None, bytes]] = {}


def secret(path: Path) -> bytes:
    """The secret kept at `path`, made now if there is none. Two processes asking at once keep
    the same one: each writes its own candidate and links it in, and only the first link
    lands. A file emptied or cut short is replaced, never used as a key anyone could guess."""
    kept = _read.get(path)
    if kept is not None and kept[0] == _which(path):
        return kept[1]
    path.parent.mkdir(mode=0o700, parents=True, exist_ok=True)
    if not path.exists():
        _write(path, replace=False)
    value = path.read_bytes()
    if len(value) != SECRET_BYTES:
        _write(path, replace=True)
        value = path.read_bytes()
    _read[path] = (_which(path), value)
    return value


def _which(path: Path) -> tuple[int, int] | None:
    """Which file is at `path` (its inode and when it last changed), without reading it."""
    try:
        stat = path.stat()
    except FileNotFoundError:
        return None
    return (stat.st_ino, stat.st_mtime_ns)


def _write(path: Path, *, replace: bool) -> None:
    candidate = path.with_name(path.name + "." + secrets.token_hex(8))
    try:
        descriptor = os.open(candidate, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600)
        with os.fdopen(descriptor, "wb") as target:
            target.write(secrets.token_bytes(SECRET_BYTES))
            target.flush()
            os.fsync(target.fileno())
        if replace:
            os.replace(candidate, path)
        else:
            with contextlib.suppress(FileExistsError):
                os.link(candidate, path)
    finally:
        candidate.unlink(missing_ok=True)
