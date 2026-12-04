"""Reading a Drive file as it is now, with the rep's own edits, for a published file's preview,
Download and an email's attachment, and finding it still there before a follow-up change: a
spreadsheet's sheets, its pages as a PDF, and the Office file itself (a Google Sheet, Doc or Slides
file exported as .xlsx, .docx or .pptx). A drive that can't be read (no connection to it, one that
needs reconnecting, an error) leaves the version Atlas made `stale`; a Drive file the rep trashed,
put in the recycle bin or deleted leaves it `removed`, which is recorded so the file card says so,
and cleared when the file is found there again. Nothing read here is kept
(.scratch/drive-files/spec.md, "Reading the current version")."""

import asyncio
import sqlite3
import subprocess
import tempfile
from collections.abc import Awaitable, Callable
from dataclasses import dataclass
from pathlib import Path, PurePosixPath
from typing import Literal

import httpx

from atlas.connections.clients import DriveFiles, Sheets
from atlas.connections.drive_placing import office_kind
from atlas.connections.reach import Reach, Using, reachable
from atlas.integrations import file_text
from atlas.integrations.errors import ProviderError
from atlas.store import drive_files, published_files
from atlas.store.drive_files import DriveFile
from atlas.store.published_files import PublishedFile

# How a published file with a Drive file was read: as the Drive file is now, or, as the version
# Atlas made, because the drive couldn't be read (`stale`) or the rep removed it (`removed`).
type DriveState = Literal["current", "stale", "removed"]

# The Office file each Google kind of Drive file is exported as, its ending and type.
_EXPORTED: dict[str, tuple[str, str]] = {
    "google_sheet": (".xlsx", file_text.XLSX),
    "google_doc": (".docx", file_text.DOCX),
    "google_slides": (".pptx", file_text.PPTX),
}


class Unread(Exception):
    """The Drive file couldn't be read now: `state` says whether the drive couldn't be reached
    (`stale`) or the rep removed it (`removed`)."""

    def __init__(self, state: Literal["stale", "removed"], why: str) -> None:
        super().__init__(why)
        self.state: Literal["stale", "removed"] = state


@dataclass(frozen=True)
class Version:
    """A published file as Download and an email take it: its name and type (a Google file's
    export's ending and type), its bytes, and how its Drive file was read; `state` None for a file
    with no Drive file, whose version Atlas made is the file."""

    name: str
    media_type: str
    content: bytes
    state: DriveState | None


async def office_file(using: Using, file: PublishedFile) -> Version:
    """The published `file` as Download and an email's attachment take it: its Drive file as the
    Office file it is now, else the version Atlas made, marked `stale` or `removed`. Raises
    ValueError or OSError when Atlas's version is needed and isn't kept."""
    placed = drive_files.find(using.database, file.id)
    if placed is not None:
        try:
            return await office_now(using, file, placed)
        except Unread as unread:
            state: DriveState | None = unread.state
    else:
        state = None
    content = published_files.whole(using.database, file)
    return Version(file.name, file.media_type, content, state)


async def office_now(
    using: Using, file: PublishedFile, placed: DriveFile, *, there: bool = False
) -> Version:
    """`placed`, the Drive file of `file`, as the Office file it is now (`there`: Atlas found it
    in the drive moments ago, so isn't asked again). Raises Unread."""
    office = office_kind(file.name)
    if office is None:
        raise Unread("stale", f"{file.name} isn't a spreadsheet, document or deck.")
    content = await read_now(
        using,
        placed,
        lambda c, r: (
            c.current(r, placed.file_id, office)
            if not _kept_office(placed)
            else c.original(r, placed.file_id)
        ),
        there=there,
    )
    name, media_type = file.name, file.media_type
    if placed.kind in _EXPORTED:
        ending, media_type = _EXPORTED[placed.kind]
        name = str(PurePosixPath(file.name).with_suffix(ending))
    return Version(name, media_type, content, "current")


async def pages_now(using: Using, placed: DriveFile) -> bytes:
    """The Drive file `placed` as it is now, as a PDF of its pages: an Office file kept as it is
    in Google Drive, which exports only its own kinds, converted here. Raises Unread."""
    if not _kept_office(placed):
        return await read_now(using, placed, lambda c, r: c.pages(r, placed.file_id))
    content = await read_now(using, placed, lambda c, r: c.original(r, placed.file_id))
    return await asyncio.to_thread(_as_pdf, content, placed.kind)


def _kept_office(placed: DriveFile) -> bool:
    """An Office file kept as it is in Google Drive (.scratch/files-and-documents/issues/23)."""
    return placed.provider == "google" and placed.kind not in _EXPORTED


def _as_pdf(content: bytes, kind: str) -> bytes:
    from atlas.integrations import document_office

    ending = {"excel": ".xlsx", "word": ".docx", "powerpoint": ".pptx"}.get(kind, ".docx")
    with tempfile.TemporaryDirectory(prefix="atlas-drive-") as folder:
        source = Path(folder) / ("file" + ending)
        source.write_bytes(content)
        try:
            office = file_text.office_program()
            return document_office.convert(source, "pdf", Path(folder), office=office).read_bytes()
        except (ValueError, OSError, subprocess.TimeoutExpired) as error:
            raise Unread("stale", f"Atlas couldn't draw its pages: {error}") from error


async def sheets_now(using: Using, file: PublishedFile, placed: DriveFile) -> Sheets:
    """The sheets of `placed`, the spreadsheet Drive file of `file`, as its cells show now: a
    workbook kept as it is in Google Drive read from its own bytes. Raises Unread."""
    if _kept_office(placed):
        content = await read_now(using, placed, lambda c, r: c.original(r, placed.file_id))
        return [
            (name, [["" if cell is None else str(cell) for cell in row] for row in rows])
            for name, rows in await asyncio.to_thread(file_text.workbook_sheets, content)
        ]
    return await read_now(using, placed, lambda c, r: c.sheets(r, placed.file_id, file.name))


async def present(using: Using, placed: DriveFile) -> None:
    """Find the Drive file `placed` still in its drive, wherever the rep moved it; finding it
    removed, or there again, is recorded. Raises Unread."""
    await read_now(using, placed, _nothing)


async def _nothing(client: DriveFiles, reach: Reach) -> None:
    return None


async def read_now[T](
    using: Using,
    placed: DriveFile,
    read: Callable[[DriveFiles, Reach], Awaitable[T]],
    *,
    there: bool = False,
) -> T:
    """`read` of the Drive file `placed` through its account's drive, once Atlas has found it
    still there (`there`: it already did, moments ago); finding it removed, or there again, is
    recorded. Raises Unread."""
    reach = drive_reach(using, placed)
    if reach is None or reach.clients.drive_files is None:
        raise Unread("stale", f"{placed.account} isn't connected for files.")
    client = reach.clients.drive_files
    try:
        if not there and not await client.live(reach, placed.file_id):
            _note_removed(using.database, placed, reach.now())
            raise Unread("removed", f"The {placed.app} file was removed from the rep's drive.")
        found = await read(client, reach)
    except (ProviderError, httpx.HTTPError, ValueError) as error:
        raise Unread("stale", str(error)) from error
    _note_removed(using.database, placed, None)
    return found


def drive_reach(using: Using, placed: DriveFile) -> Reach | None:
    """The connection whose drive holds `placed`, while it lets Atlas reach files there."""
    return next(
        (
            reach
            for reach in reachable(using, "files")
            if (reach.connection.provider, reach.account) == (placed.provider, placed.account)
            and reach.allows("files")
        ),
        None,
    )


def _note_removed(database: sqlite3.Connection, placed: DriveFile, at: float | None) -> None:
    if (placed.removed_at is None) != (at is None):
        drive_files.note_removed(database, placed, at)
