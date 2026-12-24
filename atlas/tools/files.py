"""Connected-file reading for every Atlas run, through the common supported-file reader (a PDF's
scanned pages read by looking at them, `file_words`)."""

import asyncio
import hashlib
import json
from collections.abc import AsyncIterator
from dataclasses import dataclass
from pathlib import PurePosixPath
from typing import Any, Literal

import httpx
from pydantic import BaseModel, Field

from atlas.connections import file_sources, microsoft, slack_files
from atlas.connections.drive_placing import NotPlaced, place_noted, unplaced
from atlas.connections.files import (
    FileContent,
    Unreadable,
    email_attachment,
    email_attachment_named,
    save,
    search,
    sheet_titles,
    words_or_bytes,
)
from atlas.connections.files import (
    item as remote_item,
)
from atlas.connections.reach import NO_SLACK, NotConnected, Reach, not_allowed
from atlas.integrations import deepgram, file_text, google, google_drive, onedrive
from atlas.integrations.errors import ProviderError, may_have_done
from atlas.integrations.file_types import FileItem
from atlas.integrations.slack_files import FileLink, SlackFile, slack_file
from atlas.source_refs import record_source
from atlas.store import drive_files, message_files, published_files
from atlas.store.connections import PROVIDER_NAMES
from atlas.store.published_files import PublishedFile
from atlas.tools.action_cards import ActionCard, Line
from atlas.tools.arguments import count, text
from atlas.tools.call_targets import FIRST_UNLESS_NAMED
from atlas.tools.cloud_computer_asks import STOPPED, Stopped
from atlas.tools.connected import acting, reach_from, reachable_from, selected_connection
from atlas.tools.drive_follow_ups import REMOVED, described, edited_in_place, removed_matching
from atlas.tools.file_shape import file_bytes, named, said
from atlas.tools.file_words import PAGES, FileWords, file_words
from atlas.tools.mac_files import worded
from atlas.tools.registry import (
    Account,
    Effects,
    JsonObject,
    ToolContext,
    register,
    schema_from_model,
    tool_error,
)
from atlas.tools.saved import kept

_NO_FILES = (
    "No files are connected. Ask the user to connect Google or Microsoft on the Connectors page."
)
_TEXT_CHARS = 30_000
_DEFAULT_RESULTS, _MAX_RESULTS = 10, 25
_TYPES = {
    google_drive.GOOGLE_DOC: "Google Doc",
    google_drive.GOOGLE_SHEET: "Google Sheet",
    google_drive.GOOGLE_SLIDES: "Google Slides",
    google_drive.FOLDER: "Folder",
    file_text.PDF: "PDF",
    file_text.DOCX: "Word",
    file_text.XLSX: "Excel",
    file_text.XLS: "Excel",
    file_text.PPTX: "PowerPoint",
}


class _Refused(Exception):
    """The file can't be found or read as asked; the message tells the model why."""


async def connected_files_search(args: JsonObject, context: ToolContext) -> str:
    try:
        reaches = _drives(context, text(args, "account"))
    except _Refused as refused:
        return tool_error(str(refused))
    wanted = (text(args, "words"), text(args, "name"), text(args, "type"))
    limit = count(args, "max_results", _DEFAULT_RESULTS, at_most=_MAX_RESULTS)
    searched = await asyncio.gather(*(_search(reach, wanted, limit) for reach in reaches))
    found = [
        (reach, item) for reach, items in searched if not isinstance(items, str) for item in items
    ]
    found.sort(key=lambda pair: pair[1].modified, reverse=True)
    result: dict[str, Any] = {
        "files": [_listed(reach, item) for reach, item in found[:limit]],
        "message": search_found_message(len(found[:limit]), filtered=any(wanted))
        + _only_atlas_files(reaches),
    }
    removed = await _removed(context, searched, wanted, limit)
    if removed:
        result["removed"] = removed
        result["message"] += REMOVED
    problems = [f"{reach.account}: {items}" for reach, items in searched if isinstance(items, str)]
    if problems:
        result["problems"] = problems
    return json.dumps(result, ensure_ascii=False)


async def _removed(
    context: ToolContext,
    searched: list[tuple[Reach, list[FileItem] | str]],
    wanted: tuple[str | None, str | None, str | None],
    limit: int,
) -> list[JsonObject]:
    listed = {item.file_id for _, items in searched if not isinstance(items, str) for item in items}
    found = await asyncio.gather(
        *(
            removed_matching(context, reach, wanted[1] or wanted[0], wanted[2], listed)
            for reach, items in searched
            if not isinstance(items, str) and len(items) < limit
        )
    )
    return [gone for each in found for gone in each]


async def connected_file_read(args: JsonObject, context: ToolContext) -> str:
    file_id = text(args, "file_id")
    posted = slack_file(file_id) if file_id else None
    try:
        tabs: list[str] = []
        if posted is not None:
            where, name, mime_type, read = await _read_slack(posted, args, context)
        else:
            reach, name, mime_type, read, tabs = await _read(args, context)
            where = {"account": reach.account}
        words = await _words(name, mime_type, read, args, context)
    except (_Refused, slack_files.NotPosted) as refused:
        return tool_error(str(refused))
    except (NotConnected, ProviderError, Unreadable) as error:
        return tool_error(str(error))
    except httpx.HTTPError:
        return tool_error("The files service didn't answer. Try again in a moment.")
    which = file_id or text(args, "attachment_id") or ""
    shown = kept(context, f"{name} {which}", words.text, _TEXT_CHARS)
    message = f"Read {name}.{words.said}"
    if tabs:
        requested = text(args, "sheet") or ""
        other = [tab for tab in tabs if tab.casefold() != requested.casefold()]
        if other:
            message += (
                f" This workbook also has other sheets: {', '.join(other)}"
                " (pass sheet=<name> or omit sheet to read them)."
            )
    if len(words.text) > _TEXT_CHARS:
        message += " It is long, so its start and end are here"
        message += "." if posted else "; for a sheet, read one with sheet."
    result: JsonObject = {
        "name": name,
        "type": _TYPES.get(mime_type, mime_type),
        "text": shown.text,
    }
    if tabs:
        result["sheets"] = tabs
    if words.outline:
        result["outline"] = words.outline
    return json.dumps({**where, **result, **shown.saved, "message": message}, ensure_ascii=False)


async def _audio_chunks(data: bytes) -> AsyncIterator[bytes]:
    for offset in range(0, len(data), message_files.CHUNK_BYTES):
        yield data[offset : offset + message_files.CHUNK_BYTES]


def _audio_clock(seconds: float) -> str:
    whole = int(seconds)
    return f"{whole // 3600}:{(whole % 3600) // 60:02}:{whole % 60:02}"


async def _words(
    name: str, mime_type: str, read: str | bytes, args: JsonObject, context: ToolContext
) -> FileWords:
    if isinstance(read, str):
        return FileWords(read)
    file_kind = message_files.kind_of(name, mime_type)
    if mime_type.startswith("audio/") or (file_kind is not None and file_kind.word == "Audio"):
        if context.services.transcriber is None:
            raise Unreadable(f"Atlas can't listen to audio here, so it can't read {name}.")
        audio_type = mime_type if mime_type.startswith("audio/") else "audio/mpeg"
        try:
            heard = await context.services.transcriber.transcribe(
                _audio_chunks(read), audio_type, about=name
            )
        except (deepgram.TranscriberUnavailable, deepgram.ListenFailed) as failed:
            raise Unreadable(str(failed)) from failed
        lines = [
            f"{turn.speaker} ({_audio_clock(turn.at_sec)}): {turn.text}" for turn in heard.turns
        ]
        return FileWords("\n".join(lines) or "No words were heard on this recording.")
    kind = file_text.readable(mime_type, name)
    if kind is None:
        raise Unreadable(f"Atlas can't read {name} ({mime_type}) as text.")
    try:
        return await file_words(
            read, kind, context, pages=text(args, "pages"), tool="ReadConnectedFile"
        )
    except ValueError as error:
        raise Unreadable(str(error)) from error


async def _read_slack(
    posted: FileLink, args: JsonObject, context: ToolContext
) -> tuple[JsonObject, str, str, bytes]:
    connected = reachable_from(context, "slack")
    if not connected:
        raise _Refused(NO_SLACK)
    reach, found = await slack_files.posted(connected, posted, text(args, "workspace"))
    content = await slack_files.readable_content(reach, found)
    record_source(
        connection_id=reach.connection.id,
        provider=reach.connection.provider,
        account=reach.account,
        resource=found.file_id,
    )
    return _posted_in(reach, found), found.name, found.mime_type, content


def _posted_in(reach: Reach, found: SlackFile) -> JsonObject:
    return {"workspace": reach.connection.workspace_name, "link": found.link}


async def _read(
    args: JsonObject, context: ToolContext
) -> tuple[Reach, str, str, str | bytes, list[str]]:
    file_id, message_id = text(args, "file_id"), text(args, "message_id")
    attachment_id = text(args, "attachment_id")
    attachment_name = text(args, "attachment_name")
    thread_id = text(args, "thread_id")
    reach = reach_from(context, text(args, "account"), "mail" if file_id is None else "files")
    if (
        file_id is None
        and not (attachment_name and thread_id)
        and (message_id is None or attachment_id is None)
    ):
        raise _Refused(
            "Give file_id (from SearchConnectedFiles), or message_id and attachment_id (from"
            " ReadEmailThread)."
        )
    if file_id is None:
        if not reach.allows("mail"):
            raise _Refused(not_allowed([reach], "mail"))
        found = (
            await email_attachment_named(reach, thread_id, attachment_name, message_id=message_id)
            if thread_id and attachment_name
            else await email_attachment(reach, message_id or "", attachment_id or "")
        )
        record_source(
            connection_id=reach.connection.id,
            provider=reach.connection.provider,
            account=reach.account,
            resource=thread_id or f"{message_id}:{attachment_id}",
        )
        return reach, found.name, found.mime_type, found.content, []
    if not reach.allows("files"):
        raise _Refused(not_allowed([reach], "files"))
    sheet = text(args, "sheet")
    item, read = await words_or_bytes(reach, file_id, sheet=sheet)
    tabs = await sheet_titles(reach, item) if sheet is not None else []
    record_source(
        connection_id=reach.connection.id,
        provider=reach.connection.provider,
        account=reach.account,
        resource=item.file_id or file_id,
    )
    return reach, item.name, item.mime_type, read, tabs


def _drives(context: ToolContext, account: str | None) -> list[Reach]:
    try:
        reaches = (
            [reach_from(context, account, "files")] if account else reachable_from(context, "files")
        )
    except NotConnected as error:
        raise _Refused(str(error)) from error
    if not reaches:
        raise _Refused(_NO_FILES)
    allowed = [reach for reach in acting(context, reaches) if reach.allows("files")]
    if not allowed:
        raise _Refused(not_allowed(reaches, "files"))
    return allowed


async def _search(
    reach: Reach, wanted: tuple[str | None, str | None, str | None], limit: int
) -> tuple[Reach, list[FileItem] | str]:
    words, name, kind = wanted
    try:
        return reach, await search(reach, words=words, name=name, kind=kind, limit=limit)
    except ProviderError as error:
        return reach, str(error)
    except httpx.HTTPError:
        return reach, f"{PROVIDER_NAMES[reach.connection.provider]} didn't answer."


@dataclass(frozen=True)
class _FileVersionConflict:
    file_id: str
    name: str
    expected: str
    current: str


def _target_file_id(context: ToolContext, args: JsonObject, given: JsonObject) -> str | None:
    if (explicit := text(args, "file_id")) is not None:
        return explicit
    published_id = str(given.get("published_id") or "")
    published = published_files.find(context.database, published_id) if published_id else None
    if published is None:
        return None
    if (placed := drive_files.find(context.database, published.id)) is not None:
        return placed.file_id
    for earlier in published_files.earlier_versions(context.database, published):
        if (found := drive_files.find(context.database, earlier.id)) is not None:
            return found.file_id
    return None


async def _check_file_version(
    reach: Reach, file_id: str, expected: str
) -> tuple[FileItem, _FileVersionConflict | None]:
    remote = await remote_item(reach, file_id)
    candidates = [v for v in (remote.version, remote.server_version, remote.modified) if v]
    remote_etag = ""
    if reach.connection.provider == "microsoft" and expected not in candidates:
        try:
            remote_etag = await microsoft.etag(reach, file_id)
        except (ProviderError, httpx.HTTPError):
            remote_etag = ""
        if remote_etag:
            candidates.append(remote_etag)
    if expected in candidates:
        return remote, None
    current = _reported_version(remote, expected, remote_etag)
    conflict = _FileVersionConflict(
        file_id=remote.file_id or file_id,
        name=remote.name or file_id,
        expected=expected,
        current=current,
    )
    return remote, conflict


def _reported_version(remote: FileItem, expected: str, remote_etag: str) -> str:
    if expected.isdigit() and remote.server_version:
        return remote.server_version
    if remote_etag and expected.startswith('"{'):
        return remote_etag
    return remote.version or remote.server_version or remote.modified or "unknown"


def _version_conflict_error(conflict: _FileVersionConflict) -> str:
    return tool_error(
        f"Version conflict on {conflict.name} ({conflict.file_id}): expected file version"
        f" {conflict.expected!r}, but the remote file is now at {conflict.current!r}. Re-read"
        " the latest remote file before uploading so teammates' edits are not overwritten.",
        conflict="file_version_mismatch",
        file_id=conflict.file_id,
        expected_file_version=conflict.expected,
        current_file_version=conflict.current,
    )


_GOOGLE_WORKSPACE_MIMES = frozenset(
    {google_drive.GOOGLE_DOC, google_drive.GOOGLE_SHEET, google_drive.GOOGLE_SLIDES}
)
_WORKSPACE_REPLACE_REFUSAL = (
    "Can't replace raw content on a Google Doc, Sheet, or Slides file with UploadFile."
    " Edit it in place with RunGoogleMethod using the Docs, Sheets, or Slides tools instead."
)


def _workspace_replace_error(reach: Reach, remote: FileItem) -> str | None:
    if reach.connection.provider == "google" and remote.mime_type in _GOOGLE_WORKSPACE_MIMES:
        return tool_error(_WORKSPACE_REPLACE_REFUSAL)
    return None


async def _guard_file_version(
    context: ToolContext, reach: Reach, given: JsonObject, args: JsonObject
) -> tuple[FileItem | None, str | None]:
    expected = text(args, "expected_file_version")
    if expected is None:
        explicit = text(args, "file_id")
        if reach.connection.provider == "google" and explicit is not None:
            remote = await remote_item(reach, explicit)
            if (refused := _workspace_replace_error(reach, remote)) is not None:
                return None, refused
        return None, None
    target_id = _target_file_id(context, args, given)
    if target_id is None:
        return (
            None,
            tool_error(
                "expected_file_version requires file_id (or a published file already linked to a"
                " drive file) to verify the remote version before uploading."
            ),
        )
    remote, conflict = await _check_file_version(reach, target_id, expected)
    if (refused := _workspace_replace_error(reach, remote)) is not None:
        return None, refused
    if conflict is not None:
        return None, _version_conflict_error(conflict)
    return remote, None


async def _replace_onedrive_checked(
    reach: Reach, remote: FileItem, name: str, content: bytes, expected: str
) -> str:
    match_tag = expected if expected != remote.modified else remote.version
    try:
        replaced = await microsoft.replace_unchanged(reach, remote.file_id, content, match_tag)
    except ProviderError as error:
        if error.status == onedrive.CHANGED:
            return _version_conflict_error(
                _FileVersionConflict(remote.file_id, remote.name or name, expected, "changed")
            )
        raise
    result = {
        "account": reach.account,
        "name": name,
        "file_id": replaced.file_id,
        "file_version": replaced.version,
        "link": replaced.link,
        "message": f"Updated {name} in OneDrive ({reach.account}).",
    }
    return json.dumps(result, ensure_ascii=False)


async def _upload_resolved(
    context: ToolContext,
    reach: Reach,
    args: JsonObject,
    found: FileContent,
    matched_remote: FileItem | None,
) -> str:
    given = _saved_from(args) or {}
    name = text(args, "name") or found.name
    expected = text(args, "expected_file_version")
    if (
        matched_remote is not None
        and expected is not None
        and reach.connection.provider == "microsoft"
        and text(args, "file_id") is not None
    ):
        return await _replace_onedrive_checked(reach, matched_remote, name, found.content, expected)
    if (placing := _drive_file_of(context, given, name, reach)) is not None:
        return await _placed(context, reach, placing, found.content)
    link = await save(reach, name, _saved_as(name, found), found.content)
    place = "Google Drive" if reach.connection.provider == "google" else "OneDrive"
    result = {
        "account": reach.account,
        "name": name,
        "link": link,
        "message": f"Uploaded {name} to {place} ({reach.account}).",
    }
    return json.dumps(result, ensure_ascii=False)


async def prepare_save(args: JsonObject, context: ToolContext) -> JsonObject | str:
    """Pin the reachable account, the name and the source's digest for the upload's card."""
    given = _saved_from(args)
    if given is None:
        return tool_error(_NO_FILE)
    try:
        reach = _drives(context, text(args, "account"))[0]
        found = await file_bytes(given, context)
        _, conflict_error = await _guard_file_version(context, reach, given, args)
    except (_Refused, file_sources.Refused, ProviderError) as error:
        return tool_error(str(error))
    except Stopped:
        return tool_error(STOPPED)
    except httpx.HTTPError:
        return tool_error("The files service didn't answer. Try again in a moment.")
    if conflict_error is not None:
        return conflict_error
    return {
        **args,
        "name": text(args, "name") or found.name,
        "account": reach.account,
        "connection": reach.connection.id,
        "source_digest": hashlib.sha256(found.content).hexdigest(),
    }


async def connected_file_save(args: JsonObject, context: ToolContext) -> str:
    given = _saved_from(args)
    if given is None:
        return tool_error(_NO_FILE)
    try:
        reach = (
            selected_connection(context, "files", text(args, "connection"))
            if context.action.reviewed_card_id
            else _drives(context, text(args, "account"))[0]
        )
    except (_Refused, NotConnected) as refused:
        return tool_error(str(refused))
    return await _execute_file_save(context, reach, given, args)


async def _execute_file_save(
    context: ToolContext, reach: Reach, given: JsonObject, args: JsonObject
) -> str:
    uploading = False
    try:
        found = await file_bytes(given, context)
        if context.action.reviewed_card_id and hashlib.sha256(
            found.content
        ).hexdigest() != args.get("source_digest"):
            return tool_error("The file changed after review. Prepare a fresh upload card.")
        matched_remote, conflict_error = await _guard_file_version(context, reach, given, args)
        if conflict_error is not None:
            return conflict_error
        uploading = True
        return await _upload_resolved(context, reach, args, found, matched_remote)
    except file_sources.Refused as refused:
        return tool_error(str(refused))
    except Stopped:
        return tool_error(STOPPED)
    except ProviderError as error:
        return tool_error(str(error), uncertain=uploading and may_have_done(error))
    except httpx.HTTPError:
        return tool_error(
            f"{PROVIDER_NAMES[reach.connection.provider]} didn't answer."
            + (" Check the destination before trying the upload again." if uploading else ""),
            uncertain=uploading,
        )


def _drive_file_of(
    context: ToolContext, given: JsonObject, name: str, reach: Reach
) -> PublishedFile | None:
    published = published_files.find(context.database, str(given.get("published_id") or ""))
    if (
        published is None
        or published.name != name
        or not unplaced(reach, context.database, published)
    ):
        return None
    return published


async def _placed(
    context: ToolContext, reach: Reach, published: PublishedFile, content: bytes
) -> str:
    try:
        placed = await place_noted(reach, context.database, published, content)
    except NotPlaced as error:
        return tool_error(str(error))
    drive_file = placed.drive_file
    where = "at the top of" if placed.problem == "folder_shared" else "in the Atlas folder of"
    result = {
        "account": reach.account,
        "name": published.name,
        "link": drive_file.link,
        "drive_file": described(drive_file),
        "message": (
            f"Put {published.name} {where} {reach.account}'s {reach.product('files')}, as a file"
            f" the user opens in {drive_file.app}.{edited_in_place(drive_file)}"
        ),
    }
    return json.dumps(result, ensure_ascii=False)


_NO_FILE = f"from is required: the file to put in the drive. {file_sources.ONE_FILE}"


def _saved_as(name: str, found: FileContent) -> str:
    if PurePosixPath(name).suffix.lower() == PurePosixPath(found.name).suffix.lower():
        return found.mime_type
    return file_sources.guessed(name)


def _saved_from(args: JsonObject) -> JsonObject | None:
    return named(args.get("from")) or named(args.get("path"))


def _listed(reach: Reach, item: FileItem) -> JsonObject:
    return {
        "account": reach.account,
        "file_id": item.file_id,
        "name": item.name,
        "type": _TYPES.get(item.mime_type, item.mime_type),
        "modified": item.modified,
        "owner": item.owner,
        "link": item.link,
    }


def _only_atlas_files(reaches: list[Reach]) -> str:
    """What Drive leaves out of a search of a Google account that holds only `drive.file`."""
    if not any(
        reach.connection.provider == "google" and not google.all_of_drive(reach.connection.scopes)
        for reach in reaches
    ):
        return ""
    return (
        " In Google Drive, Atlas finds only the files it made; it reads any other Google Doc,"
        " Sheet or Slides file by its file or spreadsheet ID or link (pass the ID or link"
        " directly to ReadConnectedFile or RunGoogleMethod)."
    )


def search_found_message(count: int, *, filtered: bool = False) -> str:
    if count == 0:
        if not filtered:
            return "Found no files."
        return (
            "Found no files. One empty search does not mean the file is missing: try a shorter "
            "single keyword, drop the type filter, call SearchConnectedFiles with no filters to "
            "list recent files, or open a known file ID or link directly with ReadConnectedFile."
        )
    return "Found 1 file." if count == 1 else f"Found {count} files."


class SearchConnectedFilesParams(BaseModel):
    words: str | None = Field(default=None, description="Words anywhere in the file.")
    name: str | None = Field(
        default=None,
        description=(
            "Words in the file's name. Drive matches them only from the start of a word"
            " of the name: 'Pipeline' finds 'Q4 Pipeline' but not 'Q4Pipeline'; for a"
            " part inside a word, also try it as words."
        ),
    )
    type: Literal["document", "folder", "pdf", "presentation", "spreadsheet"] | None = Field(
        default=None,
        description="Documents, spreadsheets and presentations include Office files.",
    )
    account: str | None = Field(default=None, description="Only this account's files.")
    max_results: int | None = Field(default=None, description=f"1-{_MAX_RESULTS}, default 10.")


class ReadConnectedFileParams(BaseModel):
    account: str | None = Field(default=None, description="The account the file is in.")
    file_id: str | None = Field(
        default=None,
        description=(
            "A Drive or OneDrive file's id, a Google Docs, Sheets or Slides link, or a"
            " Slack file's id or link."
        ),
    )
    message_id: str | None = Field(
        default=None,
        description="The email's id from ReadEmailThread, to read one of its attachments.",
    )
    attachment_id: str | None = Field(
        default=None,
        description="An email attachment's id from ReadEmailThread; with message_id.",
    )
    attachment_name: str | None = Field(
        default=None,
        description="Exact attachment filename from ReadEmailThread; requires thread_id.",
    )
    thread_id: str | None = Field(
        default=None,
        description="Known thread holding the exact named attachment.",
    )
    sheet: str | None = Field(default=None, description="Read only this sheet of a Google Sheet.")
    pages: str | None = Field(default=None, description=str(PAGES["description"]))
    workspace: str | None = Field(
        default=None,
        description=(
            "For a Slack file: the workspace it was posted in, when several are connected."
        ),
    )


class UploadFileParams(BaseModel):
    source: dict[str, Any] = Field(alias="from", description=f"The file. {file_sources.ONE_FILE}")
    name: str | None = Field(default=None, description="Its name in the drive; default its own.")
    account: str | None = Field(default=None, description="The drive's account.")
    file_id: str | None = Field(
        default=None,
        description=(
            "Existing Drive or OneDrive file id to check against expected_file_version before"
            " uploading."
        ),
    )
    expected_file_version: str | None = Field(
        default=None,
        description=(
            "Expected remote file version, eTag/cTag, or revision id of the target file; refuses"
            " the upload with a version conflict if the remote file changed."
        ),
    )


_SEARCH_SCHEMA: JsonObject = schema_from_model(
    "Find files in the user's OneDrive, SharePoint and Google Drive, every connected account,"
    " newest first: by words in them, words in their name, and type. In Google Drive, Atlas"
    " may see only the files it made (the results say when); for a Google Doc, Sheet or"
    " Slides file the user means that isn't found, ask for its link and read that. Returns"
    " each file's account, file_id, name, type, when it changed, owner and link. To read one,"
    " call ReadConnectedFile with its account and file_id. Not for files on the user's Mac"
    " (SearchComputerFiles) or on the cloud computer (SearchFiles).",
    SearchConnectedFilesParams,
)

_READ_SCHEMA: JsonObject = schema_from_model(
    "Read a file as plain text: a Drive or OneDrive file (Docs, Slides, PDF, Word,"
    " PowerPoint, text, data, web pages, code; Sheets and Excel as CSV per sheet; a notebook"
    " as its cells; an email file as its header, words and attachments' names; a PDF's"
    " scanned pages read by looking at them) by file_id; any Google Doc, Sheet or Slides file"
    " by its link or id (in Google Drive, Atlas may see only the files it made);"
    " an email attachment by message_id and"
    " attachment_id from ReadEmailThread. For a long or failed attachment id, use the "
    "exact attachment_name and thread_id from that thread, with message_id to disambiguate; "
    "the engine resolves its current id. Never retry unchanged metadata failures. Or read "
    "a file posted in Slack by the file_id (F…)"
    " or link SearchSlack or ReadSlackConversation gave. Returns the file's name, type and"
    " text; long files are cut to their start and end, saved whole for Read. Not for a file"
    " the user sent in this chat (ReadMessageFile) or one on the cloud computer (Read).",
    ReadConnectedFileParams,
)

_SAVE_SCHEMA: JsonObject = schema_from_model(
    "Put a file into the user's Google Drive or OneDrive when they ask, as a new file, and give"
    f" its link: {file_sources.REACHABLE}, a file brought over from the user's Mac included."
    " The first connected drive unless account names one. Before uploading personal or travel"
    " files, confirm whether to use a personal or company Drive account unless the user already"
    " named one. Never delete or trash an original file as part of an edit: edit it in place or"
    " edit a copy. Do not use UploadFile to replace raw content on a Google Doc, Sheet, or"
    " Slides deck: edit it in place with RunGoogleMethod (Docs, Sheets, or Slides tools)."
    " Returns the new file's name, account and link. Not for sharing a file Atlas made with"
    " people (ShareFile) or saving to the user's Mac (CopyFromCloudComputer).",
    UploadFileParams,
)
_SAVE_SCHEMA["parameters"]["properties"]["from"] = {
    **file_sources.SHAPE,
    "description": f"The file. {file_sources.ONE_FILE}",
}

register(
    "SearchConnectedFiles",
    _SEARCH_SCHEMA,
    connected_files_search,
    in_toolset=lambda _toolset: worded(_SEARCH_SCHEMA),
    needs=Account("files"),
    namespace="apps",
    step=("search", "your drive"),
    status="reading",
    row=("Search the Atlas folder", "reads"),
)
register(
    "UploadFile",
    _SAVE_SCHEMA,
    connected_file_save,
    in_toolset=lambda _toolset: worded(_SAVE_SCHEMA),
    needs=Account("files"),
    card=ActionCard(
        "Drive",
        "Save {name|the file} to your drive",
        "Save",
        (
            Line("File", "from", shown=said),
            Line("File", "path"),
            Line("Named", "name"),
            Line("Drive", "account"),
            Line("Target file", "file_id"),
        ),
        ("connection", "source_digest", "expected_file_version"),
    ),
    namespace="apps",
    step=("save", "a file to your drive"),
    effects=Effects(scope_checked=True, review="card", auto_review="when its card runs", acts=True),
    row=("Save files", "changes"),
    target=FIRST_UNLESS_NAMED,
    hands_on=("from",),
)
register(
    "ReadConnectedFile",
    _READ_SCHEMA,
    connected_file_read,
    needs=Account("files"),
    namespace="apps",
    step=("read", "a file from your drive"),
    status="reading",
    row=("Read files in the Atlas folder", "reads"),
)
