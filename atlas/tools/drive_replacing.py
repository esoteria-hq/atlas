"""Replacing a OneDrive Word or PowerPoint Drive file's content with a follow-up change: Graph can't
edit those files piecemeal, so `WriteDocument` starts from the file as it is now (its eTag read
first, then its content) and its new file, once its checks passed and it is published, replaces the
same item's content only while that eTag still holds, so the file keeps its id, link and sharing
and OneDrive keeps the old version; a replacement that doesn't happen removes the new file again,
so the result never names a change the drive doesn't have. Only for a Drive file Atlas made that
only the rep sees, at the rep's request: any other replacement is refused, and a clash with the
rep's own edit replaces nothing
(docs/adr/2026-10-21-office-files-live-in-the-reps-drive.md)."""

import dataclasses
from dataclasses import dataclass

import httpx

from atlas.connections import files, microsoft
from atlas.connections.drive_reading import Unread, drive_reach, office_now
from atlas.document_models import Verification
from atlas.integrations import onedrive
from atlas.integrations.errors import ProviderError
from atlas.store import drive_files, published_files
from atlas.store.drive_files import DriveFile
from atlas.store.published_files import PublishedFile
from atlas.tools import drive_files as placing
from atlas.tools.connected import using
from atlas.tools.registry import JsonObject, ToolContext


@dataclass(frozen=True)
class Current:
    """The Drive file `placed` of the published file `published` as it is now: its content, and
    the eTag read before it."""

    published: PublishedFile
    placed: DriveFile
    content: bytes
    etag: str


class Unreplaced(ValueError):
    """The Drive file's content wasn't replaced; the message says why, for the model."""


async def current_version(
    context: ToolContext, published: PublishedFile, placed: DriveFile
) -> Current | str:
    """The OneDrive Word or PowerPoint Drive file `placed` as a follow-up starts from it, once
    `before_edit` found it still in the drive, or why Atlas won't replace it: the rep didn't ask
    for this work, or someone else sees the file, or the drive couldn't be read."""
    task, reach = context.task, drive_reach(using(context), placed)
    named = f"the {placed.app} file in {placed.account}'s OneDrive"
    if reach is None:
        return f"{placed.account} isn't connected for files, so {named} wasn't changed."
    if task is None or not placing.asked(context, task):
        return (
            f"In this work Atlas doesn't replace {named} without the user's yes: nothing was"
            " changed. Tell the user the change you would make."
        )
    if not await files.only_the_rep_sees(reach, placed.file_id):
        return (
            f"{published.name} is shared with others in OneDrive, so Atlas doesn't replace its"
            " content for everyone who sees it: nothing was changed. The user can make the change"
            " in the file, or ask for a separate copy under a new name."
        )
    try:
        etag = await microsoft.etag(reach, placed.file_id)
        now = await office_now(using(context), published, placed, there=True)
    except (ProviderError, httpx.HTTPError, Unread) as error:
        return f"Atlas couldn't read {named} to change it: {error} Nothing was changed."
    return Current(published, placed, now.content, etag)


async def replace_published(
    context: ToolContext,
    current: Current,
    file: PublishedFile,
    checks: Verification,
    content: bytes,
) -> JsonObject:
    """What `WriteDocument`'s result says of `current`'s Drive file once `file`, the follow-up
    made from it, is published: the Drive file's content replaced by `content` while its eTag is
    still the one read, and then `file`'s Drive file too; left as it was when one of `checks`
    failed, `file` staying a chat file. Raises Unreplaced, `file` removed again: the rep changed
    the Drive file since (nothing replaced; read it again), or OneDrive refused."""
    placed = current.placed
    if placing.unfinished_checks(checks):
        return {
            "drive_message": (
                f"One of its checks failed, so Atlas didn't replace the content of the {placed.app}"
                f" file in {placed.account}'s OneDrive: that file was not changed, and this"
                " version stays a chat file. Say so once."
            )
        }
    try:
        replaced = await _replaced(context, current, content)
    except Unreplaced:
        published_files.delete(context.database, file.id)
        raise
    drive_files.record(context.database, file.id, replaced)
    said = placing.named(replaced)
    said["drive_message"] += (
        " This change replaced that same file's content, so its link and sharing stay and"
        " OneDrive keeps the earlier version in its history."
    )
    return said


async def _replaced(context: ToolContext, current: Current, content: bytes) -> DriveFile:
    """`current`'s Drive file, its content now `content`, while its eTag is still the one read:
    found in the drive just now, so not removed. Raises Unreplaced."""
    placed = current.placed
    reach = drive_reach(using(context), placed)
    if reach is None:
        raise Unreplaced(f"{placed.account} isn't connected for files: nothing was changed.")
    try:
        item = await microsoft.replace_unchanged(reach, placed.file_id, content, current.etag)
    except ProviderError as error:
        if error.status == onedrive.CHANGED:
            raise Unreplaced(
                f"The {placed.app} file changed in OneDrive while Atlas edited it (the user may be"
                " editing it), so nothing was replaced. Run WriteDocument again: it starts from"
                " the file as it is now."
            ) from error
        raise Unreplaced(f"OneDrive refused the change: {error} Nothing was changed.") from error
    except httpx.HTTPError as error:
        raise Unreplaced(
            f"OneDrive didn't answer while Atlas replaced the {placed.app} file's content: check"
            " the file before trying again."
        ) from error
    return dataclasses.replace(
        placed,
        link=item.link or placed.link,
        placed_at=reach.now(),
        removed_at=None,
        version=item.version,
    )
