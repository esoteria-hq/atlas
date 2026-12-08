"""Retain GUID-bound completed download bytes with exclusive bounded filenames."""

import contextlib
import os
import stat
from collections.abc import Generator
from contextlib import contextmanager
from dataclasses import dataclass
from pathlib import Path
from typing import BinaryIO

from cloud_computer.browser_errors import NotAllowed
from cloud_computer.contracts import DownloadOutcome
from cloud_computer.file_flags import NOFOLLOW, NONBLOCK, OPENS_FOLDERS


@dataclass(frozen=True, slots=True)
class _Folder:
    """Windows can't open a folder: there `fd` is None and entries go by their whole path."""

    path: Path
    fd: int | None

    def entry(self, name: str) -> str:
        return name if self.fd is not None else str(self.path / name)


@contextmanager
def _opened(downloads: Path) -> Generator[_Folder]:
    if not OPENS_FOLDERS:
        yield _Folder(downloads, None)
        return
    descriptor = os.open(downloads, os.O_RDONLY | os.O_DIRECTORY | NOFOLLOW)
    try:
        yield _Folder(downloads, descriptor)
    finally:
        os.close(descriptor)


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
    with _opened(downloads) as folder:
        descriptor = os.open(
            folder.entry(relative.name), os.O_RDONLY | NONBLOCK | NOFOLLOW, dir_fd=folder.fd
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


def completed_files(downloads: Path, started: dict[str, str], completed: set[str]) -> list[str]:
    names: list[str] = []
    with _opened(downloads) as folder:
        for guid in completed:
            if not guid or any(char not in "abcdefABCDEF0123456789-" for char in guid):
                continue
            found = os.stat(folder.entry(guid), dir_fd=folder.fd, follow_symlinks=False)
            if not stat.S_ISREG(found.st_mode):
                continue
            suggested = safe_name(started[guid])
            if suggested in ("", ".", ".."):
                suggested = "download"
            original = Path(suggested)
            for count in range(1000):
                name = suggested if count == 0 else f"{original.stem} ({count}){original.suffix}"
                try:
                    if os.link in os.supports_follow_symlinks:
                        os.link(
                            folder.entry(guid),
                            folder.entry(name),
                            src_dir_fd=folder.fd,
                            dst_dir_fd=folder.fd,
                            follow_symlinks=False,
                        )
                    else:
                        os.link(
                            folder.entry(guid),
                            folder.entry(name),
                            src_dir_fd=folder.fd,
                            dst_dir_fd=folder.fd,
                        )
                except FileExistsError:
                    continue
                os.unlink(folder.entry(guid), dir_fd=folder.fd)
                names.append(name)
                break
    return names


def discard(downloads: Path, guid: str) -> None:
    """Remove the bytes Chrome kept under a GUID no task row owns, never following a swap."""
    if not guid or any(char not in "abcdefABCDEF0123456789-" for char in guid):
        return
    with _opened(downloads) as folder, contextlib.suppress(FileNotFoundError):
        os.unlink(folder.entry(guid), dir_fd=folder.fd)


@contextmanager
def staging(downloads: Path, identity: str) -> Generator[BinaryIO]:
    """Own an exclusive partial file by directory descriptor; cleanup never follows a swap.

    Finalization may move the GUID into its verified name before this context exits.
    """
    if not identity or any(char not in "abcdefABCDEF0123456789-" for char in identity):
        raise NotAllowed("A staged transfer must have a private GUID identity.")
    with _opened(downloads) as folder:
        descriptor = os.open(
            folder.entry(identity),
            os.O_WRONLY | os.O_CREAT | os.O_EXCL | NOFOLLOW,
            0o600,
            dir_fd=folder.fd,
        )
        try:
            with os.fdopen(descriptor, "wb") as output:
                yield output
        finally:
            with contextlib.suppress(FileNotFoundError):
                os.unlink(folder.entry(identity), dir_fd=folder.fd)
