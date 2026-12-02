"""Current selected Device evidence uses existing native readers and never broadens local scope."""

import asyncio
import base64
import hashlib
import json
import mimetypes
from collections.abc import Awaitable, Callable
from typing import Any

from atlas.devices.devices import Devices, Refused
from atlas.integrations import file_text
from atlas.store.device_watches import Watch


def version(context: dict[str, Any]) -> str:
    return hashlib.sha256(json.dumps(context, sort_keys=True).encode()).hexdigest()


async def snapshot(devices: Devices, watch: Watch, authorize: Callable[[], None]) -> dict[str, Any]:
    async def ask(method: str, params: dict[str, Any]) -> dict[str, Any]:
        authorize()
        answer = await devices.ask(
            watch.connector, method, params, within_s=15, device_id=watch.device_id
        )
        authorize()
        if answer.device_id != watch.device_id:
            raise Refused("changed", "The source answered from another Device.")
        return answer.result

    reference = {
        "device_id": watch.device_id,
        "connector": watch.connector,
        "resource": watch.resource,
    }
    try:
        read_path = (
            await file_scope(ask, watch.resource, watch.resource.endswith("/"))
            if watch.connector == "mac_files"
            else watch.resource
        )
        if watch.connector == "apple_notes":
            current = await ask("notes.read", {"id": watch.resource})
            if current["note"]["id"] != watch.resource:
                raise Refused("changed", "The selected note identity changed.")
            text = current["note"]["text"]
            current["note"]["text"] = text[:24000]
            complete = len(text) <= 24000
        elif watch.connector == "imessage":
            current = await ask(
                "imessage.read",
                {
                    "chat_id": watch.resource,
                    "person": None,
                    "before": None,
                    "limit": 50,
                    "cursor": None,
                    "include_ids": True,
                },
            )
            if current["conversation"]["chat_id"] != watch.resource:
                raise Refused("changed", "The selected conversation identity changed.")
            current["complete_message_identity"] = all(
                message.get("message_id") for message in current["messages"]
            )
            complete = not current["more"]
        elif watch.connector == "obsidian":
            current = await ask(
                "obsidian.read", {"path": watch.resource, "vault_id": watch.vault_id}
            )
            if current["path"] != watch.resource or (
                watch.vault_id and current["vault_id"] != watch.vault_id
            ):
                raise Refused("changed", "The selected vault or note identity changed.")
            text = current["text"]
            current["text"] = text[:24000]
            complete = len(text) <= 24000
        elif watch.resource.endswith("/"):
            current = await ask(
                "files.list", {"path": watch.resource.rstrip("/"), "hidden": False, "limit": 1}
            )
            if current["path"].rstrip("/") + "/" != read_path:
                raise Refused(
                    "changed", "The selected folder resolved outside its observed identity."
                )
            complete = False
        else:
            current, complete = await file_snapshot(ask, watch.resource, read_path)
    except Refused as error:
        if error.code != "not_found":
            raise
        return {
            "source_reference": reference,
            "current_resource": None,
            "source_absent": True,
            "complete_history": False,
            "meaning": (
                "The selected resource is absent, which does not prove "
                "its unfinished outcome was fulfilled."
            ),
        }
    return {
        "source_reference": reference,
        "current_resource": current,
        "complete_content": complete,
        "complete_history": False,
    }


async def file_scope(ask: Any, path: str, folder: bool) -> str:
    """`path`, kept as the change feed names it, as files.read and files.list name it now: where
    it really is, which differs for Desktop or Documents kept in iCloud Drive."""
    scope = await ask("files.scope", {"path": path, "folder": folder})
    if scope["path"] != path:
        raise Refused("changed", "The background scope answered for another path.")
    if not scope["eligible"]:
        if not scope["present"]:
            raise Refused("not_found", "The selected background resource is absent.")
        raise Refused("switched_off", scope["reason"] or "The background file scope changed.")
    read_path: str = scope["read_path"]
    if not read_path.startswith(("~/", "/")) or read_path.endswith("/") != folder:
        raise Refused("changed", "The background scope answered for another path.")
    return read_path


def _files_ask(
    devices: Devices, device_id: str, authorize: Callable[[], None]
) -> Callable[[str, dict[str, Any]], Awaitable[dict[str, Any]]]:
    async def ask(method: str, params: dict[str, Any]) -> dict[str, Any]:
        authorize()
        answer = await devices.ask("mac_files", method, params, within_s=15, device_id=device_id)
        authorize()
        if answer.device_id != device_id:
            raise Refused("changed", "The file scope answered from another Device.")
        return answer.result

    return ask


async def shown_file(
    devices: Devices, device_id: str, path: str, authorize: Callable[[], None]
) -> str:
    """`path` as the Device names it in its change feed (links followed, `.` and case settled),
    the one form a file or folder watch is kept and compared in."""
    folder = path.endswith("/")
    scope = await _files_ask(devices, device_id, authorize)(
        "files.scope", {"path": path, "folder": folder}
    )
    shown = scope["path"]
    if not shown.startswith("~/") or shown.endswith("/") != folder:
        raise Refused("changed", "The background scope answered for another path.")
    return shown


async def ensure_file_scope(devices: Devices, watch: Watch, authorize: Callable[[], None]) -> None:
    try:
        await file_scope(
            _files_ask(devices, watch.device_id, authorize),
            watch.resource,
            watch.resource.endswith("/"),
        )
    except Refused as error:
        # An exact file disappearing still needs an evidence receipt; a folder has no readable
        # child scope while absent. Neither event implies an unfinished outcome was completed.
        if error.code != "not_found" or watch.resource.endswith("/"):
            raise


async def file_snapshot(ask: Any, path: str, read_path: str) -> tuple[dict[str, Any], bool]:
    """The file kept as `path` read whole (up to 2 MiB), each answer naming it as `read_path`."""
    read: dict[str, Any] = await ask("files.read", {"path": path, "fingerprint": None, "offset": 0})
    if read["path"] != read_path:
        raise Refused("changed", "The selected file resolved outside its observed identity.")
    content = bytearray(base64.b64decode(read["data"], validate=True))
    fingerprint = read["fingerprint"]
    while not read["end"] and len(content) < 2 * 1024 * 1024:
        read = await ask(
            "files.read", {"path": path, "fingerprint": fingerprint, "offset": len(content)}
        )
        if read["fingerprint"] != fingerprint or read["path"] != read_path:
            raise Refused("changed", "The file changed while being read.")
        chunk = base64.b64decode(read["data"], validate=True)
        if not chunk and not read["end"]:
            raise Refused("failed", "The file read made no progress; retry the selected source.")
        content.extend(chunk)
    complete = read["end"] and len(content) == read["size"]
    if complete and hashlib.sha256(content).hexdigest() != fingerprint:
        raise Refused("changed", "The file did not arrive whole from the Device.")
    kind = file_text.readable(mimetypes.guess_type(path)[0] or "", path)
    try:
        text = (
            await asyncio.to_thread(file_text.text_of, bytes(content), kind)
            if kind and complete
            else None
        )
    except ValueError:
        text = None
    return {
        "path": path,
        "fingerprint": fingerprint,
        "size": read["size"],
        "text": text[:24000] if text else None,
        "reading_incomplete": text is None or len(text) > 24000,
    }, complete and text is not None and len(text) <= 24000
