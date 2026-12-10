"""`WriteFile` and `EditFile` routed to the user's computer over the device line (`files.write`
and `files.patch`), plus chunked upload shared with `CopyFromCloudComputer`."""

import base64
import hashlib
import json
import uuid

from atlas.devices import local_folders
from atlas.store import device_receipts
from atlas.tools.arguments import exact_text, flag, text
from atlas.tools.on_the_mac import ask_mac, on_mac, used_last
from atlas.tools.registry import JsonObject, ToolContext, tool_error
from atlas.tools.services import DeviceAnswer

_CONNECTOR = "mac_files"
_WITHIN_S = 30
_CHUNK = 1024 * 1024
_CHUNK_WITHIN_S = 120
MOST_SAVED = 100 * 1024 * 1024


async def upload_chunks(
    context: ToolContext,
    path: str,
    content: bytes,
    *,
    device_id: str | None,
    replace: bool,
) -> DeviceAnswer | str:
    """Upload `content` to `path` on a computer over `files.write` in 1 MiB chunks."""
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
    if len(content) > MOST_SAVED:
        return tool_error("Atlas writes files of up to 100 MB to the user's computer.")
    if context.action.reviewed_card_id is None and context.decision.prepare_review is not None:
        return await context.decision.prepare_review("WriteFile", args, context)
    device_id = text(args, "machineId") or used_last(context, _CONNECTOR)
    answered = await upload_chunks(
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
        context.run_state.tool_call_id,
        context.run_state.task.id if context.run_state.task else None,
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
    if context.action.reviewed_card_id is None and context.decision.prepare_review is not None:
        return await context.decision.prepare_review("EditFile", args, context)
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
        context.run_state.tool_call_id,
        context.run_state.task.id if context.run_state.task else None,
        context.clock().timestamp(),
    )
    n = int(patched["replaced"])
    places = "1 place" if n == 1 else f"{n} places"
    message = f"Replaced {places} in {patched['path']} on {answered.device_name}."
    if patched["trashed"]:
        message += " A backup went to the Trash."
    return json.dumps({**on_mac(answered), **patched, "message": message}, ensure_ascii=False)
