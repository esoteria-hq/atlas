"""The pretend Graph's mail reading, as Graph answers it: a well-known folder's messages (Inbox,
Sent Items) listed by time, newest first, a page at a time; the folder's changes through delta
links, each round giving what arrived since the last; and one message by id. A message carries
only the fields `$select` names, and its id; without `$select`, all but its internet headers."""

import base64
import json
import re
from collections.abc import Callable
from dataclasses import asdict, dataclass, replace
from datetime import datetime
from typing import TYPE_CHECKING, Any
from urllib.parse import urlencode

import httpx

if TYPE_CHECKING:
    from tests.fakes.fake_microsoft import OutlookBox, OutlookMail

type Json = dict[str, Any]
type AsJson = Callable[["OutlookMail"], Json]

_GRAPH = "https://graph.microsoft.com/v1.0"
_FOLDER = re.compile(r"/me/mailFolders/([^/]+)/messages(/delta)?")
_BOUND = re.compile(r"receivedDateTime (ge|lt) (\S+)")
_PAGE_SIZE = re.compile(r"odata\.maxpagesize=(\d+)")


@dataclass(frozen=True)
class _Round:
    """Where a delta link or a delta page's next link stands: the folder, the mailbox's delta era
    it was handed out in, the filter and fields of the round that started it, the messages already
    given (by arrival), those this round gives (None: up to the newest), and how many it gave."""

    folder: str
    era: int
    since: str | None
    select: str
    synced: int
    upto: int | None = None
    skip: int = 0


def answer(
    box: "OutlookBox", request: httpx.Request, path: str, as_json: AsJson
) -> httpx.Response | None:
    """Graph's answer to a reading request for `path` (after /v1.0); None for any other."""
    if request.method != "GET":
        return None
    if path == "/me/mailFolders":
        names = dict.fromkeys(
            [
                "inbox",
                "sentitems",
                "junkemail",
                "deleteditems",
                "drafts",
                *(mail.folder for mail in box.mail),
            ]
        )
        return httpx.Response(
            200, json={"value": [{"id": name, "childFolderCount": 0} for name in names]}
        )
    known_folders = {"inbox", "sentitems", "junkemail", "deleteditems", "drafts"}
    known_folders.update(mail.folder for mail in box.mail)
    if path in {"/me/mailFolders/" + name for name in known_folders}:
        return httpx.Response(200, json={"id": path.rsplit("/", 1)[1], "parentFolderId": None})
    folder = _FOLDER.fullmatch(path)
    if folder is not None and folder[2]:
        return _delta(box, folder[1], request, as_json)
    if folder is not None:
        return _listing(box, folder[1], request, as_json)
    parts = path.split("/")
    if len(parts) == 4 and parts[:3] == ["", "me", "messages"]:
        return _one(box, parts[3], request, as_json)
    return None


def is_listing(url: httpx.URL) -> bool:
    """Whether `url` lists a folder's messages from the start of a window (not a next page)."""
    folder = _FOLDER.fullmatch(url.path.removeprefix("/v1.0"))
    return folder is not None and not folder[2] and "$skip" not in url.params


def window(url: httpx.URL) -> tuple[str, datetime, datetime | None]:
    """The folder a listing lists, and from when to before when (None: no end)."""
    folder = _FOLDER.fullmatch(url.path.removeprefix("/v1.0"))
    assert folder is not None
    since, before = _bounds(url.params.get("$filter", ""))
    assert since is not None, "reading always lists from a time"
    return folder[1], since, before


def _listing(
    box: "OutlookBox", folder: str, request: httpx.Request, as_json: AsJson
) -> httpx.Response:
    params = request.url.params
    since, before = _bounds(params.get("$filter", ""))
    found = sorted(
        (
            mail
            for mail in box.mail
            if mail.folder == folder
            and (since is None or _at(mail) >= since)
            and (before is None or _at(mail) < before)
        ),
        key=_at,
        reverse=True,
    )
    top, skip = int(params.get("$top", "10")), int(params.get("$skip", "0"))
    page: Json = {
        "value": [_selected(as_json(m), params.get("$select", "")) for m in found[skip:][:top]]
    }
    if skip + top < len(found):
        query = urlencode({**dict(params), "$skip": str(skip + top)})
        page["@odata.nextLink"] = f"{_GRAPH}/me/mailFolders/{folder}/messages?{query}"
    return httpx.Response(200, json=page)


def _delta(
    box: "OutlookBox", folder: str, request: httpx.Request, as_json: AsJson
) -> httpx.Response:
    params = request.url.params
    token = params.get("$deltatoken") or params.get("$skiptoken")
    if token is None:
        since, _ = _bounds(params.get("$filter", ""))
        at = since.isoformat() if since is not None else None
        step = _Round(folder, box.delta_era, at, params.get("$select", ""), synced=0)
    else:
        step = _Round(**json.loads(base64.urlsafe_b64decode(token)))
        if step.era != box.delta_era or step.folder != folder:
            return _error(410, "syncStateNotFound", "The sync state is no longer available.")
    upto = step.upto if step.upto is not None else len(box.arrived)
    since = datetime.fromisoformat(step.since) if step.since is not None else None
    changed = sorted(
        (
            mail
            for mail in box.mail
            if mail.folder == folder
            and step.synced < box.arrived[mail.message_id] <= upto
            and (since is None or _at(mail) >= since)
        ),
        key=lambda mail: box.arrived[mail.message_id],
    )
    sized = _PAGE_SIZE.search(request.headers.get("prefer", ""))
    size = int(sized[1]) if sized else 10
    page: Json = {
        "value": [_selected(as_json(m), step.select) for m in changed[step.skip :][:size]]
    }
    if step.skip + size < len(changed):
        page["@odata.nextLink"] = _link(replace(step, upto=upto, skip=step.skip + size), "skip")
    else:
        page["@odata.deltaLink"] = _link(replace(step, synced=upto, upto=None, skip=0), "delta")
    return httpx.Response(200, json=page)


def _one(
    box: "OutlookBox", message_id: str, request: httpx.Request, as_json: AsJson
) -> httpx.Response:
    found = next((mail for mail in box.mail if mail.message_id == message_id), None)
    if found is None:
        return _error(404, "ErrorItemNotFound", "The specified object was not found in the store.")
    return httpx.Response(
        200, json=_selected(as_json(found), request.url.params.get("$select", ""))
    )


def _link(step: _Round, kind: str) -> str:
    token = base64.urlsafe_b64encode(json.dumps(asdict(step)).encode()).decode()
    return f"{_GRAPH}/me/mailFolders/{step.folder}/messages/delta?${kind}token={token}"


def _selected(message: Json, select: str) -> Json:
    if not select:
        return {k: v for k, v in message.items() if k != "internetMessageHeaders"}
    fields = {"id", *select.split(",")}
    return {k: v for k, v in message.items() if k in fields}


def _bounds(expression: str) -> tuple[datetime | None, datetime | None]:
    bounds = {op: datetime.fromisoformat(value) for op, value in _BOUND.findall(expression)}
    return bounds.get("ge"), bounds.get("lt")


def _at(mail: "OutlookMail") -> datetime:
    return datetime.fromisoformat(mail.received)


def _error(status: int, code: str, message: str) -> httpx.Response:
    return httpx.Response(status, json={"error": {"code": code, "message": message}})
