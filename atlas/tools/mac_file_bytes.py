"""A file's bytes from the user's Mac, taken over the device line a chunk at a time (`files.read`)
and checked whole against the fingerprint the Mac gave with the first, for tools that read a Mac
file or carry it elsewhere."""

import base64
import binascii
import hashlib
from dataclasses import dataclass

from atlas import files_computer
from atlas.devices import local_folders
from atlas.tools.on_the_mac import ask_mac
from atlas.tools.registry import JsonObject, ToolContext, tool_error

# A Mac downloads a file from iCloud first, which takes up to a minute.
_CHUNK_WITHIN_S = 120
_NOT_WHOLE = "{path} didn't arrive whole from the {computer}: read it again."


@dataclass(frozen=True)
class MacBytes:
    content: bytes
    path: str
    # Unix seconds.
    changed: float
    mac: str
    device_id: str


async def mac_file_bytes(
    context: ToolContext, path: str, *, device_id: str | None, most_bytes: int
) -> MacBytes | str:
    """The whole file at `path` on the Mac `device_id` names (else the one the user used last; every
    chunk after the first from that same Mac), or a tool error: the Mac's refusal, a file over
    `most_bytes` (left after its first chunk), or bytes that don't add up to its fingerprint."""
    content = bytearray()
    fingerprint: str | None = None
    while True:
        params: JsonObject = {"path": path, "fingerprint": fingerprint, "offset": len(content)}
        if context.asked_by_the_user and local_folders.whole_disk_enabled():
            params["whole_disk"] = True
        answered = await ask_mac(
            context,
            "mac_files",
            "files.read",
            params,
            within_s=_CHUNK_WITHIN_S,
            device_id=device_id,
            changes=False,
        )
        if isinstance(answered, str):
            return answered
        device_id = answered.device_id
        computer = files_computer.named(device_id)
        read = answered.result
        if read["size"] > most_bytes:
            return tool_error(
                f"{read['path']} is {_mb(read['size'])}: Atlas takes files of up to"
                f" {_mb(most_bytes)} from the {computer}."
            )
        fingerprint = read["fingerprint"]
        try:
            content += base64.b64decode(read["data"], validate=True)
        except binascii.Error:
            return tool_error(_NOT_WHOLE.format(path=read["path"], computer=computer))
        if read["end"] or len(content) >= read["size"]:
            break
    if hashlib.sha256(content).hexdigest() != fingerprint or len(content) != read["size"]:
        return tool_error(_NOT_WHOLE.format(path=read["path"], computer=computer))
    return MacBytes(bytes(content), read["path"], read["changed"], answered.device_name, device_id)


def _mb(size: int) -> str:
    return f"{size / (1024 * 1024):.0f} MB"
