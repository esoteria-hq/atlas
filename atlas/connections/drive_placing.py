"""Placing a Drive file: a published spreadsheet, document or deck put in the Atlas folder of the
rep's drive as the provider's own kind of file (a Google Sheet, Doc or Slides file; in OneDrive the
Excel, Word or PowerPoint file itself), the folder made the first time and found by its id after
(by one placement at a time, so files placed at once share it),
or a new version of a file already placed put into that same Drive file, while only the rep sees
it and only in one call the drive refuses once the file changed, so the user's own edit is never
written over (else into a Drive file of its own: always in Google Drive, which has no such call);
then read back, so what a conversion lost is
named. The drive is the first connected one that lets Atlas save there, unless
the request names one; an Atlas folder the rep shared sends the file to the top of the drive, where
only the rep sees it, and placing never shares anything; a file that can't be placed says why as
its Drive problem
(docs/adr/2026-10-21-office-files-live-in-the-reps-drive.md)."""

import asyncio
import fcntl
import os
import sqlite3
from dataclasses import dataclass
from pathlib import PurePosixPath
from typing import Literal, cast

import httpx

from atlas import config, paths
from atlas.connections import files
from atlas.connections.clients import ChangedSince, OfficeFile, OfficeKind, Replacing, needed
from atlas.connections.reach import Reach, described, named_by, not_allowed, nothing_does
from atlas.integrations import file_text
from atlas.integrations.errors import ProviderError
from atlas.integrations.file_types import FileItem
from atlas.integrations.office_outline import comparable, lost, outline
from atlas.store import drive_files
from atlas.store.drive_files import DriveFile, DriveFileKind, DriveProblem, DriveProvider
from atlas.store.published_files import PublishedFile

# The Office files that become Drive files, by ending: their kind and type.
# The Drive kind of an Office file kept as it is.
_AS_OFFICE: dict[OfficeKind, DriveFileKind] = {
    "spreadsheet": "excel",
    "document": "word",
    "presentation": "powerpoint",
}
_OFFICE: dict[str, tuple[OfficeKind, str]] = {
    ".xlsx": ("spreadsheet", file_text.XLSX),
    ".xls": ("spreadsheet", file_text.XLS),
    ".docx": ("document", file_text.DOCX),
    ".doc": ("document", "application/msword"),
    ".pptx": ("presentation", file_text.PPTX),
    ".ppt": ("presentation", "application/vnd.ms-powerpoint"),
}
_MB = 1024 * 1024
# The folder id a Drive file placed at the top of the drive is recorded with.
TOP = ""
# How often a placement waiting for another to find or make the Atlas folder looks again.
_LOCK_LOOK_SECONDS = 0.05


class NotPlaced(Exception):
    """The file couldn't be placed: `problem` says why, `str(error)` in words for the model,
    `connector` is the provider of a connection that needs reconnecting, and `changed` the Drive
    file a new version would have gone into, which someone changed since Atlas wrote it."""

    def __init__(
        self,
        problem: DriveProblem,
        message: str,
        *,
        connector: str = "",
        changed: DriveFile | None = None,
    ) -> None:
        super().__init__(message)
        self.problem: DriveProblem = problem
        self.connector = connector
        self.changed = changed


@dataclass(frozen=True)
class Left:
    """The Drive file of an earlier version, left as it was so a new version became a Drive file
    of its own: others see it now (`shared`), or the drive has no replace it refuses once the file
    changed (`unguarded`), so a user's edit made while Atlas saved could be written over."""

    drive_file: DriveFile
    why: Literal["shared", "unguarded"]


@dataclass(frozen=True)
class Placed:
    """A Drive file placed, what the provider's conversion lost, each a sentence for the rep,
    `folder_shared` when the Atlas folder was shared, so it went to the top of the drive, and
    `left` the Drive file of an earlier version left as it was."""

    drive_file: DriveFile
    lost: tuple[str, ...] = ()
    problem: DriveProblem | None = None
    left: Left | None = None


def office_kind(name: str) -> OfficeKind | None:
    """The kind of Office file `name` is, when one of its kind becomes a Drive file."""
    found = _OFFICE.get(PurePosixPath(name).suffix.lower())
    return found[0] if found else None


def chosen(
    reaches: list[Reach], named: str | None, version_of: DriveFile | None
) -> tuple[Reach, DriveFile | None]:
    """Of the user's connections in the order connected, the drive a Drive file goes to, and the
    Drive file it is a new version of when that is in the same drive: the drive of `version_of`,
    else the first that lets Atlas save files there; with `named` (an account, or its drive as the
    user calls it: "OneDrive"), only that one. Raises NotPlaced (`not_connected`)."""
    drives = [reach for reach in reaches if reach.clients.drive_files is not None]
    if named is not None:
        found = [reach for reach in drives if _names_the_drive(reach, named)]
        if not found:
            connected = f" Connected: {described(drives)}." if drives else ""
            raise NotPlaced("not_connected", f"{named} isn't connected.{connected}")
        drives = found
    if not drives:
        raise NotPlaced("not_connected", nothing_does("files"))
    allowed = [reach for reach in drives if reach.allows("files")]
    if not allowed:
        raise NotPlaced("not_connected", not_allowed(drives, "files"))
    for reach in allowed:
        if version_of is not None and (reach.connection.provider, reach.account) == (
            version_of.provider,
            version_of.account,
        ):
            return reach, version_of
    return allowed[0], None


def _names_the_drive(reach: Reach, named: str) -> bool:
    """Whether the user's `named` is this connection: its account (as `reach.named_by` has it), its
    provider, or its drive ("OneDrive", "Google Drive")."""
    product, provider = reach.product("files"), reach.connection.provider
    return named_by(reach, named, provider, product, f"{provider} {product}")


async def place(
    reach: Reach,
    database: sqlite3.Connection,
    file: PublishedFile,
    content: bytes,
    *,
    version_of: DriveFile | None = None,
    pages: int = 0,
    native: bool = False,
) -> Placed:
    """`content`, the published `file`, as a Drive file in `reach`'s drive, recorded with it: a new
    file in the Atlas folder (at the top of the drive when the rep shared that folder:
    `folder_shared`), or, given `version_of` (the Drive file of a file it is a new version of),
    that same Drive file's new content: a new file instead when others see that one now
    (`left`), as it is when the drive can't refuse a replace once the file changed. Placing never
    shares the file. What came out of a
    conversion is compared with what Atlas made (its `pages`, when they were counted), never tried
    again. Raises NotPlaced: a file bigger than the drive takes (`too_big`), a connection that
    needs reconnecting, a drive that refused it or didn't answer, a `version_of` someone changed
    since Atlas wrote it (`changed`); ValueError for a file of no kind
    that becomes a Drive file."""
    found = _OFFICE.get(PurePosixPath(file.name).suffix.lower())
    if found is None:
        raise ValueError(f"{file.name} isn't a spreadsheet, document or deck.")
    office = OfficeFile(file.name, found[0], found[1], content, native=native)
    client = needed(reach.clients.drive_files, reach)
    most = client.most_bytes(office.office)
    if len(content) > most:
        raise NotPlaced(
            "too_big",
            f"{file.name} is too big for {reach.product('files')}, which takes a {office.office}"
            f" of up to {most // _MB} MB.",
        )
    try:
        return await _placed(reach, database, file, office, version_of, pages)
    except ProviderError as error:
        raise _not_placed(reach, file, error) from error
    except httpx.HTTPError as error:
        raise NotPlaced(
            "refused",
            f"{reach.product('files')} didn't answer while Atlas put {file.name} there: check"
            " it isn't there before putting it there again.",
        ) from error


def unplaced(reach: Reach, database: sqlite3.Connection, file: PublishedFile) -> bool:
    """Whether saving the published `file` to `reach`'s drive places it as a Drive file rather
    than a copy: a spreadsheet, document or deck that isn't a Drive file yet, in a drive that holds
    Drive files (one whose placing failed, saved once the rep reconnected)."""
    return (
        office_kind(file.name) is not None
        and reach.clients.drive_files is not None
        and drive_files.find(database, file.id) is None
    )


async def place_noted(
    reach: Reach, database: sqlite3.Connection, file: PublishedFile, content: bytes
) -> Placed:
    """`place` of a file saved to the drive, a failure kept as its Drive problem. Raises
    NotPlaced."""
    try:
        return await place(reach, database, file, content)
    except NotPlaced as error:
        drive_files.note_problem(database, file.id, error.problem, reach.now())
        raise


async def _placed(
    reach: Reach,
    database: sqlite3.Connection,
    file: PublishedFile,
    office: OfficeFile,
    version_of: DriveFile | None,
    pages: int,
) -> Placed:
    client = needed(reach.clients.drive_files, reach)
    provider = cast(DriveProvider, reach.connection.provider)
    problem: DriveProblem | None = None
    left, replacing = None, client.replacing
    if version_of is not None and not await files.only_the_rep_sees(reach, version_of.file_id):
        # Its new content would be seen by everyone the rep shared it with since.
        version_of, left = None, Left(version_of, "shared")
    elif version_of is not None and replacing is None:
        version_of, left = None, Left(version_of, "unguarded")
    if version_of is not None and replacing is not None:
        item, folder = await _into(reach, replacing, version_of, office), version_of.folder_id
    else:
        folder = await _atlas_folder(reach, database, provider)
        if not await client.private(reach, folder):
            # Placed in a folder the rep shared, the file would be seen by whoever shares it.
            folder, problem = TOP, "folder_shared"
        item = await client.place(reach, folder or None, office)
    placed = DriveFile(
        provider,
        reach.account,
        item.file_id,
        folder,
        # A Google Drive file is a Google Sheet, Doc or Slides file only when it was converted.
        client.kind(office.office)
        if office.native or provider != "google"
        else _AS_OFFICE[office.office],
        item.link,
        reach.now(),
        version=item.version,
    )
    drive_files.record(database, file.id, placed, problem=problem)
    lost = await _lost(reach, placed, office, pages) if office.native else ()
    return Placed(placed, lost, problem, left)


async def _atlas_folder(reach: Reach, database: sqlite3.Connection, provider: DriveProvider) -> str:
    """The id of the Atlas folder of `reach`'s account, found by the one recorded or made and
    recorded, by one placement at a time across the profile's processes (an OS lock on a file,
    let go however the process ends), so files placed at once share one folder."""
    client = needed(reach.clients.drive_files, reach)
    lock = paths.atlas_folder_lock(provider, reach.account)
    lock.parent.mkdir(mode=0o700, parents=True, exist_ok=True)
    descriptor = os.open(lock, os.O_CREAT | os.O_RDWR | os.O_NOFOLLOW, 0o600)
    try:
        while True:
            try:
                fcntl.flock(descriptor, fcntl.LOCK_EX | fcntl.LOCK_NB)
                break
            except BlockingIOError:
                await asyncio.sleep(_LOCK_LOOK_SECONDS)  # noqa: TID251 - waits on a file lock another process holds
        # Read once held: another placement may have just made it.
        recorded = drive_files.atlas_folder(database, provider, reach.account)
        folder = await client.atlas_folder(reach, recorded)
        if folder != recorded:
            drive_files.keep_atlas_folder(database, provider, reach.account, folder)
        return folder
    finally:
        os.close(descriptor)


async def _into(
    reach: Reach, replacing: Replacing, version_of: DriveFile, office: OfficeFile
) -> FileItem:
    """`office` as the new content of `version_of`, while it is what Atlas last wrote. Raises
    NotPlaced when someone changed it since: written over, their edit would be lost."""
    try:
        return await replacing.replace(reach, version_of.file_id, office, version_of.version)
    except ChangedSince as error:
        raise NotPlaced(
            "refused",
            f"the {version_of.app} file the earlier version went into changed in"
            f" {reach.account}'s {reach.product('files')} since Atlas wrote it (the user may be"
            " editing it), so Atlas didn't write over it.",
            changed=version_of,
        ) from error


def _not_placed(reach: Reach, file: PublishedFile, error: ProviderError) -> NotPlaced:
    if error.kind in ("needs_reconnect", "token_refused"):
        return NotPlaced("needs_reconnect", str(error), connector=reach.connection.provider)
    if error.status == 413:
        return NotPlaced("too_big", f"{file.name} is too big for {reach.product('files')}.")
    said = f" It said: {error.said}" if error.said else ""
    return NotPlaced("refused", f"{reach.product('files')} refused {file.name}: {error}{said}")


async def _lost(reach: Reach, placed: DriveFile, file: OfficeFile, pages: int) -> tuple[str, ...]:
    try:
        made = outline(file.content, config.file_reading_settings(), pages=pages)
    except ValueError:
        return ()
    if made is None or not comparable(file.office, made):
        return ()
    client = needed(reach.clients.drive_files, reach)
    try:
        converted = await client.converted(reach, placed.file_id, file.office)
    except (ProviderError, httpx.HTTPError, ValueError) as error:
        return (
            f"Atlas couldn't read the {placed.app} file back to check what came through: {error}",
        )
    return () if converted is None else tuple(lost(file.office, made, converted))
