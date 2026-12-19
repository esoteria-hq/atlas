"""`SearchComputerFiles` and `ListComputerFolder`, and `Read` with a Mac's `machineId`
(`read_on_mac`) (docs/adr/2026-10-12-files-reach-the-whole-mac-at-the-reps-request.md)."""

import json
import mimetypes
from datetime import UTC, datetime, tzinfo
from functools import lru_cache
from pathlib import PurePosixPath
from typing import Any, Literal

from pydantic import BaseModel, Field

from atlas import config, files_computer
from atlas.devices import local_folders
from atlas.devices.devices import ENGINE_DEVICE_ID, Answered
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
    StatusKind,
    Step,
    ToolContext,
    Words,
    register,
    schema_from_model,
    tool_error,
)
from atlas.tools.services import DeviceAnswer
from atlas.tools.status_line import on_your
from atlas.tools.step_verbs import Verb
from atlas.tools.untrusted import FROM_OTHERS

_CONNECTOR = "mac_files"
_WITHIN_S = 30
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
    answers: list[DeviceAnswer] = []
    for folder in where.folders:
        params: JsonObject = {
            "words": words,
            "name": name,
            "kind": kind,
            "folder": folder,
            "changed_after": after.timestamp() if after else None,
            "changed_before": before.timestamp() if before else None,
            "limit": limit,
        }
        if context.asked_by_the_user and local_folders.whole_disk_enabled():
            params["whole_disk"] = True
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
        (_as_found(each, answer) for answer in answers for each in answer.result["files"]),
        key=lambda each: each["changed"],
        reverse=True,
    )
    files = [_on_clock(each, zone) for each in found[:limit]]
    message = f"Found {_files(len(files))}." if files else "No files matched."
    if len(where.folders) > 1:
        message += f" Searched {', '.join(f for f in where.folders if f)}."
    if len(found) > limit or any(answer.result["more"] for answer in answers):
        message += " More files matched: narrow it with folder, kind, after or before."
    walked = [answer for answer in answers if answer.result["walked"]]
    if any(answer.device_id != ENGINE_DEVICE_ID for answer in walked):
        message += (
            " Spotlight couldn't search everywhere asked, so files from there are by name only:"
            " words inside them weren't looked at."
        )
    elif walked:
        message += (
            " Some files weren't looked inside, so those are matched by name only: narrow it with"
            " folder, kind, after or before to look inside more."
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
    params: JsonObject = {
        "path": path,
        "hidden": flag(args, "hidden"),
        "limit": count(args, "max_results", 100, at_most=200),
    }
    if context.asked_by_the_user and local_folders.whole_disk_enabled():
        params["whole_disk"] = True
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
        message += f" {more} more were left out: search in it with SearchComputerFiles."
    return _answer(
        answered, {"path": answered.result["path"], "entries": entries, "message": message}
    )


async def read_on_mac(args: JsonObject, context: ToolContext) -> str:
    """`Read` with a Mac's `machineId`: a file's words on that Mac, its lines numbered and paged by
    `offset` and `limit` (a PDF's by `pages` too), or what a look at a picture sees."""
    path = text(args, "path")
    if path is None:
        return tool_error(
            "path is required: a file's path from SearchComputerFiles or a folder list."
        )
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
        **on_mac(Answered(got.device_id, got.mac, {})),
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
    extra: JsonObject = {"outline": read.outline} if read.outline else {}
    return json.dumps({**head, **paged, **extra, "untrusted": FROM_OTHERS}, ensure_ascii=False)


def _answer(answered: DeviceAnswer, result: dict[str, Any]) -> str:
    return json.dumps({**on_mac(answered), **result}, ensure_ascii=False)


def _as_found(found: JsonObject, answered: DeviceAnswer) -> JsonObject:
    if answered.device_id != ENGINE_DEVICE_ID:
        return found
    return {key: value for key, value in found.items() if key != "only_in_icloud"}


def _on_clock(found: JsonObject, zone: tzinfo) -> JsonObject:
    changed = datetime.fromtimestamp(found["changed"], UTC).astimezone(zone)
    return {**found, "changed": changed.isoformat()}


def _files(n: int) -> str:
    return "1 file" if n == 1 else f"{n} files"


def machine_id() -> JsonObject:
    """The `machineId` parameter of the tools that find and read the user's files."""
    computer = files_computer.word()
    said = (
        "The machineId of the computer to use: a Mac's, from ListMachines or an earlier result,"
        f" or engine for {_atlas_runs_on()}; default the one the user used last."
        if files_computer.both()
        else f"The {computer}'s machineId, from ListMachines or an earlier result, to stay on"
        f" that {computer}; default the one the user used last."
    )
    return {"type": "string", "description": said}


def _atlas_runs_on() -> str:
    return f"the {files_computer.engine_word()} Atlas runs on"


def beside_the_mac(does: str) -> str:
    """What a call with machineId engine `does` (searches, lists a folder in, reads on) while
    Files reads a Mac's files and those of the computer Atlas runs on; "" otherwise."""
    if not files_computer.both():
        return ""
    scope = (
        "anywhere not off-limits there"
        if local_folders.whole_disk_enabled()
        else "only in the folders Files reads there (its Desktop, Documents and Downloads, and"
        " documents mounted for Atlas, each as switched on)"
    )
    return (
        f" With machineId engine it {does} {_atlas_runs_on()} instead, {scope};"
        " a result names the computer that answered."
    )


def on_the_users_computer() -> str:
    """What Read reads on the user's computer, for its description."""
    downloaded = "; one only in iCloud is downloaded first" if files_computer.on_a_mac() else ""
    return (
        f"On the user's {files_computer.word()}, Read reads the words of a PDF, Word, Excel (as"
        " CSV per sheet), PowerPoint, CSV, text, Markdown, data (JSON, YAML, XML), web page or"
        " code file, any other file of plain text (a coding job's transcript.jsonl among them), a"
        " notebook as its cells, or an email file (.eml, .msg) as its header, words and"
        " attachments' names, up to 50 MB (a PDF's scanned pages read by looking at them)"
        f"{downloaded}.{beside_the_mac('reads the same on')} Find files there with"
        " SearchComputerFiles and ListComputerFolder."
    )


ON_THE_MAC = on_the_users_computer()


def worded(schema: JsonObject) -> JsonObject:
    """`schema`, written for a Mac, as it reads wherever the files are: what Read reads there, and
    the user's computer named as `files_computer` calls it."""
    description = (
        str(schema["description"])
        .replace(ON_THE_MAC, on_the_users_computer())
        .replace("the user's Mac", f"the user's {files_computer.word()}")
    )
    return {**schema, "description": description}


def in_its_folders() -> str:
    """Where the engine's own Device finds files: only the folders Files reads there."""
    return (
        f"the folders Files reads on the user's {files_computer.word()} (its Desktop, Documents"
        " and Downloads, and documents mounted for Atlas, each as switched on)"
    )


FileKind = Literal[
    "folder", "pdf", "document", "spreadsheet", "presentation", "image", "text", "other"
]


class SearchComputerFilesParams(BaseModel):
    words: str | None = Field(default=None, description="Words inside the file or its name.")
    name: str | None = Field(default=None, description="Words in the file's name.")
    kind: FileKind | None = Field(
        default=None,
        description="pdf is separate from document (Word/Pages). Omit to search across formats.",
    )
    folder: str | None = Field(default=None, description="Search only under this folder.")
    after: str | None = Field(default=None, description="Changed on or after: YYYY-MM-DD.")
    before: str | None = Field(default=None, description="Changed before: YYYY-MM-DD.")
    max_results: int | None = Field(default=None, description="Default 20, at most 50.")
    machineId: str | None = Field(default=None)


class ListComputerFolderParams(BaseModel):
    path: str = Field(description="The folder.")
    hidden: bool | None = Field(default=None, description="Show hidden entries too.")
    max_results: int | None = Field(default=None, description="Default 100, at most 200.")
    machineId: str | None = Field(default=None)


@lru_cache(maxsize=32)
def _cached_search(
    *, _on_a_mac: bool, _word: str, _both: bool, _engine_word: str, _whole_disk: bool
) -> JsonObject:
    found = (
        (
            "Find files anywhere on the user's Mac with its Spotlight: by words inside them (and"
            " in their names) and/or words in their name. Returns them newest changed first, each"
            " with its path, size, when it changed, its kind and whether it is only in iCloud."
            " Narrow with kind, folder (~/Desktop, ~/Work/Clients, /Volumes/T7; default the whole"
            f" Mac) and after or before.{beside_the_mac('searches')}"
        )
        if files_computer.on_a_mac()
        else (
            f"Find files anywhere on the user's {files_computer.word()}: by words inside them (and"
            " in their names) and/or words in their name. Returns them newest changed first, each"
            " with its path, size, when it changed and its kind. Narrow with kind, folder"
            " (~/Documents, ~/Work/Clients; default the home folder and any mounted documents) and"
            " after or before."
        )
        if local_folders.whole_disk_enabled()
        else (
            f"Find files in {in_its_folders()}: by words inside them (and in their names) and/or"
            " words in their name. Returns them newest changed first, each with its path, size,"
            " when it changed and its kind. Narrow with kind, folder (~/Documents,"
            " ~/Documents/Clients; default every folder Files reads) and after or before."
        )
    )
    schema = schema_from_model(
        f"{found} Nothing found? Try other words: a synonym, the company's name, fewer words."
        " PDFs have kind=pdf; kind=document includes Word and Pages but excludes PDF. When"
        " looking for a document whose format isn't known, omit kind and search its name"
        " first. A truncated search does not establish absence; narrow the filename or"
        " folder. Not for listing a folder (ListComputerFolder) or Obsidian notes"
        " (SearchObsidian).",
        SearchComputerFilesParams,
    )
    schema["parameters"]["properties"]["machineId"] = machine_id()
    return schema


def _search() -> JsonObject:
    return _cached_search(
        _on_a_mac=files_computer.on_a_mac(),
        _word=files_computer.word(),
        _both=files_computer.both(),
        _engine_word=files_computer.engine_word(),
        _whole_disk=local_folders.whole_disk_enabled(),
    )


@lru_cache(maxsize=32)
def _cached_list(
    *, _on_a_mac: bool, _word: str, _both: bool, _engine_word: str, _whole_disk: bool
) -> JsonObject:
    where, example = (
        (
            "anywhere on the user's Mac",
            "~/Desktop, /Volumes/T7",
        )
        if files_computer.on_a_mac()
        else (
            f"anywhere on the user's {files_computer.word()}",
            "~, ~/Documents, ~/Work",
        )
        if local_folders.whole_disk_enabled()
        else (f"in {in_its_folders()}", "~/Documents, ~/Downloads")
    )
    schema = schema_from_model(
        f"List one folder {where} (~ is the user's home folder)."
        f"{beside_the_mac('lists a folder in')} Returns its folders first, then its files,"
        " each with its size and when it changed. Not for finding files by words or name"
        " (SearchComputerFiles).",
        ListComputerFolderParams,
    )
    props = schema["parameters"]["properties"]
    props["path"]["description"] = f"The folder: {example}."
    props["machineId"] = machine_id()
    return schema


def _list() -> JsonObject:
    return _cached_list(
        _on_a_mac=files_computer.on_a_mac(),
        _word=files_computer.word(),
        _both=files_computer.both(),
        _engine_word=files_computer.engine_word(),
        _whole_disk=local_folders.whole_disk_enabled(),
    )


def on_your_computer(verb: Verb, rest: str) -> Step:
    """The step of a call on the user's computer, `rest` ending "your" and the computer named as
    `files_computer` names the one its machineId goes to (both while it names none)."""

    def about(arguments: JsonObject) -> Words:
        return (verb, f"{rest} {files_computer.named(text(arguments, 'machineId'))}")

    return Step((verb, f"{rest} Mac"), about=about)


def computer_status(arguments: JsonObject) -> StatusKind:
    """The Status line's kind for a call on the user's computer: the one its machineId goes to,
    named as its step names it (`on_your_computer`)."""
    return on_your(files_computer.named(text(arguments, "machineId")))


register(
    "SearchComputerFiles",
    _search(),
    mac_files_search,
    in_toolset=lambda _toolset: _search(),
    needs=OnTheMac("mac_files"),
    namespace="computer",
    status=computer_status,
    step=on_your_computer("search", "files on your"),
)
register(
    "ListComputerFolder",
    _list(),
    mac_folder_list,
    in_toolset=lambda _toolset: _list(),
    needs=OnTheMac("mac_files"),
    namespace="computer",
    status=computer_status,
    step=on_your_computer("look", "in a folder on your"),
)
