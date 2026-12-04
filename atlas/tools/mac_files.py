"""`SearchMacFiles` and `ListMacFolder`, and `Read` with a Mac's `machineId` (`read_on_mac`):
files anywhere on the user's Mac, found with its own Spotlight and read at the moment Atlas asks
(`atlas.devices`), never copied ahead of time
(docs/adr/2026-10-12-files-reach-the-whole-mac-at-the-reps-request.md); a PDF's scanned pages
and a picture are read by looking at them (`file_words`). Times come from the Mac in Unix seconds
and go to the model on the rep's clock."""

import json
import mimetypes
from datetime import UTC, datetime, tzinfo
from pathlib import PurePosixPath
from typing import Any

from atlas import config
from atlas.devices.devices import Answered
from atlas.integrations import file_text
from atlas.tools.arguments import BadMoment, count, flag, moment, text
from atlas.tools.file_words import file_words, is_picture, picture_words
from atlas.tools.line_pages import READ_LINES, first_line, in_lines, numbered, offset_of
from atlas.tools.mac_file_bytes import mac_file_bytes
from atlas.tools.mac_files_own import home_folders, out_of_own_reach, search_in
from atlas.tools.on_the_mac import ask_mac, on_mac
from atlas.tools.registry import (
    JsonObject,
    LookFailed,
    OnTheMac,
    ToolContext,
    register,
    tool_error,
)
from atlas.tools.untrusted import FROM_OTHERS

_CONNECTOR = "mac_files"
# Spotlight answers a search over a whole Mac in seconds; a walk where it can't help takes longer.
_WITHIN_S = 30
# The kinds the Mac names files by (the device line's MacFileKind).
_KINDS = ("folder", "pdf", "document", "spreadsheet", "presentation", "image", "text", "other")
_UNREAD = (
    "Atlas can't read the words of {name}: it reads PDF, Word, Excel, PowerPoint, CSV, text,"
    " Markdown, data, web page, code, notebook and email files, any other file of plain text, and"
    " looks at pictures."
)


async def mac_files_search(args: JsonObject, context: ToolContext) -> str:
    words, name = text(args, "words"), text(args, "name")
    if words is None and name is None:
        return tool_error(
            "Give words (found inside files and in their names) or name (words in a file's"
            " name), or both."
        )
    kind = text(args, "kind")
    if kind is not None and kind not in _KINDS:
        return tool_error(f"kind is one of {', '.join(_KINDS)}.")
    zone = config.rep_timezone() or UTC
    try:
        after, before = moment(args, "after", zone), moment(args, "before", zone)
    except BadMoment as error:
        return tool_error(str(error))
    where = await search_in(context, text(args, "folder"), text(args, "machineId"))
    if isinstance(where, str):
        return where
    limit = count(args, "max_results", 20, at_most=50)
    answers: list[Answered] = []
    for folder in where.folders:
        params = {
            "words": words,
            "name": name,
            "kind": kind,
            "folder": folder,
            "changed_after": after.timestamp() if after else None,
            "changed_before": before.timestamp() if before else None,
            "limit": limit,
        }
        answered = await ask_mac(
            context,
            _CONNECTOR,
            "files.search",
            params,
            within_s=_WITHIN_S,
            device_id=where.device_id,
            changes=False,
        )
        if isinstance(answered, str):
            return answered
        answers.append(answered)
    found = sorted(
        (each for answer in answers for each in answer.result["files"]),
        key=lambda each: each["changed"],
        reverse=True,
    )
    files = [_on_clock(each, zone) for each in found[:limit]]
    message = f"Found {_files(len(files))}." if files else "No files matched."
    if len(where.folders) > 1:
        message += f" Searched {', '.join(f for f in where.folders if f)}."
    if len(found) > limit or any(answer.result["more"] for answer in answers):
        message += " More files matched: narrow it with folder, kind, after or before."
    if any(answer.result["walked"] for answer in answers):
        message += (
            " Some places asked were searched by name only: words inside their files weren't"
            " looked at."
        )
    return _answer(answers[-1], {"files": files, "message": message})


async def mac_folder_list(args: JsonObject, context: ToolContext) -> str:
    path = text(args, "path")
    if path is None:
        return tool_error("path is required: a folder, such as ~/Desktop or /Volumes/T7.")
    if reach := home_folders(context, path, text(args, "machineId")):
        entries = [{"name": f.removeprefix("~/"), "folder": True} for f in reach.folders]
        return json.dumps(
            {
                "machineId": reach.device_id,
                "path": "~",
                "entries": entries,
                "message": (
                    "Work Atlas starts on its own reaches only these folders of ~, the ones the"
                    " user leaves on for Files."
                ),
            },
            ensure_ascii=False,
        )
    if refused := await out_of_own_reach(
        context, path, folder=True, device_id=text(args, "machineId")
    ):
        return refused
    params = {
        "path": path,
        "hidden": flag(args, "hidden"),
        "limit": count(args, "max_results", 100, at_most=200),
    }
    answered = await ask_mac(
        context,
        _CONNECTOR,
        "files.list",
        params,
        within_s=_WITHIN_S,
        device_id=text(args, "machineId"),
        changes=False,
    )
    if isinstance(answered, str):
        return answered
    zone = config.rep_timezone() or UTC
    entries = [_on_clock(entry, zone) for entry in answered.result["entries"]]
    message = f"{answered.result['path']} holds {len(entries)} entries."
    if more := answered.result["more"]:
        message += f" {more} more were left out: search in it with SearchMacFiles."
    return _answer(
        answered, {"path": answered.result["path"], "entries": entries, "message": message}
    )


async def read_on_mac(args: JsonObject, context: ToolContext) -> str:
    """`Read` with a Mac's `machineId`: a file's words on that Mac, its lines numbered and paged
    by `offset` and `limit` (a PDF's by `pages` too), or what a look at a picture sees. A file
    whose ending names no kind is read as plain text when it is, as the cloud computer's Read
    reads any (`file_text.plain_text`): a coding job's `transcript.jsonl`, which `dump` hands
    over, was refused (live run 2026-11-12-23-39-36-5395)."""
    path = text(args, "path")
    if path is None:
        return tool_error("path is required: a file's path from SearchMacFiles or a folder list.")
    name = PurePosixPath(path).name
    picture = is_picture(name)
    named_type = mimetypes.guess_type(name)[0]
    kind = file_text.readable(named_type or "application/octet-stream", name)
    if kind is None and not picture and named_type is not None:
        return tool_error(_UNREAD.format(name=name))
    if refused := await out_of_own_reach(
        context, path, folder=False, device_id=text(args, "machineId")
    ):
        return refused
    most_bytes = int(config.file_reading_settings().input_mb * 1024 * 1024)
    got = await mac_file_bytes(
        context, path, device_id=text(args, "machineId"), most_bytes=most_bytes
    )
    if isinstance(got, str):
        return got
    if kind is None and not picture:
        if not file_text.plain_text(got.content):
            return tool_error(_UNREAD.format(name=name))
        kind = file_text.TEXT
    zone = config.rep_timezone() or UTC
    head: JsonObject = {
        "mac": got.mac,
        "machineId": got.device_id,
        "path": got.path,
        "changed": _on_clock({"changed": got.changed}, zone)["changed"],
    }
    if picture or kind is None:
        try:
            seen = await picture_words(got.content, context, question=text(args, "question"))
        except LookFailed as failed:
            return tool_error(str(failed))
        result = {**head, "picture": seen, "untrusted": FROM_OTHERS}
        return json.dumps({**result, "message": f"Looked at {got.path}."}, ensure_ascii=False)
    try:
        read = await file_words(got.content, kind, context, pages=text(args, "pages"), tool="Read")
    except ValueError as error:
        return tool_error(f"Atlas couldn't read {got.path}: {error}")
    lines = in_lines(read.text)
    first = first_line(offset_of(args), len(lines))
    wanted = count(args, "limit", READ_LINES, at_most=READ_LINES)
    paged = numbered(got.path, first, lines[first - 1 : first - 1 + wanted], len(lines))
    if "error" in paged:
        return tool_error(str(paged["error"]))
    paged["message"] = f"{paged['message']}{read.said}"
    return json.dumps({**head, **paged, "untrusted": FROM_OTHERS}, ensure_ascii=False)


def _answer(answered: Answered, result: dict[str, Any]) -> str:
    return json.dumps({**on_mac(answered), **result}, ensure_ascii=False)


def _on_clock(found: JsonObject, zone: tzinfo) -> JsonObject:
    changed = datetime.fromtimestamp(found["changed"], UTC).astimezone(zone)
    return {**found, "changed": changed.isoformat()}


def _files(n: int) -> str:
    return "1 file" if n == 1 else f"{n} files"


_MACHINE: JsonObject = {
    "type": "string",
    "description": "The computer's machineId, from ListMachines or an earlier result, to stay on"
    " that computer; default the one the user used last.",
}

# What Read reads on the user's computer, for its description.
ON_THE_MAC = (
    "On the user's computer, Read reads the words of a PDF, Word, Excel (as CSV per sheet),"
    " PowerPoint, CSV, text, Markdown, data (JSON, YAML, XML), web page or code file, any other"
    " file of plain text (a coding job's transcript.jsonl among them), a notebook"
    " as its cells, or an email file (.eml, .msg) as its header, words and attachments' names,"
    " up to 50 MB (a PDF's scanned pages read by looking at them); on a Mac, one only in iCloud"
    " is downloaded first. Find files there with SearchMacFiles and ListMacFolder."
)

_SEARCH: JsonObject = {
    "description": (
        "Find files on the user's computer: anywhere on a Mac, with its Spotlight; on a PC or"
        " Linux, in the folders Atlas reads there (Desktop, Documents and Downloads, as switched"
        " on). By words inside them (and in their names) and/or words in their name. Returns them"
        " newest changed first, each with its path, size, when it changed, its kind and whether"
        " it is only in iCloud. Narrow with kind, folder (~/Desktop, ~/Work/Clients,"
        " /Volumes/T7; default everywhere it reaches) and after or before. Nothing found? Try"
        " other words: a synonym, the company's name, fewer words. PDFs have kind=pdf;"
        " kind=document includes Word and Pages but excludes PDF. When "
        "looking for a document whose format isn't known, omit kind and search its name first. "
        "A truncated search does not establish absence; narrow the filename or folder. "
        "Not for listing a folder (ListMacFolder) or Obsidian notes (SearchObsidian)."
    ),
    "parameters": {
        "type": "object",
        "properties": {
            "words": {"type": "string", "description": "Words inside the file or its name."},
            "name": {"type": "string", "description": "Words in the file's name."},
            "kind": {
                "type": "string",
                "enum": list(_KINDS),
                "description": (
                    "pdf is separate from document (Word/Pages). Omit to search across formats."
                ),
            },
            "folder": {"type": "string", "description": "Search only under this folder."},
            "after": {"type": "string", "description": "Changed on or after: YYYY-MM-DD."},
            "before": {"type": "string", "description": "Changed before: YYYY-MM-DD."},
            "max_results": {"type": "integer", "description": "Default 20, at most 50."},
            "machineId": _MACHINE,
        },
    },
}

_LIST: JsonObject = {
    "description": (
        "List one folder on the user's computer (~ is their home folder): anywhere on a Mac; on a"
        " PC or Linux, in the folders Atlas reads there. Returns its folders first, then its"
        " files, each with its size and when it changed. Not for finding files by words or name"
        " (SearchMacFiles)."
    ),
    "parameters": {
        "type": "object",
        "properties": {
            "path": {"type": "string", "description": "The folder: ~/Desktop, /Volumes/T7."},
            "hidden": {"type": "boolean", "description": "Show hidden entries too."},
            "max_results": {"type": "integer", "description": "Default 100, at most 200."},
            "machineId": _MACHINE,
        },
        "required": ["path"],
    },
}

register(
    "SearchMacFiles",
    _SEARCH,
    mac_files_search,
    needs=OnTheMac("mac_files"),
    namespace="mac",
    step=("search", "files on your computer"),
)
register(
    "ListMacFolder",
    _LIST,
    mac_folder_list,
    needs=OnTheMac("mac_files"),
    namespace="mac",
    step=("look", "in a folder on your computer"),
)
