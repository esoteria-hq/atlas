"""Retain GUID-bound completed download bytes with exclusive bounded filenames."""

import contextlib
import os
import stat
from collections.abc import Generator
from contextlib import contextmanager
from pathlib import Path
from typing import BinaryIO

from cloud_computer.browser_errors import NotAllowed
from cloud_computer.contracts import DownloadOutcome


def safe_name(suggested: str) -> str:
    name = Path(suggested.replace("\\", "/")).name.replace("\x00", "")
    if name in ("", ".", ".."):
        return "download"
    original = Path(name)
    suffix = original.suffix if len(original.suffix.encode()) <= 30 else ""
    stem = name[: -len(suffix)] if suffix else name
    return stem.encode()[: 220 - len(suffix.encode())].decode("utf-8", errors="ignore") + suffix


def outcome(file: Path, downloads: Path, named: str = "downloads") -> DownloadOutcome:
    """Check retained regular-file metadata without applying the file-transfer byte limit; the
    file's path is `named` (how Atlas names the downloads folder) and its name."""
    try:
        relative = file.relative_to(downloads)
    except ValueError:
        raise NotAllowed("The download is outside this task's downloads.") from None
    if len(relative.parts) != 1:
        raise NotAllowed("The download must be a retained file directly in downloads.")
    directory = os.open(downloads, os.O_RDONLY | os.O_DIRECTORY | os.O_NOFOLLOW)
    try:
        descriptor = os.open(
            relative.name, os.O_RDONLY | os.O_NONBLOCK | os.O_NOFOLLOW, dir_fd=directory
        )
        try:
            details = os.fstat(descriptor)
            if not stat.S_ISREG(details.st_mode):
                raise NotAllowed("The completed download is not a regular task file.")
            return DownloadOutcome(
                path=f"{named}/{relative.name}", name=relative.name, size=details.st_size
            )
        finally:
            os.close(descriptor)
    finally:
        os.close(directory)


def completed_files(downloads: Path, started: dict[str, str], completed: set[str]) -> list[str]:
    names: list[str] = []
    directory = os.open(downloads, os.O_RDONLY | os.O_DIRECTORY | os.O_NOFOLLOW)
    try:
        for guid in completed:
            if not guid or any(char not in "abcdefABCDEF0123456789-" for char in guid):
                continue
            if not stat.S_ISREG(os.stat(guid, dir_fd=directory, follow_symlinks=False).st_mode):
                continue
            suggested = safe_name(started[guid])
            if suggested in ("", ".", ".."):
                suggested = "download"
            original = Path(suggested)
            for count in range(1000):
                name = suggested if count == 0 else f"{original.stem} ({count}){original.suffix}"
                try:
                    os.link(
                        guid,
                        name,
                        src_dir_fd=directory,
                        dst_dir_fd=directory,
                        follow_symlinks=False,
                    )
                except FileExistsError:
                    continue
                os.unlink(guid, dir_fd=directory)
                names.append(name)
                break
    finally:
        os.close(directory)
    return names


def discard(downloads: Path, guid: str) -> None:
    """Remove the bytes Chrome kept under a GUID no task row owns, never following a swap."""
    if not guid or any(char not in "abcdefABCDEF0123456789-" for char in guid):
        return
    directory = os.open(downloads, os.O_RDONLY | os.O_DIRECTORY | os.O_NOFOLLOW)
    try:
        with contextlib.suppress(FileNotFoundError):
            os.unlink(guid, dir_fd=directory)
    finally:
        os.close(directory)


@contextmanager
def staging(downloads: Path, identity: str) -> Generator[BinaryIO]:
    """Own an exclusive partial file by directory descriptor; cleanup never follows a swap.

    Finalization may move the GUID into its verified name before this context exits.
    """
    if not identity or any(char not in "abcdefABCDEF0123456789-" for char in identity):
        raise NotAllowed("A staged transfer must have a private GUID identity.")
    directory = os.open(downloads, os.O_RDONLY | os.O_DIRECTORY | os.O_NOFOLLOW)
    try:
        descriptor = os.open(
            identity, os.O_WRONLY | os.O_CREAT | os.O_EXCL | os.O_NOFOLLOW, 0o600, dir_fd=directory
        )
        try:
            with os.fdopen(descriptor, "wb") as output:
                yield output
        finally:
            with contextlib.suppress(FileNotFoundError):
                os.unlink(identity, dir_fd=directory)
    finally:
        os.close(directory)
