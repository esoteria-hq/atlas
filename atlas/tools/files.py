"""Connected-file reading for every Atlas run, through the common supported-file reader (a PDF's
scanned pages read by looking at them, `file_words`). Drive, OneDrive, email attachments and Slack
files; long results are saved whole for the session's Read and SearchFiles tools, with
their start and end shown immediately. A search also names the Drive files Atlas made that match
but the rep removed from their drive, each with the last version Atlas has, looked for only where
the search answered in full (`drive_follow_ups.removed_matching`). And, in chat, any file in the
file shape put into the user's Drive or OneDrive (`UploadFile`), its account and its
bytes' digest pinned: a published spreadsheet, document or deck not yet a Drive file becomes one,
placed as the publish step places it (`drive_placing.place`), as the save card the publish step
brings for Atlas's own work does."""

import asyncio
import hashlib
import json
from pathlib import PurePosixPath
from typing import Any

import httpx

from atlas.connections import file_sources, slack_files
from atlas.connections.drive_placing import NotPlaced, place_noted, unplaced
from atlas.connections.files import (
    FileContent,
    Unreadable,
    email_attachment,
    email_attachment_named,
    save,
    search,
    words_or_bytes,
)
from atlas.connections.reach import NO_SLACK, NotConnected, Reach, not_allowed
from atlas.integrations import file_text, google, google_drive
from atlas.integrations.errors import ProviderError, may_have_done
from atlas.integrations.file_types import FileItem
from atlas.integrations.slack_files import FileLink, SlackFile, slack_file
from atlas.store import published_files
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
from atlas.tools.registry import Account, Effects, JsonObject, ToolContext, register, tool_error
from atlas.tools.saved import kept

_NO_FILES = (
    "No files are connected. Ask the user to connect Google or Microsoft on the Connectors page."
)
# How much of a file's text is sent to the model; a longer one is saved whole.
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
        "message": _found(len(found[:limit])) + _only_atlas_files(reaches),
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
    """The Drive files Atlas made that match but the search didn't find because the rep removed
    them (`removed_matching`), every account's looked for at once: only in an account whose search
    answered in full, as one that failed or filled its page (`limit`) may just not have reached
    them."""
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
        if posted is not None:
            where, name, mime_type, read = await _read_slack(posted, args, context)
        else:
            reach, name, mime_type, read = await _read(args, context)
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
    if len(words.text) > _TEXT_CHARS:
        message += " It is long, so its start and end are here"
        message += "." if posted else "; for a sheet, read one with sheet."
    result = {"name": name, "type": _TYPES.get(mime_type, mime_type), "text": shown.text}
    return json.dumps({**where, **result, **shown.saved, "message": message}, ensure_ascii=False)


async def _words(
    name: str, mime_type: str, read: str | bytes, args: JsonObject, context: ToolContext
) -> FileWords:
    """A file's words: its provider's own, or its bytes read by the common reader, a PDF's
    `pages` as asked. Raises Unreadable."""
    if isinstance(read, str):
        return FileWords(read)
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
    """Where the Slack file is (its workspace and link), its name and type, and its bytes: from
    the workspace `workspace` or its link names, else the first that has it. Raises _Refused,
    slack_files.NotPosted, NotConnected, ProviderError and Unreadable."""
    connected = reachable_from(context, "slack")
    if not connected:
        raise _Refused(NO_SLACK)
    reach, found = await slack_files.posted(connected, posted, text(args, "workspace"))
    content = await slack_files.readable_content(reach, found)
    return _posted_in(reach, found), found.name, found.mime_type, content


def _posted_in(reach: Reach, found: SlackFile) -> JsonObject:
    return {"workspace": reach.connection.workspace_name, "link": found.link}


async def _read(args: JsonObject, context: ToolContext) -> tuple[Reach, str, str, str | bytes]:
    """The reach, the file's name and type, and its words where its provider gives them, else
    its bytes. Raises _Refused, NotConnected, ProviderError and Unreadable."""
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
        return reach, found.name, found.mime_type, found.content
    if not reach.allows("files"):
        raise _Refused(not_allowed([reach], "files"))
    item, read = await words_or_bytes(reach, file_id, sheet=text(args, "sheet"))
    return reach, item.name, item.mime_type, read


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


async def prepare_save(args: JsonObject, context: ToolContext) -> JsonObject | str:
    """Pin the reachable account, the name and the source's digest for the upload's card."""
    given = _saved_from(args)
    if given is None:
        return tool_error(_NO_FILE)
    try:
        reach = _drives(context, text(args, "account"))[0]
        found = await file_bytes(given, context)
    except (_Refused, file_sources.Refused) as error:
        return tool_error(str(error))
    except Stopped:
        return tool_error(STOPPED)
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
            if context.reviewed_card_id
            else _drives(context, text(args, "account"))[0]
        )
    except (_Refused, NotConnected) as refused:
        return tool_error(str(refused))
    uploading = False
    try:
        found = await file_bytes(given, context)
        if context.reviewed_card_id and hashlib.sha256(found.content).hexdigest() != args.get(
            "source_digest"
        ):
            return tool_error("The file changed after review. Prepare a fresh upload card.")
        name = text(args, "name") or found.name
        uploading = True
        if (placing := _drive_file_of(context, given, name, reach)) is not None:
            return await _placed(context, reach, placing, found.content)
        link = await save(reach, name, _saved_as(name, found), found.content)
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
    place = "Google Drive" if reach.connection.provider == "google" else "OneDrive"
    result = {
        "account": reach.account,
        "name": name,
        "link": link,
        "message": f"Uploaded {name} to {place} ({reach.account}).",
    }
    return json.dumps(result, ensure_ascii=False)


def _drive_file_of(
    context: ToolContext, given: JsonObject, name: str, reach: Reach
) -> PublishedFile | None:
    """The published spreadsheet, document or deck saved under its own name that becomes a Drive
    file in this drive rather than a copy, as the publish step would have placed it: one that
    isn't a Drive file yet."""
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
    """The media type a file goes into the drive as: its own, unless the rep named it with
    another ending."""
    if PurePosixPath(name).suffix.lower() == PurePosixPath(found.name).suffix.lower():
        return found.mime_type
    return file_sources.guessed(name)


def _saved_from(args: JsonObject) -> JsonObject | None:
    """The file to upload: `from`, or `path` as cards and calls made before the file shape
    named a cloud computer file."""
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
        " Sheet or Slides file by the link the user gives."
    )


def _found(count: int) -> str:
    if count == 0:
        return "Found no files."
    return "Found 1 file." if count == 1 else f"Found {count} files."


_SEARCH_SCHEMA: JsonObject = {
    "description": (
        "Find files in the user's OneDrive, SharePoint and Google Drive, every connected account,"
        " newest first: by words in them, words in their name, and type. In Google Drive, Atlas"
        " may see only the files it made (the results say when); for a Google Doc, Sheet or"
        " Slides file the user means that isn't found, ask for its link and read that. Returns"
        " each file's account, file_id, name, type, when it changed, owner and link. To read one,"
        " call ReadConnectedFile with its account and file_id. Not for files on the user's Mac"
        " (SearchComputerFiles) or on the cloud computer (SearchFiles)."
    ),
    "parameters": {
        "type": "object",
        "properties": {
            "words": {"type": "string", "description": "Words anywhere in the file."},
            "name": {
                "type": "string",
                "description": (
                    "Words in the file's name. Drive matches them only from the start of a word"
                    " of the name: 'Pipeline' finds 'Q4 Pipeline' but not 'Q4Pipeline'; for a"
                    " part inside a word, also try it as words."
                ),
            },
            "type": {
                "type": "string",
                "enum": sorted(google_drive.KINDS),
                "description": "Documents, spreadsheets and presentations include Office files.",
            },
            "account": {"type": "string", "description": "Only this account's files."},
            "max_results": {"type": "integer", "description": f"1-{_MAX_RESULTS}, default 10."},
        },
    },
}

_READ_SCHEMA: JsonObject = {
    "description": (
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
        " the user sent in this chat (ReadMessageFile) or one on the cloud computer (Read)."
    ),
    "parameters": {
        "type": "object",
        "properties": {
            "account": {"type": "string", "description": "The account the file is in."},
            "file_id": {
                "type": "string",
                "description": (
                    "A Drive or OneDrive file's id, a Google Docs, Sheets or Slides link, or a"
                    " Slack file's id or link."
                ),
            },
            "message_id": {
                "type": "string",
                "description": "The email's id from ReadEmailThread, to read one of its"
                " attachments.",
            },
            "attachment_id": {
                "type": "string",
                "description": "An email attachment's id from ReadEmailThread; with message_id.",
            },
            "attachment_name": {
                "type": "string",
                "description": (
                    "Exact attachment filename from ReadEmailThread; requires thread_id."
                ),
            },
            "thread_id": {
                "type": "string",
                "description": "Known thread holding the exact named attachment.",
            },
            "sheet": {"type": "string", "description": "Read only this sheet of a Google Sheet."},
            "pages": PAGES,
            "workspace": {
                "type": "string",
                "description": "For a Slack file: the workspace it was posted in, when several"
                " are connected.",
            },
        },
    },
}

_SAVE_SCHEMA: JsonObject = {
    "description": (
        "Put a file into the user's Google Drive or OneDrive when they ask, as a new file, and give"
        f" its link: {file_sources.REACHABLE}, a file brought over from the user's Mac included."
        " The first connected drive unless account names one. Returns the new file's name,"
        " account and link. Not for sharing a file Atlas made with people (ShareFile) or saving"
        " to the user's Mac (CopyFromCloudComputer)."
    ),
    "parameters": {
        "type": "object",
        "properties": {
            "from": {**file_sources.SHAPE, "description": f"The file. {file_sources.ONE_FILE}"},
            "name": {"type": "string", "description": "Its name in the drive; default its own."},
            "account": {"type": "string", "description": "The drive's account."},
        },
        "required": ["from"],
    },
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
        ),
        ("connection", "source_digest"),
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
