"""`OpenComputerFile`, `EditComputerFiles`, `CopyFromCloudComputer` and `CopyToCloudComputer`
(docs/adr/2026-10-12-files-reach-the-whole-mac-at-the-reps-request.md)."""

import base64
import hashlib
import json
import uuid
from pathlib import PurePosixPath
from typing import Any, cast

from atlas import files_computer
from atlas.connections import file_sources
from atlas.devices import local_folders
from atlas.devices.devices import ENGINE_DEVICE_ID
from atlas.integrations.cloud_computer import CloudComputerError
from atlas.integrations.cloud_computer_config import cloud_computer_configured
from atlas.store import device_receipts, saved_results
from atlas.store.saved_results import saved_name
from atlas.tools.action_cards import APPLY, ActionCard, Call, Line
from atlas.tools.arguments import exact_text, flag, text
from atlas.tools.cloud_computer_asks import STOPPED, Stopped, computer_client
from atlas.tools.cloud_computer_copies import (
    MOST_UPLOADED,
    copy_reachable_file,
    upload_to_cloud_computer,
)
from atlas.tools.file_shape import file_bytes, named, said
from atlas.tools.mac_file_bytes import mac_file_bytes
from atlas.tools.mac_files import machine_id, on_your_computer
from atlas.tools.on_the_mac import ask_mac, on_mac, used_last
from atlas.tools.registry import Effects, JsonObject, OnTheMac, ToolContext, register, tool_error
from atlas.tools.services import DeviceAnswer

_CONNECTOR = "mac_files"
_WITHIN_S = 30


async def mac_file_open(args: JsonObject, context: ToolContext) -> str:
    path = text(args, "path")
    if path is None:
        return tool_error(
            f"path is required: the file or folder to open on the user's {files_computer.word()}."
        )
    how = "finder" if text(args, "in") == "finder" else "app"
    device_id, any_switch, refused = _open_target(args, context)
    if refused is not None:
        return refused
    answered = await ask_mac(
        context,
        _CONNECTOR,
        "files.open",
        {"path": path, "how": how},
        within_s=_WITHIN_S,
        device_id=device_id,
        changes=True,
        any_switch=any_switch,
    )
    if isinstance(answered, str):
        return answered
    opened = answered.result["path"]
    if how == "finder":
        place = "Finder" if not any_switch else "the file manager"
        message = f"Showed {opened} in {place} on {answered.device_name}."
    else:
        message = f"Opened {opened} on {answered.device_name}."
    return json.dumps({**on_mac(answered), "message": message}, ensure_ascii=False)


def _open_target(args: JsonObject, context: ToolContext) -> tuple[str | None, bool, str | None]:
    devices = context.devices
    requested = text(args, "machineId")
    if devices is None:
        return requested, False, None
    if requested is not None and requested != ENGINE_DEVICE_ID:
        called = devices.called(requested, _CONNECTOR)
        if called is not None and called.device_id == ENGINE_DEVICE_ID:
            requested = ENGINE_DEVICE_ID
        elif called is not None and called.platform != "macos":
            return called.device_id, True, None
        else:
            return requested, False, None
    apps = devices.desktop_apps()
    if apps:
        chosen = apps[0]
        return chosen.device_id, chosen.platform != "macos", None
    if requested == ENGINE_DEVICE_ID or any(
        d.device_id == ENGINE_DEVICE_ID for d in devices.switched_on(_CONNECTOR)
    ):
        return (
            None,
            False,
            tool_error(
                "No Atlas desktop app is connected to open files on screen. Open the Atlas"
                " desktop app on your computer and try again."
            ),
        )
    return used_last(context, _CONNECTOR), False, None


_ACTIONS = ("rename", "move", "copy", "trash", "make_folder")
_MOST_FILES = 50


def validate_change(args: JsonObject) -> str | None:
    """Reject incomplete file changes before presenting a card or asking a Mac."""
    action = text(args, "action") or ""
    if action not in _ACTIONS:
        return tool_error(f"action is one of {', '.join(_ACTIONS)}.")
    paths = _paths(args)
    if missing := _missing(action, paths, text(args, "to"), text(args, "name")):
        return tool_error(missing)
    if len(paths) > _MOST_FILES:
        return tool_error(f"At most {_MOST_FILES} files a call: change the rest in another.")
    return None


async def mac_file_change(args: JsonObject, context: ToolContext) -> str:
    if reason := validate_change(args):
        return reason
    action = text(args, "action") or ""
    paths = _paths(args)
    to, name = text(args, "to"), text(args, "name")
    device_id = text(args, "machineId") or used_last(context, _CONNECTOR)
    done: list[JsonObject] = []
    not_done: list[JsonObject] = []
    mac = ""
    whole_disk = context.asked_by_the_user and local_folders.whole_disk_enabled()
    for path in paths:
        params: JsonObject = {
            "action": action,
            "path": path,
            "to": to,
            "name": name,
            "replace": flag(args, "replace"),
        }
        if whole_disk:
            params["whole_disk"] = True
        answered = await ask_mac(
            context,
            _CONNECTOR,
            "files.change",
            params,
            within_s=_WITHIN_S,
            device_id=device_id,
            changes=True,
        )
        if isinstance(answered, str):
            failed = json.loads(answered)
            if failed.get("uncertain") or not failed.get("code"):
                return answered if not done else _with_done(answered, done)
            not_done.append({"path": path, "code": failed["code"], "error": failed["error"]})
            continue
        device_id, mac = answered.device_id, answered.device_name
        for resource in {path, str(answered.result["path"])}:
            device_receipts.record(
                context.database,
                answered.device_id,
                "mac_files",
                resource,
                "files." + action,
                None,
                None,
                context.tool_call_id,
                context.task.id if context.task else None,
                context.clock().timestamp(),
            )
        done.append(answered.result)
    result: dict[str, Any] = {"computer": mac, "machineId": device_id, "done": done}
    if not_done:
        result["not_done"] = not_done
    result["message"] = _said(action, done, not_done)
    if not done:
        return tool_error(result["message"], not_done=not_done)
    return json.dumps(result, ensure_ascii=False)


def _paths(args: JsonObject) -> list[str]:
    given = args.get("paths")
    if isinstance(given, str):
        given = [given]
    if isinstance(given, list):
        listed = cast(list[object], given)
        return [str(path).strip() for path in listed if str(path).strip()]
    path = text(args, "path")
    return [path] if path else []


def _missing(action: str, paths: list[str], to: str | None, name: str | None) -> str | None:
    if not paths:
        return "Give path (or paths): the file or folder to change."
    if action in ("rename", "make_folder") and (name is None or len(paths) > 1):
        return f"{action} takes one path and name: the new name."
    if action in ("move", "copy") and to is None:
        return f"{action} takes to: the folder it goes into."
    return None


def _said(action: str, done: list[JsonObject], not_done: list[JsonObject]) -> str:
    n = len(done)
    said = {
        "trash": f"Moved {n} to the Trash; the user can put them back from there.",
        "move": f"Moved {n}.",
        "copy": f"Copied {n}.",
        "rename": f"Renamed it to {done[0]['path']}." if done else "",
        "make_folder": f"Made {done[0]['path']}." if done else "",
    }[action]
    replaced = sum(len(change["trashed"]) for change in done if action != "trash")
    if replaced:
        said += f" {replaced} replaced went to the Trash."
    if not_done:
        said += f" {len(not_done)} not changed: see not_done."
        if any(item["code"] == "exists" for item in not_done):
            said += " Ask the user before trying again with replace."
    return said.strip()


def _with_done(error: str, done: list[JsonObject]) -> str:
    return json.dumps({**json.loads(error), "done": done}, ensure_ascii=False)


_CHUNK = 1024 * 1024
_CHUNK_WITHIN_S = 120
_MOST_SAVED = 100 * 1024 * 1024


def _source(args: JsonObject) -> JsonObject | None:
    cloud_path = text(args, "cloud_path")
    return {"path": cloud_path} if cloud_path else named(args.get("from"))


def _destination(args: JsonObject, name: str | None) -> str | None:
    to = text(args, "computer_path")
    if to is not None and not to.endswith("/"):
        return to if to.startswith(("/", "~")) else f"~/Downloads/{to}"
    folder = (to or text(args, "folder") or "~/Downloads").rstrip("/")
    if not folder.startswith(("/", "~")):
        folder = f"~/Downloads/{folder}"
    named_as = text(args, "name") or name
    return f"{folder}/{named_as}" if named_as else None


async def prepare_save(args: JsonObject, context: ToolContext) -> JsonObject | str:
    """Pin the source's bytes (`source_digest`) and where they are saved (`computer_path`) for
    the save's card; words a card made before this tool took only files carry their own."""
    source, words = _source(args), exact_text(args, "text")
    if (source is None) == (words is None):
        return tool_error("Give cloud_path (or from) for the file to save.")
    if source is None:
        if not text(args, "name"):
            return tool_error("name is required for text: the new file's name.")
        return args
    got = await _content_of(source, context)
    if isinstance(got, str):
        return got
    name, content = got
    return {
        **args,
        "computer_path": _destination(args, name),
        "source_digest": hashlib.sha256(content).hexdigest(),
    }


async def _upload_chunks(
    context: ToolContext,
    path: str,
    content: bytes,
    *,
    device_id: str | None,
    replace: bool,
) -> DeviceAnswer | str:
    upload = uuid.uuid4().hex
    offset = 0
    whole_disk = context.asked_by_the_user and local_folders.whole_disk_enabled()
    while True:
        chunk = content[offset : offset + _CHUNK]
        end = offset + len(chunk) >= len(content)
        params: JsonObject = {
            "path": path,
            "upload": upload,
            "offset": offset,
            "data": base64.b64encode(chunk).decode(),
            "end": end,
            "replace": replace,
        }
        if whole_disk:
            params["whole_disk"] = True
        answered = await ask_mac(
            context,
            _CONNECTOR,
            "files.write",
            params,
            within_s=_CHUNK_WITHIN_S,
            device_id=device_id,
            changes=end,
        )
        if isinstance(answered, str):
            return answered
        device_id = answered.device_id
        offset += len(chunk)
        if end:
            return answered


async def copy_from_cloud_computer(args: JsonObject, context: ToolContext) -> str:
    words, source = exact_text(args, "text"), _source(args)
    if (words is None) == (source is None):
        return tool_error(
            "Give cloud_path: the file on the cloud computer to copy to the user's computer."
        )
    if source is None:
        name, content = text(args, "name"), (words or "").encode()
        if name is None:
            return tool_error("name is required for text: the new file's name, such as notes.md.")
    else:
        got = await _content_of(source, context)
        if isinstance(got, str):
            return got
        name, content = got
        if context.reviewed_card_id and hashlib.sha256(content).hexdigest() != args.get(
            "source_digest"
        ):
            return tool_error("The source changed after review. Prepare a fresh save card.")
    if len(content) > _MOST_SAVED:
        return tool_error("Atlas copies files of up to 100 MB to the Mac.")
    path = _destination(args, name)
    assert path is not None
    device_id = text(args, "machineId") or used_last(context, _CONNECTOR)
    answered = await _upload_chunks(
        context, path, content, device_id=device_id, replace=flag(args, "replace")
    )
    if isinstance(answered, str):
        return answered
    saved = answered.result
    device_receipts.record(
        context.database,
        answered.device_id,
        "mac_files",
        str(saved["path"]),
        "files.write",
        hashlib.sha256(content).hexdigest(),
        None,
        context.tool_call_id,
        context.task.id if context.task else None,
        context.clock().timestamp(),
    )
    message = f"Saved {saved['path']} on {answered.device_name}."
    if saved["trashed"]:
        message += f" The file it replaced went to the Trash: {', '.join(saved['trashed'])}."
    result = {**on_mac(answered), "path": saved["path"], "message": message}
    return json.dumps(result, ensure_ascii=False)


async def write_on_mac(args: JsonObject, context: ToolContext) -> str:
    """`WriteFile` with a computer's `machineId`: write a UTF-8 text file over `files.write`,
    collecting review first when unreviewed and recording a device receipt."""
    path = text(args, "path")
    content_text = exact_text(args, "content")
    if path is None:
        return tool_error("path is required: the file path on the user's computer.")
    if content_text is None:
        return tool_error("content is required: the whole file, as text.")
    content = content_text.encode()
    if len(content) > _MOST_SAVED:
        return tool_error("Atlas writes files of up to 100 MB to the user's computer.")
    if context.reviewed_card_id is None and context.prepare_review is not None:
        return await context.prepare_review("WriteFile", args, context)
    device_id = text(args, "machineId") or used_last(context, _CONNECTOR)
    answered = await _upload_chunks(
        context, path, content, device_id=device_id, replace=flag(args, "replace")
    )
    if isinstance(answered, str):
        return answered
    saved = answered.result
    device_receipts.record(
        context.database,
        answered.device_id,
        _CONNECTOR,
        str(saved["path"]),
        "files.write",
        hashlib.sha256(content).hexdigest(),
        None,
        context.tool_call_id,
        context.task.id if context.task else None,
        context.clock().timestamp(),
    )
    message = f"Wrote {saved['path']} on {answered.device_name}."
    if saved["trashed"]:
        message += f" The file it replaced went to the Trash: {', '.join(saved['trashed'])}."
    return json.dumps(
        {
            **on_mac(answered),
            "path": saved["path"],
            "bytes": len(content),
            "trashed": saved["trashed"],
            "message": message,
        },
        ensure_ascii=False,
    )


async def patch_on_mac(args: JsonObject, context: ToolContext) -> str:
    """`EditFile` with a computer's `machineId`: replace exact text over `files.patch`,
    collecting review first when unreviewed, putting a backup in Trash, and recording a receipt."""
    path = text(args, "path")
    old, new = exact_text(args, "old_string"), exact_text(args, "new_string")
    if path is None:
        return tool_error("path is required: the file path on the user's computer.")
    if old is None or new is None:
        return tool_error("old_string and new_string are required: the text to replace, and what.")
    if context.reviewed_card_id is None and context.prepare_review is not None:
        return await context.prepare_review("EditFile", args, context)
    device_id = text(args, "machineId") or used_last(context, _CONNECTOR)
    params: JsonObject = {
        "path": path,
        "old_string": old,
        "new_string": new,
        "replace_all": flag(args, "replace_all"),
        "fingerprint": text(args, "fingerprint"),
    }
    if context.asked_by_the_user and local_folders.whole_disk_enabled():
        params["whole_disk"] = True
    answered = await ask_mac(
        context,
        _CONNECTOR,
        "files.patch",
        params,
        within_s=_WITHIN_S,
        device_id=device_id,
        changes=True,
    )
    if isinstance(answered, str):
        return answered
    patched = answered.result
    device_receipts.record(
        context.database,
        answered.device_id,
        _CONNECTOR,
        str(patched["path"]),
        "files.patch",
        hashlib.sha256(str(patched["diff"]).encode()).hexdigest(),
        None,
        context.tool_call_id,
        context.task.id if context.task else None,
        context.clock().timestamp(),
    )
    n = int(patched["replaced"])
    places = "1 place" if n == 1 else f"{n} places"
    message = f"Replaced {places} in {patched['path']} on {answered.device_name}."
    if patched["trashed"]:
        message += " A backup went to the Trash."
    return json.dumps({**on_mac(answered), **patched, "message": message}, ensure_ascii=False)


_DOWNLOADED = ("file_id", "message_id")


async def copy_to_cloud_computer(args: JsonObject, context: ToolContext) -> str:
    path = text(args, "computer_path")
    given = args.get("from")
    if path is None and isinstance(given, dict):
        atlas_file = cast(JsonObject, given)
        if any(atlas_file.get(key) for key in _DOWNLOADED):
            return tool_error(
                "A file in Drive, OneDrive, an email or Slack is fetched with DownloadFile."
            )
        return await copy_reachable_file(atlas_file, context, at=text(args, "cloud_path"))
    if path is None:
        return tool_error(
            "computer_path is required: the file on the user's computer to copy; or from, for a"
            " file the user sent or one Atlas made."
        )
    if computer_client(context) is None:
        return tool_error("This profile has no cloud computer to bring the file onto.")
    got = await mac_file_bytes(
        context, path, device_id=text(args, "machineId"), most_bytes=MOST_UPLOADED
    )
    if isinstance(got, str):
        return got
    name = PurePosixPath(got.path).name
    try:
        uploaded = await upload_to_cloud_computer(
            context, name, got.content, at=text(args, "cloud_path")
        )
    except Stopped:
        return tool_error(STOPPED)
    except CloudComputerError as error:
        return tool_error(str(error))
    message = (
        f"Copied {got.path} from {got.mac} to {uploaded} on the cloud computer: open it with"
        " Shell or Read at that path, attach it to an email, a Slack message or a text"
        " (DraftExternalMessage's attachments, or its direct send's) as {path}, or edit it with"
        " the document tools, by that path."
    )
    result = {
        "computer": got.mac,
        "machineId": got.device_id,
        "path": uploaded,
        "message": message,
    }
    return json.dumps(result, ensure_ascii=False)


async def _content_of(given: JsonObject, context: ToolContext) -> tuple[str, bytes] | str:
    path = given.get("path")
    if isinstance(path, str) and (saved := saved_name(path.strip())) is not None:
        lines = saved_results.lines(context.session_id, saved)
        if not lines:
            return tool_error(f"{path} isn't saved in this chat.")
        return PurePosixPath(path.strip()).name, "\n".join(lines).encode()
    try:
        found = await file_bytes(given, context, most_bytes=_MOST_SAVED)
    except file_sources.Refused as refused:
        return tool_error(str(refused))
    except Stopped:
        return tool_error(STOPPED)
    return found.name, found.content


_MACHINE_ID: JsonObject = {
    "type": "string",
    "description": "Registered machine identifier, from ListMachines. Required.",
}


def _open_schema() -> JsonObject:
    computer = files_computer.word()
    if files_computer.on_a_mac():
        desc = (
            "Open a file or folder on the user's Mac, on their screen, when they ask: in its own"
            " app (a deck in Keynote or PowerPoint, a folder in Finder), or with in=finder shown"
            " selected in a Finder window. Not for reading what is in a file (Read with its"
            " machineId). Returns the Mac it opened on."
        )
    else:
        desc = (
            f"Open a file or folder on the user's {computer}, on their screen, when they ask: in"
            " its own app, or with in=finder shown selected in their file manager. Requires the"
            " Atlas desktop app to be connected. Not for reading what is in a file (Read with its"
            f" machineId). Returns the {computer} it opened on."
        )
    return {
        "description": desc,
        "parameters": {
            "type": "object",
            "properties": {
                "path": {
                    "type": "string",
                    "description": "The file or folder: ~/Documents/Acme deck.pptx.",
                },
                "in": {"type": "string", "enum": ["app", "finder"], "description": "Default app."},
                "machineId": machine_id(),
            },
            "required": ["path"],
        },
    }


def _change_schema() -> JsonObject:
    computer = files_computer.word()
    return {
        "description": (
            f"Perform requested ordinary changes to files or folders on the user's {computer}:"
            " rename (path and the new name), move or copy (paths into the folder to, optionally as"
            " name), trash (paths go to the Trash), make_folder (name inside path). Ask only for"
            " missing file choices. A name already taken is refused unless replace, and then what"
            " is there goes to the Trash first: use replace only when the user asked to replace it."
            " Not for notes in a connected Obsidian vault: the Obsidian tools change those. Trash,"
            " replacement and explicit review requests use the file action card before execution."
            " Returns each file changed with its path now and anything replaced that went to the"
            " Trash, and under not_done those it couldn't change."
        ),
        "parameters": {
            "type": "object",
            "properties": {
                "action": {
                    "type": "string",
                    "enum": list(_ACTIONS),
                    "description": "Required: what to do with the files: rename, move, copy, trash"
                    " or make_folder.",
                },
                "paths": {
                    "type": "array",
                    "items": {"type": "string"},
                    "description": "The files or folders, up to 50.",
                },
                "path": {"type": "string", "description": "One file or folder, instead of paths."},
                "to": {"type": "string", "description": "move, copy: the folder they go into."},
                "name": {"type": "string", "description": "rename, make_folder: the new name."},
                "replace": {"type": "boolean", "description": "Replace a file of that name."},
                "machineId": machine_id(),
            },
            "required": ["action"],
        },
    }


_FROM_CLOUD_COMPUTER: JsonObject = {
    "description": (
        "Copy a file from your cloud computer out to the user's computer, verbatim. Use this to"
        " hand the user a file you generated or downloaded in the cloud computer (a"
        " spreadsheet, report, log, archive, anything) by placing it on their selected computer"
        " where machine-targeted Shell, their editor, and apps can reach it. Any type or size;"
        " the bytes are copied exactly (no truncation, binaries are safe). This is for putting a"
        " file ON their disk; to instead show a file inline in chat (an image, a video, or a"
        " downloadable attachment) publish it in the chat. Give the cloud_path of the file and"
        " its machineId; it lands under its own name in that computer's ~/Downloads by default,"
        " or at a computer_path you choose.\n\n"
        f"Atlas copies up to 100 MB, only when the user asks. Instead of cloud_path, from takes"
        f" {file_sources.REACHABLE} or a saved result. A name already taken gets a number,"
        " unless replace, and then the file there goes to the Trash first: use replace only when"
        " the user asked to replace it. Returns where it went on that computer: tell the user."
    ),
    "parameters": {
        "type": "object",
        "properties": {
            "cloud_path": {
                "type": "string",
                "minLength": 1,
                "description": "Path of the file in your cloud computer to push out. Absolute"
                " (e.g. /data/home/report.pdf) or relative to this task's folder, or ~/…. Any"
                " file type and any size; copied verbatim. Expand any glob in Shell first and"
                " pass a concrete path. Required unless from is given.",
            },
            "computer_path": {
                "type": "string",
                "minLength": 1,
                "description": "Destination path on the selected user's computer. Absolute, or"
                " relative to that computer's ~/Downloads; a folder when it ends in /. Omit to"
                " land it under its original filename in ~/Downloads.",
            },
            "machineId": _MACHINE_ID,
            "from": {
                **file_sources.SHAPE,
                "description": "Instead of cloud_path, a file anywhere else Atlas reaches."
                f" {file_sources.ONE_FILE} A saved result is {{path}} too: saved/….",
            },
            "replace": {
                "type": "boolean",
                "description": "Replace a file of that name, only when the user asked to.",
            },
        },
        "required": ["machineId"],
    },
}

_TO_CLOUD_COMPUTER: JsonObject = {
    "description": (
        "Copy a file from the user's computer into your cloud computer, verbatim. Use this to"
        " bring a user's file (any type or size: a CSV, PDF, archive, image, dataset, binary)"
        " onto your cloud computer so you can work on it with Shell or Read, or open it in the"
        " cloud computer's browser (parent agents delegate that GUI interaction to"
        " computerUse). This is the deliberate way to get a file into the cloud computer: the"
        " user does not have to drag it into chat first, and unlike reading the file and"
        " re-writing it, the bytes are copied exactly (no truncation, binaries are safe). Give"
        " the file's absolute path on the selected user's computer and its machineId; it lands"
        " in ~/uploads by default, or at a cloud_path you choose. Then open it with Shell at the"
        " path reported back.\n\n"
        "Atlas copies up to 100 MB. Instead of computer_path, from takes a file the user sent"
        " in this chat, one Atlas made or one already on the cloud computer, when code has to run"
        " on it (clean up a CSV, chart a sheet, convert a file) or a web page needs it uploaded;"
        " a file in Drive, OneDrive, an email or Slack is DownloadFile's. The path reported back"
        " is also what DraftExternalMessage's attachments and its direct sends' take as {path},"
        " and what the document tools take. Editing, attaching and saving a file need no copy:"
        " those tools take the file itself. To change the file on the user's computer, edit the"
        " copy, then copy it back with CopyFromCloudComputer and replace. Returns the path it"
        " landed at on the cloud computer."
    ),
    "parameters": {
        "type": "object",
        "properties": {
            "cloud_path": {
                "type": "string",
                "minLength": 1,
                "description": "Where to put it inside your cloud computer: ~/…, or relative to"
                " this task's folder. Omit to land it in ~/uploads under its original filename.",
            },
            "computer_path": {
                "type": "string",
                "minLength": 1,
                "description": "Absolute path of the file to pull, on the selected user's"
                " computer. Any file type and any size; copied verbatim, so binaries and large"
                " files are safe, unlike reading then re-writing it as text. Required unless from"
                " is given.",
            },
            "machineId": {
                "type": "string",
                "description": "Registered machine identifier, from ListMachines. Required with"
                " computer_path.",
            },
            "from": {
                "type": "object",
                "properties": {
                    key: file_sources.SHAPE["properties"][key]
                    for key in ("message_file_id", "published_id", "path", "inside")
                },
                "description": "Instead of computer_path, a file Atlas reaches: {message_file_id}"
                " a file the user sent in this chat, {published_id} a file Atlas made, or {path} a"
                " file already on your cloud computer (in the task folder, or ~/…).",
            },
        },
    },
}

_FILES = (Line("Files", "paths"), Line("File", "path"))
_REPLACES = Line("Replaces one there", "replace")
_CHANGE_CARDS: dict[str, tuple[str, str, tuple[Line, ...]]] = {
    "rename": ("Rename {path|a file}", "Rename", (Line("Name", "name", was="path"), _REPLACES)),
    "move": ("Move to {to|another folder}", "Move", (*_FILES, Line("To", "to"), _REPLACES)),
    "copy": ("Copy to {to|another folder}", "Copy", (*_FILES, Line("To", "to"), _REPLACES)),
    "trash": ("Move to the Trash", "Move to Trash", _FILES),
    "make_folder": (
        "Make the folder {name}",
        "Make folder",
        (Line("In", "path"), Line("Name", "name")),
    ),
}


def _change_card(call: Call) -> ActionCard:
    word = files_computer.word()
    heading, yes, lines = _CHANGE_CARDS.get(
        str(call.arguments.get("action")), (f"Change files on your {word}", APPLY, _FILES)
    )
    return ActionCard(
        f"{files_computer.as_app(word)} files", heading, yes, lines, ("action", "machineId")
    )


register(
    "OpenComputerFile",
    _open_schema(),
    mac_file_open,
    in_toolset=lambda _toolset: _open_schema(),
    needs=OnTheMac("mac_files", desktop_app=True),
    namespace="computer",
    step=on_your_computer("open", "a file on your"),
    effects=Effects(scope_checked=True, acts=True),
)
register(
    "EditComputerFiles",
    _change_schema(),
    mac_file_change,
    in_toolset=lambda _toolset: _change_schema(),
    needs=OnTheMac("mac_files"),
    card=_change_card,
    namespace="computer",
    step=on_your_computer("change", "a file on your"),
    effects=Effects(scope_checked=True, review="card", auto_review="when its card runs", acts=True),
)
register(
    "CopyFromCloudComputer",
    _FROM_CLOUD_COMPUTER,
    copy_from_cloud_computer,
    check_fn=files_computer.on_a_mac,
    needs=OnTheMac("mac_files", macs_only=True),
    card=ActionCard(
        "Mac files",
        "Save {computer_path|a file} to your Mac",
        "Save",
        (
            Line("To", "computer_path"),
            Line("From", "cloud_path"),
            Line("From", "from", shown=said),
            Line("Name", "name"),
            Line("Folder", "folder"),
            Line("Words", "text"),
            _REPLACES,
        ),
        ("machineId", "source_digest"),
    ),
    namespace="mac",
    step=("copy", "a file to your Mac"),
    effects=Effects(scope_checked=True, review="card", auto_review="when its card runs", acts=True),
)


def _a_file_atlas_reaches(args: JsonObject) -> bool:
    return isinstance(args.get("from"), dict) and not args.get("computer_path")


register(
    "CopyToCloudComputer",
    _TO_CLOUD_COMPUTER,
    copy_to_cloud_computer,
    check_fn=cloud_computer_configured,
    device="cloud computer",
    needs=None,
    namespace="cloud-computer",
    step=("copy", "a file to the cloud computer"),
    effects=Effects(scope_checked=True, private_work=_a_file_atlas_reaches, acts=True),
)
