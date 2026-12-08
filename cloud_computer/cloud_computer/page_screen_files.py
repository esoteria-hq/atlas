"""Scoped in-pane upload staging and download reading for Atlas's Chrome.

Never accesses arbitrary paths on the user's computer: uploads land in a private temporary folder
owned by the Screen and cleaned up when the Screen closes, and downloads read only completed regular
files directly inside the task's own Chrome downloads directory.
"""

from __future__ import annotations

import os
import stat
import tempfile
import uuid
from pathlib import Path
from typing import TYPE_CHECKING

from cloud_computer.browser_download_files import safe_name
from cloud_computer.file_flags import NOFOLLOW, NONBLOCK
from cloud_computer.page_screen_frames import (
    MAX_DOWNLOADS,
    MAX_FILE_BYTES,
    DownloadItem,
    DownloadState,
)

if TYPE_CHECKING:
    from cloud_computer.browser_downloads import Transfers


class PaneDownloads:
    """Tracks browser downloads observed directly by the Screen while the user holds the page,
    kept in a private 0700 temp folder separate from Atlas's task downloads."""

    def __init__(self) -> None:
        self._rows: dict[str, DownloadItem] = {}
        self._dir: tempfile.TemporaryDirectory[str] | None = None

    def folder(self) -> str:
        """Private 0700 folder where user-initiated downloads land while the user holds the page."""
        if self._dir is None:
            self._dir = tempfile.TemporaryDirectory(prefix="atlas-pane-download-")
            os.chmod(self._dir.name, 0o700)
        return self._dir.name

    def close(self) -> None:
        folder, self._dir = self._dir, None
        if folder is not None:
            folder.cleanup()

    def started(self, guid: str, suggested: str) -> None:
        if not guid or any(c not in "abcdefABCDEF0123456789-" for c in guid):
            return
        self._rows[guid] = DownloadItem(
            id=guid,
            name=safe_name(suggested or "download"),
            state="progressing",
            received=0,
            total=0,
        )

    def progressed(self, guid: str, state: str, received: int, total: int) -> None:
        existing = self._rows.get(guid)
        if existing is None:
            return
        mapped: DownloadState = (
            "completed"
            if state == "completed"
            else "failed"
            if state == "canceled"
            else "progressing"
        )
        self._rows[guid] = DownloadItem(
            id=existing.id,
            name=existing.name,
            state=mapped,
            received=max(0, received),
            total=max(0, total),
        )

    def items(self, transfers: Transfers) -> list[DownloadItem]:
        by_id: dict[str, DownloadItem] = {}
        for item in listed_downloads(transfers):
            by_id[item.id] = item
        for item in self._rows.values():
            by_id.setdefault(item.id, item)
        return list(by_id.values())[:MAX_DOWNLOADS]

    def read(self, transfers: Transfers, download_id: str) -> tuple[str, bytes] | None:
        found = read_completed_download(transfers, download_id)
        if found is not None:
            return found
        item = self._rows.get(download_id)
        if item is None or item.state != "completed" or self._dir is None:
            return None
        if any(c not in "abcdefABCDEF0123456789-" for c in download_id):
            return None
        raw = _read_regular_file(Path(self._dir.name) / download_id)
        return (item.name, raw) if raw is not None else None


class PaneUploads:
    """Per-Screen private temporary folder for files the user uploads in the right-side pane."""

    def __init__(self) -> None:
        self._dir: tempfile.TemporaryDirectory[str] | None = None

    def stage(self, filename: str, data: bytes) -> str:
        """Write `data` under a sanitized basename in a private 0700 subdir and return its path."""
        if len(data) > MAX_FILE_BYTES:
            raise ValueError(f"File exceeds {MAX_FILE_BYTES} bytes.")
        if self._dir is None:
            self._dir = tempfile.TemporaryDirectory(prefix="atlas-pane-upload-")
            os.chmod(self._dir.name, 0o700)
        slot = Path(self._dir.name) / uuid.uuid4().hex
        slot.mkdir(mode=0o700, parents=True, exist_ok=True)
        name = safe_name(filename)
        target = slot / name
        fd = os.open(target, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600)
        try:
            with os.fdopen(fd, "wb") as stream:
                stream.write(data)
        except BaseException:
            target.unlink(missing_ok=True)
            raise
        return str(target)

    def close(self) -> None:
        folder, self._dir = self._dir, None
        if folder is not None:
            folder.cleanup()


def listed_downloads(transfers: Transfers) -> list[DownloadItem]:
    """Snapshot the task's downloads as bounded wire items."""
    rows = transfers.status().downloads[:MAX_DOWNLOADS]
    return [
        DownloadItem(
            id=row.id,
            name=(row.file.name if row.file is not None else row.name) or "download",
            state=row.state,
            received=row.received,
            total=row.total,
        )
        for row in rows
    ]


def _read_regular_file(target: Path) -> bytes | None:
    try:
        fd = os.open(target, os.O_RDONLY | NOFOLLOW | NONBLOCK)
    except OSError:
        return None
    try:
        with os.fdopen(fd, "rb") as stream:
            info = os.fstat(stream.fileno())
            if not stat.S_ISREG(info.st_mode) or info.st_size > MAX_FILE_BYTES:
                return None
            raw = stream.read(MAX_FILE_BYTES + 1)
            return raw if len(raw) <= MAX_FILE_BYTES else None
    except OSError:
        return None


def read_completed_download(transfers: Transfers, download_id: str) -> tuple[str, bytes] | None:
    """Safely read bytes of one completed download directly inside `transfers.downloads`, capped at
    `MAX_FILE_BYTES`; None when missing, incomplete, symlinked, or too large."""
    rows = transfers.status().downloads
    match = next((row for row in rows if row.id == download_id), None)
    if match is None or match.state != "completed" or match.file is None:
        return None
    name = Path(match.file.name).name
    if not name or name in (".", "..") or name != match.file.name:
        return None
    target = transfers.downloads / name
    try:
        target.relative_to(transfers.downloads)
    except ValueError:
        return None
    raw = _read_regular_file(target)
    return (name, raw) if raw is not None else None
