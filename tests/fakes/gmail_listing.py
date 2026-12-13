"""How the fake Gmail lists messages (`tests.fakes.fake_google`): by time within a query's
`after:` and `before:`, by an `rfc822msgid:` (a Message-ID, with or without its angle brackets),
a page at a time; and its history since an id."""

import re
from collections.abc import Callable
from datetime import datetime
from typing import Any
from zoneinfo import ZoneInfo

import httpx

from tests.fakes.google_data import Mail, Mailbox, history_record, rfc_id_of

type Json = dict[str, Any]


def in_window(query: str) -> Callable[[Mail], bool]:
    """Whether a message falls within the query's `after:` and `before:`. A date "is
    interpreted as midnight on that date in the PST timezone" (Gmail's filtering guide); seconds
    are exact."""
    after = [_seconds(found) for found in re.findall(r"\bafter:([\d/]+)", query)]
    before = [_seconds(found) for found in re.findall(r"\bbefore:([\d/]+)", query)]
    return lambda mail: (
        all(mail.received / 1000 >= floor for floor in after)
        and all(mail.received / 1000 < ceiling for ceiling in before)
    )


def _seconds(written: str) -> float:
    if "/" not in written:
        return int(written)
    day = datetime.strptime(written, "%Y/%m/%d").replace(tzinfo=ZoneInfo("America/Los_Angeles"))
    return day.timestamp()


def message_page(mailbox: Mailbox, params: httpx.QueryParams) -> Json:
    """One page of Gmail's message list: newest first, within the query's `after:` and
    `before:` (Unix seconds) and of its `rfc822msgid:`, `maxResults` long, `pageToken` being where
    the page starts."""
    query = params.get("q", "")
    within = in_window(query)
    rfc_ids = {f"<{found.strip('<>')}>" for found in re.findall(r"\brfc822msgid:(\S+)", query)}
    listed = [
        (message_id, mail)
        for message_id, mail in mailbox.messages()
        if within(mail)
        and all(rfc_id_of(mail, message_id) == wanted for wanted in rfc_ids)
        and (mailbox.searched_until is None or mail.received <= mailbox.searched_until)
    ]
    start, size = int(params.get("pageToken", "0")), int(params.get("maxResults", "100"))
    page: Json = {
        "messages": [
            {"id": message_id, "threadId": mail.thread_id}
            for message_id, mail in listed[start : start + size]
        ],
        "resultSizeEstimate": len(listed),
    }
    if start + size < len(listed):
        page["nextPageToken"] = str(start + size)
    return page


def history_page(mailbox: Mailbox, params: httpx.QueryParams) -> httpx.Response:
    """One page of Gmail's history since `startHistoryId`: each message added after it, oldest
    first, `maxResults` records long, with the mailbox's history id now; 404 for an id older
    than the history Gmail keeps."""
    since = int(params["startHistoryId"])
    if since < mailbox.history_kept_since:
        return _error(404, "notFound", "Requested entity was not found.")
    added = [(history_id, message_id)
             for history_id, message_id in mailbox.history if history_id > since]  # fmt: skip
    start, size = int(params.get("pageToken", "0")), int(params.get("maxResults", "100"))
    records = [history_record(mailbox, history_id, message_id)
               for history_id, message_id in added[start : start + size]]  # fmt: skip
    page: Json = {"historyId": mailbox.history_id}
    if records:
        page["history"] = records
    if start + size < len(added):
        page["nextPageToken"] = str(start + size)
    return httpx.Response(200, json=page)


def _error(status: int, reason: str, message: str) -> httpx.Response:
    body = {"error": {"code": status, "message": message, "errors": [{"reason": reason}]}}
    return httpx.Response(status, json=body)


def _top_fields(fields: str) -> list[str]:
    names: list[str] = []
    depth = 0
    start = 0
    for index, char in enumerate(fields):
        if char == "(":
            depth += 1
        elif char == ")":
            depth = max(0, depth - 1)
        elif char == "," and depth == 0:
            names.append(fields[start:index])
            start = index + 1
    names.append(fields[start:])
    return [part.split("(")[0].split("/")[0].strip() for part in names if part.strip()]


def gmail_masked(payload: Json, fields: str | None) -> httpx.Response:
    """Return 0 bytes when a Discovery `fields` mask strips every populated key, as Gmail does."""
    if not fields:
        return httpx.Response(200, json=payload)
    requested = set(_top_fields(fields))
    kept = {key: value for key, value in payload.items() if key in requested and value != []}
    if not kept:
        return httpx.Response(200, content=b"")
    return httpx.Response(200, json=kept)
