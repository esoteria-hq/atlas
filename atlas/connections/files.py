"""Files the rep has, in any connection: finding them (Drive, or OneDrive and SharePoint), a file's
text (or its bytes, for a tool to read with scanned pages looked at), and its bytes as it would be
attached (Docs, Sheets and Slides as PDF), or an email's attachment, and saving a file Atlas made
into the rep's drive. Tools read them; file sources (`file_sources`) pin and fetch them for a
card."""

import asyncio
from dataclasses import dataclass

from atlas.connections import mail
from atlas.connections.clients import Files, needed
from atlas.connections.reach import Reach
from atlas.integrations import file_text, google_drive
from atlas.integrations.errors import ProviderError
from atlas.integrations.file_types import FileItem


@dataclass(frozen=True)
class FileContent:
    name: str
    mime_type: str
    content: bytes


class Unreadable(Exception):
    """Atlas can't read this file as text; the message says which and why."""


async def search(
    reach: Reach, *, words: str | None, name: str | None, kind: str | None, limit: int
) -> list[FileItem]:
    """Files matching the words, name and kind, newest first. Raises ProviderError."""
    return await _files(reach).search(reach, words=words, name=name, kind=kind, limit=limit)


async def item(reach: Reach, file_id: str) -> FileItem:
    return await _files(reach).item(reach, file_id)


async def only_the_rep_sees(reach: Reach, file_id: str) -> bool:
    """Whether nobody but the rep can see the file, as Drive or OneDrive says now (a OneDrive
    item's permissions, inherited ones included, all the owner's). False when it can't say."""
    return await _files(reach).only_the_rep_sees(reach, file_id)


async def read_text(
    reach: Reach, file_id: str, *, sheet: str | None = None
) -> tuple[FileItem, str]:
    """The file and its words: Docs and Slides exported, Sheets as CSV per sheet (`sheet`: one),
    other files converted. Raises ProviderError and Unreadable."""
    found, read = await words_or_bytes(reach, file_id, sheet=sheet)
    if isinstance(read, str):
        return found, read
    return found, await asyncio.to_thread(as_text, found.name, found.mime_type, read)


async def words_or_bytes(
    reach: Reach, file_id: str, *, sheet: str | None = None
) -> tuple[FileItem, str | bytes]:
    """The file, and its words where its provider gives them (Docs and Slides exported, Sheets
    as CSV per sheet, `sheet`: one), else its bytes for the common reader. Raises ProviderError
    and Unreadable."""
    found = await _files(reach).readable(reach, file_id)
    try:
        native = await _files(reach).native_text(reach, found, sheet=sheet)
    except ValueError as error:
        raise Unreadable(str(error)) from error
    if native is not None:
        return found, native
    if found.native or found.mime_type == "folder":
        raise Unreadable(f"Atlas can't read {found.name} as text.")
    return found, await _download(reach, found.file_id)


def as_text(name: str, mime_type: str, content: bytes) -> str:
    """A file's bytes as words. Raises Unreadable."""
    kind = file_text.readable(mime_type, name)
    if kind is None:
        raise Unreadable(f"Atlas can't read {name} ({mime_type}) as text.")
    try:
        return file_text.text_of(content, kind)
    except ValueError as error:
        raise Unreadable(str(error)) from error


async def drive_file(reach: Reach, file_id: str) -> FileContent:
    """A file's bytes as it would be attached: Docs, Sheets and Slides as PDF. Raises
    ProviderError."""
    found = await item(reach, file_id)
    if found.mime_type in (google_drive.FOLDER, "folder"):
        raise ProviderError("not_found", f"{found.name} is a folder, not a file.")
    pdf = await _files(reach).native_pdf(reach, found)
    if pdf is not None:
        return FileContent(f"{found.name}.pdf", "application/pdf", pdf)
    return FileContent(found.name, found.mime_type, await _download(reach, found.file_id))


async def email_attachment(reach: Reach, message_id: str, attachment_id: str) -> FileContent:
    """An attachment of one of the account's emails. Raises ProviderError."""
    info = await mail.attachment_info(reach, message_id, attachment_id)
    content = await mail.attachment(reach, message_id, attachment_id)
    return FileContent(info.name, info.mime_type, content)


async def email_attachment_named(
    reach: Reach, thread_id: str, name: str, *, message_id: str | None = None
) -> FileContent:
    """Resolve one exact name in a fresh, scoped thread; refuse absence and ambiguity."""
    thread = await mail.read_thread(reach, thread_id)
    matches = [
        (message.message_id, attachment)
        for message in thread.messages
        if message_id is None or message.message_id == message_id
        for attachment in message.attachments
        if attachment.name == name
    ]
    if not matches:
        raise ProviderError(
            "not_found", "No attachment with that exact name in this message/thread."
        )
    if len(matches) != 1:
        raise ProviderError(
            "not_found", "There is more than one matching attachment; choose its message."
        )
    current_message, found = matches[0]
    content = await mail.attachment(reach, current_message, found.attachment_id)
    return FileContent(found.name, found.mime_type, content)


async def save(reach: Reach, name: str, mime_type: str, content: bytes) -> str:
    """A file Atlas made, put in the rep's Drive or OneDrive as a new file; its link. Raises
    ProviderError."""
    return await _files(reach).save(reach, name, mime_type, content)


async def _download(reach: Reach, file_id: str) -> bytes:
    return await _files(reach).download(reach, file_id)


def _files(reach: Reach) -> Files:
    return needed(reach.clients.files, reach)
