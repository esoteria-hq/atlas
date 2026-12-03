"""Carrying a file or folder to another disk, where one rename can't move it: a delete from an old
task's folder on the size-capped disk into the trash on the data disk, and each file the move-in
takes from there into the home folder."""

import os
import secrets
import shutil
import stat
from collections.abc import Generator
from contextlib import contextmanager, suppress
from pathlib import Path
from typing import Literal

from cloud_computer.file_flags import NOFOLLOW

_NOT_FOLLOWED = NOFOLLOW | getattr(os, "O_CLOEXEC", 0)
_FOLDER = os.O_RDONLY | getattr(os, "O_DIRECTORY", 0) | _NOT_FOLLOWED

type _Kind = Literal["link", "folder", "file", "special"]


class SpecialFile(Exception):
    """The entry to carry holds a special file (a pipe, a socket), which isn't copied; the
    message is its path below the entry."""


class OriginalLeft(Exception):
    """The entry is whole in its new place, but removing the original stopped at `path` (below
    the source folder, starting with the entry's name) for `reason`."""

    def __init__(self, path: str, reason: str) -> None:
        super().__init__(f"{path}: {reason}")
        self.path = path
        self.reason = reason


def carry_at(source: int, name: str, target: int) -> None:
    """Move `name` from the folder open as `source` into the one open as `target`, on another
    disk. The whole entry is checked first, so a special file in it refuses the move
    (`SpecialFile`) before anything is copied. It is copied under a temporary name (a link as a
    link), each file and folder synced, put in place by one rename, and only then the original
    removed. Should that removal stop partway (`OriginalLeft`), the copy is already whole in
    `target`, so nothing is lost: what remains of the original is a second copy."""
    _check(source, name, name)
    temporary = f".carrying-{secrets.token_hex(8)}"
    try:
        _copy(source, name, target, temporary, name)
        os.fsync(target)
        os.replace(temporary, name, src_dir_fd=target, dst_dir_fd=target)
        os.fsync(target)
    except BaseException:
        # The copy's own failure is what to report, not a half-made copy left behind.
        with suppress(OriginalLeft):
            _remove(target, temporary, temporary)
        raise
    _remove(source, name, name)


def carry_file(source: Path, named: Path, temporary: Path) -> None:
    """Move the file or link at `source` to `named` on another disk, keeping its permissions and
    modified time. The caller's `temporary` is outside user folders, on the destination disk:
    copied there, synced, put in place by one rename, then the original removed. An interrupted
    copy is replaced on retry; a special file is refused (`SpecialFile`)."""
    temporary.parent.mkdir(mode=0o700, exist_ok=True)
    with (
        _opened(source.parent) as origin,
        _opened(named.parent) as target,
        _opened(temporary.parent, nofollow=True) as staging,
    ):
        with suppress(FileNotFoundError):
            os.unlink(temporary.name, dir_fd=staging)
        try:
            _copy(origin, source.name, staging, temporary.name, source.name, kept=True)
            os.replace(temporary.name, named.name, src_dir_fd=staging, dst_dir_fd=target)
            os.fsync(target)
        except BaseException:
            # The copy's own failure is what to report, not a half-made copy left behind.
            with suppress(OriginalLeft):
                _remove(staging, temporary.name, temporary.name)
            raise
        os.unlink(source.name, dir_fd=origin)


@contextmanager
def _opened(folder: Path, *, nofollow: bool = False) -> Generator[int]:
    opened = os.open(folder, _FOLDER if nofollow else os.O_RDONLY | os.O_DIRECTORY)
    try:
        yield opened
    finally:
        os.close(opened)


def _kind(folder: int, name: str) -> _Kind:
    mode = os.stat(name, dir_fd=folder, follow_symlinks=False).st_mode
    if stat.S_ISLNK(mode):
        return "link"
    if stat.S_ISDIR(mode):
        return "folder"
    return "file" if stat.S_ISREG(mode) else "special"


@contextmanager
def _inside(folder: int, name: str) -> Generator[tuple[int, list[str]]]:
    """The folder `name` opened without following a link, and its entries."""
    inner = os.open(name, _FOLDER, dir_fd=folder)
    try:
        yield inner, os.listdir(inner)
    finally:
        os.close(inner)


def _check(folder: int, name: str, path: str) -> None:
    kind = _kind(folder, name)
    if kind == "special":
        raise SpecialFile(path)
    if kind == "folder":
        with _inside(folder, name) as (inner, entries):
            for each in entries:
                _check(inner, each, f"{path}/{each}")


def _copy(
    source: int, name: str, target: int, copied: str, path: str, *, kept: bool = False
) -> None:
    """`name` in `source` copied as `copied` in `target` and synced: private to the service
    (files 0600, folders 0700), or, `kept`, a file with the original's permissions and times."""
    kind = _kind(source, name)
    if kind == "link":
        os.symlink(os.readlink(name, dir_fd=source), copied, dir_fd=target)
    elif kind == "folder":
        os.mkdir(copied, 0o700, dir_fd=target)
        made = os.open(copied, _FOLDER, dir_fd=target)
        try:
            with _inside(source, name) as (inner, entries):
                for each in entries:
                    _copy(inner, each, made, each, f"{path}/{each}")
            os.fsync(made)
        finally:
            os.close(made)
    elif kind == "file":
        # A pipe that took a file's place since the check isn't opened: it would wait for a writer.
        read = os.open(name, os.O_RDONLY | os.O_NONBLOCK | _NOT_FOLLOWED, dir_fd=source)
        written = os.open(copied, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600, dir_fd=target)
        with os.fdopen(read, "rb") as original, os.fdopen(written, "wb") as copy:
            found = os.fstat(original.fileno())
            if not stat.S_ISREG(found.st_mode):
                raise SpecialFile(path)
            shutil.copyfileobj(original, copy)
            copy.flush()
            if kept:
                os.fchmod(copy.fileno(), stat.S_IMODE(found.st_mode))
                os.utime(copy.fileno(), ns=(found.st_atime_ns, found.st_mtime_ns))
            os.fsync(copy.fileno())
    else:
        raise SpecialFile(path)


def _remove(folder: int, name: str, path: str) -> None:
    """`name` in `folder` removed, a folder with all it holds; `OriginalLeft` names the first
    part that couldn't be."""
    try:
        if _kind(folder, name) == "folder":
            with _inside(folder, name) as (inner, entries):
                for each in entries:
                    _remove(inner, each, f"{path}/{each}")
            os.rmdir(name, dir_fd=folder)
        else:
            os.unlink(name, dir_fd=folder)
    except FileNotFoundError:
        return
    except OSError as error:
        raise OriginalLeft(path, error.strerror or str(error)) from None
