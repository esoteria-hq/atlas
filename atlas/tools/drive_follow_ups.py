"""Follow-up changes to a Drive file Atlas made, in the same chat or a later one: the tool results
name the Drive file's id so the change edits that same file; a Google Sheet, Doc or Slides file is
edited through the Google editing (`RunGoogleMethod`), and an Excel workbook in OneDrive through
Graph's workbook ranges (`RunMicrosoftMethod`), without a card only while only the user sees it, so
`WriteDocument` from its published file points there rather than making a second file; a OneDrive
Word or PowerPoint file, which Graph can't edit piecemeal, by `WriteDocument` under its own name,
replacing its content (`drive_replacing`); a Drive
file the rep trashed or deleted is never restored or looked for, and the change goes into a new
Drive file made from the last version Atlas has (.scratch/drive-files/spec.md, "Follow-up
changes")."""

import asyncio
import json
import re
from dataclasses import dataclass
from pathlib import PurePosixPath
from typing import cast

from atlas.connections import files
from atlas.connections.drive_placing import office_kind
from atlas.connections.drive_reading import Unread, present
from atlas.connections.reach import Reach
from atlas.store import drive_files, published_files
from atlas.store.drive_files import DriveFile
from atlas.store.made_files import was_made
from atlas.store.published_files import PublishedFile
from atlas.tools.connected import using
from atlas.tools.registry import JsonObject, ToolContext


def described(placed: DriveFile) -> JsonObject:
    """The Drive file as a tool result names it: provider, account, app, link and its id."""
    return {
        "provider": placed.provider,
        "account": placed.account,
        "app": placed.app,
        "link": placed.link,
        "file_id": placed.file_id,
    }


def edited_in_place(placed: DriveFile) -> str:
    """The sentence a tool result adds about how a later change to `placed` is made."""
    if placed.provider == "google":
        return (
            f" A later change to it is made in that file (file_id {placed.file_id}) with"
            " RunGoogleMethod, so the user's own edits stay."
        )
    if placed.kind == "excel":
        return (
            " A later change to it is made in that workbook with RunMicrosoftMethod's workbook"
            f" methods ({_named(placed)}), so the user's own edits stay."
        )
    return (
        " A later change to it is made with WriteDocument from this published file under the same"
        " name: Atlas starts from the file as it is now and replaces that same file's content, so"
        " the user's own edits, its link and its sharing stay."
    )


@dataclass(frozen=True)
class Looked:
    """A Drive file this tool call already looked for in the drive, so isn't looked for again:
    `removed` when the rep removed it."""

    placed: DriveFile
    removed: bool


@dataclass(frozen=True)
class Before:
    """What a `WriteDocument` from a published file may do: `refused` (why not, for the model),
    or go ahead, `gone` the Drive file the rep removed, so the edit becomes a new one, or
    `replacing` the OneDrive Word or PowerPoint Drive file of `published`, whose content the edit
    replaces (`drive_replacing`); `looked` the Drive file it looked for."""

    refused: str | None = None
    gone: DriveFile | None = None
    replacing: DriveFile | None = None
    published: PublishedFile | None = None
    looked: Looked | None = None


async def before_edit(context: ToolContext, source: object, name: str | None) -> Before:
    """Whether `WriteDocument` from `source`, making `name`, may make its new file: refused for a
    published file whose Google Drive file or OneDrive Excel workbook is still in the rep's drive,
    which is edited in place unless this work made it (a new version within the same work replaces
    it), or which can't be reached to tell; with `gone` the Drive file of one the rep removed; with
    `replacing` a OneDrive Word or PowerPoint Drive file kept under its name."""
    file = _published(context, source)
    placed = drive_files.find(context.database, file.id) if file else None
    if file is None or placed is None:
        return Before()
    replaces = placed.kind in ("word", "powerpoint") and name == file.name
    try:
        await present(using(context), placed)
    except Unread as unread:
        if unread.state == "removed":
            return Before(gone=placed, looked=Looked(placed, removed=True))
        if replaces or _in_place(context, file, placed):
            return Before(
                refused=(
                    f"Atlas couldn't reach the {placed.app} file in {_where(placed)}"
                    f" ({_named(placed)}) to change it: {unread} Nothing was changed."
                )
            )
        return Before(looked=Looked(placed, removed=False))
    if replaces:
        return Before(replacing=placed, published=file)
    if not _in_place(context, file, placed):
        return Before(looked=Looked(placed, removed=False))
    tool = (
        "RunGoogleMethod"
        if placed.provider == "google"
        else "RunMicrosoftMethod's workbook methods"
    )
    return Before(
        refused=(
            f"{file.name} is the user's {placed.app} file in {_where(placed)}"
            f" ({_named(placed)}), which they may have changed since Atlas made it. Make this"
            f" change in that file with {tool}, reading it first, so their edits stay:"
            " WriteDocument would make a second, separate file."
        )
    )


def _where(placed: DriveFile) -> str:
    return f"{placed.account}'s {'Google Drive' if placed.provider == 'google' else 'OneDrive'}"


def _named(placed: DriveFile) -> str:
    """The Drive file's id as the API editing it names it."""
    if placed.provider == "google":
        return f"file_id {placed.file_id}"
    drive_id, _, item_id = placed.file_id.partition("/")
    return f"drive-id {drive_id}, driveItem-id {item_id}"


async def gone_before_call(context: ToolContext, reach: Reach, file_id: str) -> str | None:
    """Why an API edit of `file_id` in `reach`'s drive isn't made: it is a Drive file Atlas made
    that the rep removed from their drive. None for any other file, or one Atlas can't check now
    (the edit itself then says what's wrong)."""
    provider = reach.connection.provider
    if provider not in ("google", "microsoft"):
        return None
    found = drive_files.newest_of(context.database, provider, reach.account, file_id)
    if found is None:
        return None
    published_id, placed = found
    try:
        await present(using(context), placed)
    except Unread as unread:
        if unread.state != "removed":
            return None
        return (
            f"The {placed.app} file was removed from the user's drive (trashed or deleted), so"
            " nothing was changed, and Atlas never restores it or looks for a copy. Make the"
            f" change with WriteDocument from published_id {published_id}, the last version Atlas"
            " has, which puts a new file in the drive, and tell the user the original is gone."
        )
    return None


def made_by_atlas(context: ToolContext, reach: Reach, file_id: str) -> bool:
    """Whether Atlas made `file_id` in `reach`'s drive: through the provider's API
    (`made_files`) or as a published file's Drive file (`drive_files`)."""
    if was_made(context.database, reach.connection.id, file_id):
        return True
    provider = reach.connection.provider
    if provider not in ("google", "microsoft"):
        return False
    return drive_files.newest_of(context.database, provider, reach.account, file_id) is not None


async def edited_at_once(context: ToolContext, reach: Reach, file_id: str) -> bool:
    """Whether a requested API edit of the OneDrive file `file_id` runs without a card: a Drive
    file Atlas made that only the rep sees now. Any other OneDrive file keeps its card."""
    made = drive_files.newest_of(context.database, "microsoft", reach.account, file_id)
    return made is not None and await files.only_the_rep_sees(reach, file_id)


async def still_there(
    context: ToolContext, placed: DriveFile | None, looked: Looked | None = None
) -> DriveFile | None:
    """`placed`, the Drive file a new version would go into, unless the rep removed it from their
    drive: the new version then becomes a new Drive file, the removed one left as it is. One this
    tool call already `looked` for isn't looked for again."""
    if placed is None:
        return None
    if looked is not None and _same(looked.placed, placed):
        return None if looked.removed else placed
    try:
        await present(using(context), placed)
    except Unread as unread:
        return None if unread.state == "removed" else placed
    return placed


# How many of Atlas's Drive files that a search didn't find one search looks for in the drive.
_MOST_LOOKED_FOR = 3
# What a search's message says of the Drive files under `removed`.
REMOVED = (
    " Atlas made the files under removed, but the user removed them from their drive: Atlas never"
    " restores one or looks for a copy. To change one, WriteDocument from its published_id (the"
    " last version Atlas has) puts a new file in the drive; tell the user the original is gone."
)


async def removed_matching(
    context: ToolContext, reach: Reach, named: str | None, kind: str | None, listed: set[str]
) -> list[JsonObject]:
    """The Drive files Atlas made in `reach`'s drive whose name `named` matches as Drive matches a
    name (from the start of a word), of `kind` when given, that the search didn't find (not in
    `listed`) because the rep removed them: each with the last version Atlas has, its
    `published_id`. Only a few are looked for in the drive, all at once."""
    provider = reach.connection.provider
    if not named or provider not in ("google", "microsoft"):
        return []
    words = re.compile(rf"(?<![a-z0-9]){re.escape(named.lower())}")
    looked_for = [
        (published_id, stem, placed)
        for published_id, name, placed in drive_files.made_in(
            context.database, provider, reach.account
        )
        if placed.file_id not in listed
        and words.search((stem := PurePosixPath(name).stem).lower())
        and kind in (None, office_kind(name))
    ][:_MOST_LOOKED_FOR]
    gone = await asyncio.gather(*(_removed(context, placed) for _, _, placed in looked_for))
    return [
        {"account": placed.account, "name": stem, "app": placed.app, "published_id": published_id}
        for (published_id, stem, placed), removed in zip(looked_for, gone, strict=True)
        if removed
    ]


async def _removed(context: ToolContext, placed: DriveFile) -> bool:
    """Whether Atlas finds `placed` removed from the rep's drive (not when it can't tell)."""
    try:
        await present(using(context), placed)
    except Unread as unread:
        return unread.state == "removed"
    return False


def said_gone(result: str, gone: DriveFile | None) -> str:
    """The `WriteDocument` result, saying, once it made its new file, that the Drive file `gone`
    was removed from the rep's drive."""
    if gone is None:
        return result
    found: JsonObject = json.loads(result)
    if "file" not in found:
        return result
    found["drive_gone"] = (
        f"The {gone.app} file Atlas made before was removed from the user's drive, so this change"
        " is a new file made from the last version Atlas has: tell the user the original is gone."
        " Atlas never restores it from the trash or looks for a copy."
    )
    return json.dumps(found)


def _same(one: DriveFile, other: DriveFile) -> bool:
    return (one.provider, one.account) == (other.provider, other.account) and (
        one.file_id == other.file_id
    )


def _published(context: ToolContext, source: object) -> PublishedFile | None:
    if not isinstance(source, dict):
        return None
    named = cast(JsonObject, source)
    found = named.get("published_id") or named.get("id")
    return published_files.find(context.database, found) if isinstance(found, str) else None


def _in_place(context: ToolContext, file: PublishedFile, placed: DriveFile) -> bool:
    """Whether a change to the Drive file `placed` is made in it rather than by `WriteDocument`:
    a Google file or an Excel workbook this work didn't make."""
    task = context.task
    in_place = placed.provider == "google" or placed.kind == "excel"
    return in_place and (task is None or file.task_id != task.id)
