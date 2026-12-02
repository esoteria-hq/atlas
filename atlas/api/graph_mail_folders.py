"""Graph mail catch-up across the user's folders, excluding junk, deleted mail and drafts.

These positions belong to proactivity; the Rolodex retains its own Inbox/Sent positions.
Folder discovery happens only during a notice or a startup catch-up, never on a timer.
"""

import json
from dataclasses import dataclass
from datetime import UTC, datetime
from typing import Any, cast
from urllib.parse import urlencode

from atlas.connections.reach import Reach
from atlas.integrations import graph_pages, outlook_reading
from atlas.integrations.errors import ProviderError
from atlas.integrations.mail_types import MailChanges, MailPage
from atlas.integrations.url_parts import segment

_EXCLUDED = ("junkemail", "deleteditems", "drafts")


async def folders(reach: Reach) -> list[str]:
    excluded = await _excluded(reach)
    found: list[str] = []
    pending = ["/me/mailFolders"]
    seen: set[str] = set()
    while pending:
        where = pending.pop(0)
        if where in seen:
            raise ValueError("Microsoft repeated a mail folder page.")
        seen.add(where)
        page = await _get(
            reach,
            where,
            {"$top": 100, "$select": "id,childFolderCount"} if where.startswith("/") else None,
        )
        for item in page.get("value", []):
            identifier = str(item.get("id") or "")
            if not identifier or identifier in excluded:
                continue
            found.append(identifier)
            if item.get("childFolderCount"):
                pending.append("/me/mailFolders/" + segment(identifier) + "/childFolders")
        if page.get("@odata.nextLink"):
            pending.append(str(page["@odata.nextLink"]))
    return list(dict.fromkeys(found))


@dataclass(frozen=True)
class Ignored:
    """Mail reading passes over, and why: "draft", "junk", "trash" (the bin), or "gone" (deleted
    before it was read, nothing to record); who sent it, its subject and thread, from metadata."""

    reason: str
    subject: str = ""
    sender: str = ""
    received: float = 0.0
    thread: str = ""


# What each excluded folder's mail is, read as Passed over.
_REASON_OF = {"junkemail": "junk", "deleteditems": "trash", "drafts": "draft"}


async def ignored(reach: Reach, resource: str) -> Ignored | None:
    """Read metadata only before any body: drafts and mail in excluded folders or their
    descendants never start an investigation, including a callback racing a move. None for mail
    to read."""
    try:
        message = await _get(
            reach,
            "/" + resource,
            {"$select": "id,isDraft,parentFolderId,subject,from,receivedDateTime,conversationId"},
        )
    except ProviderError as error:
        if error.kind == "not_found":
            return Ignored("gone")
        raise
    if message.get("isDraft"):
        return _ignored("draft", message)
    folder = str(message.get("parentFolderId") or "")
    if not folder:
        return None
    excluded = await _excluded(reach)
    seen: set[str] = set()
    while folder:
        if folder in excluded:
            return _ignored(_REASON_OF[excluded[folder]], message)
        if folder in seen:
            raise ProviderError("failed", "Microsoft repeated a mail folder ancestor.")
        seen.add(folder)
        parent = await _get(
            reach, "/me/mailFolders/" + segment(folder), {"$select": "parentFolderId"}
        )
        folder = str(parent.get("parentFolderId") or "")
    return None


def _ignored(reason: str, message: dict[str, Any]) -> Ignored:
    sent_by = cast(dict[str, Any], message.get("from") or {})
    sender = cast(dict[str, Any], sent_by.get("emailAddress") or {})
    received = str(message.get("receivedDateTime") or "")
    return Ignored(
        reason,
        str(message.get("subject") or ""),
        str(sender.get("address") or ""),
        datetime.fromisoformat(received.replace("Z", "+00:00")).timestamp() if received else 0.0,
        str(message.get("conversationId") or ""),
    )


async def _excluded(reach: Reach) -> dict[str, str]:
    """Each excluded folder's id, with its well-known name."""
    return {
        str((await _get(reach, "/me/mailFolders/" + name, {"$select": "id"}))["id"]): name
        for name in _EXCLUDED
    }


async def marker(reach: Reach) -> str:
    links = {}
    for folder in await folders(reach):
        links[folder] = await reach.call(
            lambda token, folder=folder: outlook_reading.delta_link(
                reach.http, token, segment(folder), since=int(reach.now()) - 300
            )
        )
    return json.dumps(links)


async def changes(
    reach: Reach, saved: str, *, cursor: str | None, since: float
) -> MailChanges | None:
    links: dict[str, str] = json.loads(saved)
    at: dict[str, Any] = json.loads(cursor) if cursor else {}
    if at and "remaining" not in at:
        done = at.get("done", {})
        remaining = [folder for folder in links if folder not in done]
        at = {"remaining": remaining, "done": done, "links": links, "next": at.get("link")}
    if not at:
        current = await folders(reach)
        links = {folder: link for folder, link in links.items() if folder in current}
        for folder in current:
            if folder not in links:
                query = urlencode(
                    {"$filter": "receivedDateTime ge " + _moment(since), "$select": "id,isDraft"}
                )
                links[folder] = "/me/mailFolders/" + segment(folder) + "/messages/delta?" + query
        at = {"remaining": list(links), "done": {}, "links": links}
    remaining: list[str] = at["remaining"]
    if not remaining:
        return MailChanges([], None, json.dumps(at["done"]))
    folder = remaining[0]
    try:
        page = await reach.call(
            lambda token: outlook_reading.changes(
                reach.http, token, at.get("next") or at["links"][folder]
            )
        )
    except ProviderError as error:
        if error.kind != "not_found":
            raise
        at["remaining"] = remaining[1:]
        at["links"].pop(folder, None)
        at["done"].pop(folder, None)
        at.pop("next", None)
        more = bool(at["remaining"])
        return MailChanges(
            [], json.dumps(at) if more else None, None if more else json.dumps(at["done"])
        )
    if page is None:
        return None
    if page.next_link:
        at["next"] = page.next_link
    else:
        at["done"][folder] = page.delta_link
        at["remaining"] = remaining[1:]
        at.pop("next", None)
    more = bool(at["remaining"])
    return MailChanges(
        page.messages, json.dumps(at) if more else None, None if more else json.dumps(at["done"])
    )


async def page(reach: Reach, *, after: float, before: float, cursor: str | None) -> MailPage:
    parsed: Any = json.loads(cursor) if cursor else None
    at: dict[str, Any] = (
        cast(dict[str, Any], parsed)
        if isinstance(parsed, dict)
        else {"remaining": await folders(reach), "next": None}
    )
    if not at["remaining"]:
        return MailPage([], None)
    folder = at["remaining"][0]
    try:
        messages, next_link = await reach.call(
            lambda token: outlook_reading.messages_between(
                reach.http,
                token,
                segment(folder),
                since=int(after),
                before=int(before),
                link=at["next"],
            )
        )
    except ProviderError as error:
        if error.kind != "not_found":
            raise
        messages, next_link = [], None
    at["next"] = next_link
    if next_link is None:
        at["remaining"] = at["remaining"][1:]
    return MailPage(messages, json.dumps(at) if at["remaining"] else None)


async def _get(reach: Reach, path: str, params: dict[str, Any] | None) -> dict[str, Any]:
    return await reach.call(lambda token: graph_pages.get(reach.http, token, path, params))


def _moment(seconds: float) -> str:
    return datetime.fromtimestamp(seconds, UTC).strftime("%Y-%m-%dT%H:%M:%SZ")
