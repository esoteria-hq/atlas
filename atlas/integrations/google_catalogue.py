"""Google's shipped catalogue of Workspace API methods (`catalogues/google.json`, built by
`scripts/build_google_catalogue.py`), with which methods only read, which change only what the
rep sees (labels; new files of their own), what Atlas never does (deleting or trashing, and Gmail
settings or calendar sharing, which change who receives the user's mail or can act for them), what
it writes only on a file it made (a Drive comment or reply), and which edits destroy what a file
holds (a Sheets batch deleting a tab, rows or a range), so keep their card. Outbound mail uses the
native email Send card. The catalogue also carries the tips the model needs to edit Docs, Sheets
and Slides safely."""

import functools
import json
import re
from pathlib import Path
from typing import Any, cast

from atlas.integrations.api_catalogue import EMAIL_SEND_REFUSAL, Method

type Json = dict[str, Any]

_CATALOGUE = Path(__file__).resolve().parent / "catalogues" / "google.json"

# POSTs that only read.
_READS = frozenset(
    {
        "calendar.freebusy.query",
        "sheets.spreadsheets.getByDataFilter",
        "sheets.spreadsheets.values.batchGetByDataFilter",
    }
)
# Changes to the rep's own labels, which nobody else sees.
_OWN = frozenset(
    {
        "gmail.users.messages.modify",
        "gmail.users.messages.batchModify",
        "gmail.users.threads.modify",
        "gmail.users.labels.create",
        "gmail.users.labels.patch",
        "gmail.users.labels.update",
    }
)
# Methods that make a file in the rep's Drive: the answer's id field, and the file's link.
_MAKES = {
    "docs.documents.create": ("documentId", "https://docs.google.com/document/d/{}/edit"),
    "sheets.spreadsheets.create": (
        "spreadsheetId",
        "https://docs.google.com/spreadsheets/d/{}/edit",
    ),
    "slides.presentations.create": (
        "presentationId",
        "https://docs.google.com/presentation/d/{}/edit",
    ),
    "drive.files.create": ("id", "https://drive.google.com/open?id={}"),
}
# Methods that edit a file's content, by the parameter naming the file.
_EDITS = {
    "docs.documents.batchUpdate": "documentId",
    "slides.presentations.batchUpdate": "presentationId",
    "sheets.spreadsheets.batchUpdate": "spreadsheetId",
    "sheets.spreadsheets.values.update": "spreadsheetId",
    "sheets.spreadsheets.values.append": "spreadsheetId",
    "sheets.spreadsheets.values.batchUpdate": "spreadsheetId",
}
# Comments and replies, which Google lets Atlas write only on a file it made (drive.file), by the
# parameter naming the file
# (docs/adr/2026-12-04-google-drive-is-the-files-atlas-makes-and-atlas-leaves-google-chat.md).
# Deleting one is refused like any delete.
_MADE_ONLY = {
    "drive.comments.create": "fileId",
    "drive.comments.update": "fileId",
    "drive.replies.create": "fileId",
    "drive.replies.update": "fileId",
}
COMMENT_REFUSAL = (
    "Atlas can't comment in this document: it comments only on the files it made."
    " Answer the person who commented by email or Slack, as a draft, or tell the user."
)
# Edits that address positions, which move whenever the file changes: each must name the
# revision it was worked out from, so Google refuses it once the file has changed.
_GUARDED = frozenset({"docs.documents.batchUpdate", "slides.presentations.batchUpdate"})
_POSITION_FREE = frozenset({"replaceAllText"})
# Edits whose batch may carry requests that delete what the file holds, by the requests' names: in
# a sheet any delete (a tab, rows or columns, a range, a named range); in a doc a tab; in slides a
# slide or shape. Such a batch is a destructive delete, which keeps its card (the floor). Deleting
# text in a doc or on a slide is how text is edited, so it stays an ordinary edit.
_DELETES_WITHIN: dict[str, re.Pattern[str]] = {
    "sheets.spreadsheets.batchUpdate": re.compile(r"delete\w*"),
    "docs.documents.batchUpdate": re.compile(r"deleteTab"),
    "slides.presentations.batchUpdate": re.compile(r"deleteObject"),
}
# Google's standard parameter for a partial answer, which every method takes.
_FIELDS = {
    "in": "query",
    "about": "Only these fields of the answer (a field mask): keeps a big answer small",
}
# Who can act for the account or receives its mail: never offered, read or change.
_ACCESS = (re.compile(r"^gmail\.users\.settings\."), re.compile(r"^calendar\.acl\."))
_DELETES = re.compile(r"(delete|clear|emptytrash|^trash$)", re.IGNORECASE)
ACCESS_REFUSAL = (
    "Atlas never changes mail forwarding, filters, delegates, send-as or who can see or act for"
    " the user's account. The user can do it themselves."
)
DELETE_REFUSAL = "Atlas never deletes in the user's accounts. The user can do it themselves."
UNGUARDED = (
    "This edit uses positions, which move whenever the file changes. Read the file first"
    " (with fields including revisionId) and send writeControl: {requiredRevisionId: <that"
    " revisionId>}, so Google refuses the edit, instead of putting it in the wrong place, if the"
    " file changes before it is made. Only a batch of replaceAllText alone needs none."
)
# What the model needs to know to edit each app's files, sent with the methods search finds.
NOTES = {
    "drive": (
        "In Drive, Atlas may see only the files it made: then listing, reading, renaming, moving"
        " or sharing another file is refused by Google (404), and Atlas refuses a comment or reply"
        " on any file it didn't make. Any Google Doc, Sheet or Slides file the user names by its"
        " link is read and edited with the docs, sheets or slides methods; another of the user's"
        " files Drive won't show, ask them to send it in the chat; to share or move one, ask the"
        " user to do it; to answer a comment on it, answer the person who commented by email or"
        " Slack, as a draft."
    ),
    "docs": (
        "Read with docs.documents.get and fields, such as 'revisionId,body.content(startIndex,"
        "endIndex,paragraph/elements(startIndex,endIndex,textRun/content))'; a tabbed document"
        " needs includeTabsContent=true and a tabId in each location. Positions are UTF-16"
        " indexes from that read and move after every insert or delete, so put a step's edits in"
        " one batchUpdate ordered from the end of the document back to the start. Send"
        " writeControl.requiredRevisionId from the read. After a change, read again before the"
        " next edit."
    ),
    "sheets": (
        "values.update and values.append with valueInputOption USER_ENTERED read input as the"
        " Sheets screen does (1-2 becomes a date, 007 becomes 7); use RAW to keep text as typed."
        " batchUpdate (formatting, tabs, charts) needs the numeric sheetId (spreadsheets.get with"
        " fields 'sheets.properties'), 0-based GridRanges whose end is excluded, and a fields"
        " string of full paths without parentheses, such as"
        " 'userEnteredFormat.textFormat.bold'. Read again right before a write that depends on"
        " where rows are."
    ),
    "slides": (
        "presentations.get is very large: use fields, such as 'revisionId,slides(objectId,"
        "pageElements(objectId,size,transform,shape/text/textElements/textRun/content))'. Sizes"
        " and positions are in EMU (914400 an inch, 12700 a point), and an element's real size is"
        " its size times its transform's scale. Text never shrinks to fit. Send"
        " writeControl.requiredRevisionId from the read."
    ),
}


@functools.cache
def methods() -> dict[str, Method]:
    catalogue: Json = json.loads(_CATALOGUE.read_text())
    apis: Json = catalogue["apis"]
    schemas: Json = catalogue["schemas"]
    found: dict[str, Method] = {}
    for entry in catalogue["methods"]:
        reads = entry["method"] == "GET" or entry["id"] in _READS
        found[entry["id"]] = Method(
            id=entry["id"],
            http_method=entry["method"],
            url=entry["url"],
            about=entry["about"],
            parameters={**entry["parameters"], "fields": _FIELDS},
            body=schemas.get(entry["body"]) if "body" in entry else None,
            product=apis[entry["api"]]["product"],
            hints=entry.get("hints", ""),
            reads=reads,
            refused=_refusal(entry["id"], entry["method"], reads),
            family=entry["api"],
            own=entry["id"] in _OWN,
            makes=_MAKES.get(entry["id"]),
            edits=_EDITS.get(entry["id"], ""),
            made_only=(_MADE_ONLY[entry["id"]], COMMENT_REFUSAL)
            if entry["id"] in _MADE_ONLY
            else None,
        )
    return found


def body_refusal(method: Method, body: Json | None) -> str | None:
    """Why Atlas won't make this call with this body: one that trashes, or an edit by position
    that doesn't name the revision it was worked out from. None when it may."""
    body = body or {}
    if "TRASH" in body.get("addLabelIds", []) or body.get("trashed") is True:
        return DELETE_REFUSAL
    if method.id in _GUARDED:
        requests: list[Json] = body.get("requests", [])
        positions = any(set(request) - _POSITION_FREE for request in requests)
        if positions and not body.get("writeControl", {}).get("requiredRevisionId"):
            return UNGUARDED
    return None


def destroys(method: Method, body: Json | None) -> bool:
    """Whether this call with this body deletes what a file holds (`_DELETES_WITHIN`: a sheet's
    tab, rows or range, a doc's tab, a slide or shape). Not an ordinary edit, it keeps its card
    whatever the user's permission level says."""
    deletes = _DELETES_WITHIN.get(method.id)
    requests = (body or {}).get("requests")
    if deletes is None or not isinstance(requests, list):
        return False
    return any(
        isinstance(request, dict)
        and any(deletes.fullmatch(str(name)) for name in cast(dict[str, object], request))
        for request in cast(list[object], requests)
    )


def _refusal(method_id: str, http_method: str, reads: bool) -> str | None:
    if method_id in {"gmail.users.messages.send", "gmail.users.drafts.send"}:
        return EMAIL_SEND_REFUSAL
    if any(rule.search(method_id) for rule in _ACCESS):
        return ACCESS_REFUSAL
    if not reads and (http_method == "DELETE" or _DELETES.search(method_id.rsplit(".", 1)[-1])):
        return DELETE_REFUSAL
    return None
