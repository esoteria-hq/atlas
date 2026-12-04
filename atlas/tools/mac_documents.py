"""`ListChangedComputerDocuments`: the documents in the folders the user lets Atlas read on its own
(Desktop, Documents, Downloads, iCloud Drive, each switched on or off on the Mac), changed in a
span, newest first, a page at a time, on the computer its machineId names while a Mac and the
computer Atlas runs on both answer; read each with Read and its machineId. The Rolodex's
readings use it to find what is new (.scratch/rolodex-wiki/spec.md, Reading)."""

import json
from datetime import UTC, datetime

from atlas import config, files_computer
from atlas.tools.arguments import BadMoment, moment, text
from atlas.tools.mac_files import computer_status, machine_id, on_your_computer
from atlas.tools.on_the_mac import ask_mac, on_mac
from atlas.tools.registry import JsonObject, OnTheMac, ToolContext, register, tool_error

_CONNECTOR = "mac_files"
_WITHIN_S = 60
# A file larger than this, or longer than this many pages, isn't listed: a book or an archive.
MOST_BYTES = 20 * 1024 * 1024
MOST_PAGES = 250


async def list_changed_mac_documents(args: JsonObject, context: ToolContext) -> str:
    zone = config.rep_timezone() or UTC
    try:
        since, before = moment(args, "since", zone), moment(args, "before", zone)
    except BadMoment as bad:
        return tool_error(str(bad))
    params = {
        "since": since.timestamp() if since else None,
        "before": before.timestamp() if before else None,
        "cursor": text(args, "cursor"),
        "most_bytes": MOST_BYTES,
        "most_pages": MOST_PAGES,
    }
    answered = await ask_mac(
        context,
        _CONNECTOR,
        "files.changed",
        params,
        within_s=_WITHIN_S,
        device_id=text(args, "machineId"),
        changes=False,
    )
    if isinstance(answered, str):
        return answered
    files = [
        {
            "path": found["path"],
            "size": found["size"],
            "changed": datetime.fromtimestamp(found["changed"], UTC).astimezone(zone).isoformat(),
            **({"pages": found["pages"]} if found.get("pages") is not None else {}),
        }
        for found in answered.result["files"]
    ]
    result: JsonObject = {
        "files": files,
        "cursor": answered.result["cursor"],
        "message": f"{len(files)} documents changed"
        + (": more follow, ask again with cursor." if answered.result["cursor"] else "."),
    }
    if answered.result.get("incomplete_folders"):
        result["unreadable_folders"] = answered.result["incomplete_folders"]
    return json.dumps({**on_mac(answered), **result}, ensure_ascii=False)


def _schema() -> JsonObject:
    alone = "on their Mac" if files_computer.on_a_mac() else "for their {computer}"
    switched = files_computer.said(f"switched on {alone}", "switched on for their computers")
    return {
        "description": (
            "List the documents changed in a span in the folders the user lets Atlas read on its"
            f" own ({switched}), newest first, a page at a time. Returns each one's path, size,"
            " when it changed and its pages, and a cursor when more follow. Not a search:"
            " SearchComputerFiles finds files by words or name. Read one with Read and its"
            " machineId."
        ),
        "parameters": {
            "type": "object",
            "properties": {
                "since": {"type": "string", "description": "Changed on or after (ISO 8601)."},
                "before": {"type": "string", "description": "Changed before (ISO 8601)."},
                "cursor": {"type": "string", "description": "The cursor of the page before."},
                # Only while a Mac and the computer Atlas runs on both answer: one names which.
                **({"machineId": machine_id()} if files_computer.both() else {}),
            },
        },
    }


register(
    "ListChangedComputerDocuments",
    _schema(),
    list_changed_mac_documents,
    in_toolset=lambda _toolset: _schema(),
    needs=OnTheMac(_CONNECTOR),
    namespace="computer",
    status=computer_status,
    step=on_your_computer("look", "for new documents on your"),
)
