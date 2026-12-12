"""Microsoft's shipped catalogue of Graph v1.0 operations on the user's own mail, calendar, files,
contacts, To Do, OneNote and Teams (`catalogues/microsoft.json`, built by
`scripts/build_microsoft_catalogue.py`), and an Excel workbook's worksheets, ranges and tables
(`microsoft_workbooks`), with which only read, which change only what the user sees (their mail's
flags, folders and categories), which edit a workbook (the file each names by its drive and item,
and the eTag each was worked out from), and what Atlas never does: deleting (moving mail to
Deleted Items included), and mailbox settings, inbox rules or calendar sharing. Outbound mail
uses the native email Send card."""

import functools
import json
import re
from pathlib import Path
from typing import Any

from atlas.integrations import microsoft_workbooks
from atlas.integrations.api_catalogue import EMAIL_SEND_REFUSAL, Method
from atlas.integrations.microsoft import GRAPH

type Json = dict[str, Any]

_CATALOGUE = Path(__file__).resolve().parent / "catalogues" / "microsoft.json"

# POSTs that only read.
_READS = re.compile(r"(getSchedule|findMeetingTimes|delta)$")
_ACCESS = re.compile(r"(mailboxSettings|messageRules|calendarPermissions)", re.IGNORECASE)
_DELETES = re.compile(r"delete", re.IGNORECASE)
# Changes to the user's own mail that nobody else sees: read or flagged, categories, folders.
_OWN = frozenset(
    {
        "me.UpdateMessages",
        "me.mailFolders.UpdateMessages",
        "me.messages.message.move",
        "me.CreateMailFolders",
        "me.UpdateMailFolders",
        "me.mailFolders.CreateChildFolders",
        "me.mailFolders.UpdateChildFolders",
        "me.outlook.CreateMasterCategories",
        "me.outlook.UpdateMasterCategories",
    }
)
MOVES_MAIL = "me.messages.message.move"
DELETED_ITEMS = "deleteditems"
ACCESS_REFUSAL = (
    "Atlas never changes mailbox settings, inbox rules or who can see the user's calendar. The user"
    " can do it themselves."
)
DELETE_REFUSAL = "Atlas never deletes in the user's accounts. The user can do it themselves."
# The parameter of a workbook edit naming the eTag it was worked out from.
WORKBOOK_ETAG = "If-Match"
NOTES = {microsoft_workbooks.FAMILY: microsoft_workbooks.NOTE}


@functools.cache
def methods() -> dict[str, Method]:
    catalogue: Json = json.loads(_CATALOGUE.read_text(encoding="utf-8"))
    bodies: Json = catalogue["bodies"]
    found: dict[str, Method] = {}
    for entry in catalogue["operations"]:
        reads = entry["method"] == "GET" or bool(_READS.search(entry["path"]))
        found[entry["id"]] = Method(
            id=entry["id"],
            http_method=entry["method"],
            url=GRAPH + entry["path"],
            about=entry["about"],
            parameters=entry["parameters"],
            body=bodies.get(entry["body"]) if "body" in entry else None,
            product=entry["product"],
            hints=entry.get("hints", ""),
            reads=reads,
            refused=_refusal(entry["id"], entry["path"], entry["method"], reads, entry["product"]),
            family=entry["product"],
            own=entry["id"] in _OWN,
        )
    for entry in microsoft_workbooks.OPERATIONS:
        reads = entry["method"] == "GET"
        found[entry["id"]] = Method(
            id=entry["id"],
            http_method=entry["method"],
            url=GRAPH + entry["path"],
            about=entry["about"],
            parameters=entry["parameters"],
            body=entry.get("body"),
            product="OneDrive",
            hints="excel spreadsheet workbook cells rows columns",
            reads=reads,
            refused=None,
            family=microsoft_workbooks.FAMILY,
            edits="" if reads else "driveItem-id",
        )
    return found


def edited_file(method: Method, parameters: Json) -> str:
    """The OneDrive file id ("<drive id>/<item id>") of the file `method` edits, as its
    `drive-id` and `driveItem-id` parameters name it; "" when it edits none."""
    if not method.edits:
        return ""
    return f"{parameters.get('drive-id', '')}/{parameters.get(method.edits, '')}"


def body_refusal(method: Method, body: Json | None) -> str | None:
    """Why Atlas won't make this call with this body (moving mail to Deleted Items by its
    well-known name), or None. The folder's own id is checked where the call is made."""
    destination = str((body or {}).get("destinationId", ""))
    if method.id == MOVES_MAIL and destination.lower() == DELETED_ITEMS:
        return DELETE_REFUSAL
    return None


def _refusal(method_id: str, path: str, http_method: str, reads: bool, product: str) -> str | None:
    if product == "Outlook" and path.rsplit("/", 1)[-1].lower() in {
        "sendmail",
        "send",
        "reply",
        "replyall",
        "forward",
    }:
        return EMAIL_SEND_REFUSAL
    if _ACCESS.search(path):
        return ACCESS_REFUSAL
    if not reads and (http_method == "DELETE" or _DELETES.search(method_id)):
        return DELETE_REFUSAL
    return None
