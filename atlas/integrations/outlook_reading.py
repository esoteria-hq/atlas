"""Reading Outlook mail into the Rolodex over Microsoft Graph, headers only: a folder's messages
received within a time window, newest first, a page at a time; a delta link for a folder as of
now, and a page of what changed there since one; one message by id; and the account's own
addresses. Every id is immutable (`Prefer: IdType="ImmutableId"`), so a message keeps its id
from draft to Sent Items and across folders."""

from dataclasses import dataclass
from datetime import UTC, datetime
from typing import Any, cast

import httpx

from atlas.integrations import graph_pages
from atlas.integrations.errors import ProviderError, provider_error
from atlas.integrations.mail_types import MailAddress, MailHeaders, service_reason
from atlas.integrations.url_parts import segment

type Json = dict[str, Any]

# The well-known folders reading reads: what the user received, and what they sent.
FOLDERS = ("inbox", "sentitems")
# What reading takes of a message: who, when, subject, the conversation, the RFC Message-ID, and
# the internet headers (for those that mark bulk and automatic mail).
_FIELDS = (
    "id,internetMessageId,conversationId,receivedDateTime,subject,from,toRecipients,"
    "ccRecipients,bccRecipients,isDraft,internetMessageHeaders"
)
FIELDS = _FIELDS


@dataclass(frozen=True)
class Changes:
    """One page of what changed in a folder since a delta link."""

    messages: list[MailHeaders]
    # The next page's link; None after the last, which gives the folder's new delta link.
    next_link: str | None
    delta_link: str | None


async def messages_between(
    http: httpx.AsyncClient,
    access_token: str,
    folder: str,
    *,
    since: int,
    before: int | None,
    link: str | None,
) -> tuple[list[MailHeaders], str | None]:
    """One page of the folder's messages received from `since` to before `before` (Unix
    seconds; None: no end), newest first, and the next page's link (None after the last);
    `link` is the page before's. Raises ProviderError."""
    if link is not None:
        found = await graph_pages.get(http, access_token, link)
    else:
        within = f"receivedDateTime ge {_moment(since)}"
        if before is not None:
            within += f" and receivedDateTime lt {_moment(before)}"
        params = {
            "$filter": within,
            "$orderby": "receivedDateTime desc",
            "$select": _FIELDS,
            "$top": graph_pages.PAGE,
        }
        found = await graph_pages.get(
            http, access_token, f"/me/mailFolders/{folder}/messages", params
        )
    return _headers_of(found), _next(found)


async def delta_link(http: httpx.AsyncClient, access_token: str, folder: str, *, since: int) -> str:
    """A delta link for the folder's messages received from `since` (Unix seconds) on, as of
    now: what arrives after it is what changed since it. Raises ProviderError."""
    params = {"$filter": f"receivedDateTime ge {_moment(since)}", "$select": _FIELDS}
    found = await graph_pages.get(
        http, access_token, f"/me/mailFolders/{folder}/messages/delta", params
    )
    while (link := _next(found)) is not None:
        found = await graph_pages.get(http, access_token, link)
    return str(found["@odata.deltaLink"])


async def changes(http: httpx.AsyncClient, access_token: str, link: str) -> Changes | None:
    """One page of the messages added to or changed in a folder since a delta link (or from a
    page's next link), headers only; None when Graph no longer honours the link. Raises
    ProviderError."""
    response = await graph_pages.fetch(http, access_token, link, None)
    if graph_pages.sync_lost(response):
        return None
    if response.is_error:
        raise provider_error("Microsoft", response)
    found: Json = response.json()
    delta = found.get("@odata.deltaLink")
    return Changes(_headers_of(found), _next(found), str(delta) if delta else None)


async def message(
    http: httpx.AsyncClient, access_token: str, message_id: str
) -> MailHeaders | None:
    """A message's headers by its immutable id; None for a draft or one that is gone. Raises
    ProviderError."""
    try:
        found = await graph_pages.get(
            http, access_token, f"/me/messages/{segment(message_id)}", {"$select": _FIELDS}
        )
    except ProviderError as error:
        if error.kind == "not_found":
            return None
        raise
    return _headers(found)


async def own_addresses(http: httpx.AsyncClient, access_token: str, account: str) -> list[str]:
    """The account's address and its other SMTP addresses (Graph's proxyAddresses). Raises
    ProviderError."""
    me = await graph_pages.get(http, access_token, "/me", {"$select": "proxyAddresses"})
    proxies = cast(list[object], me.get("proxyAddresses") or [])
    others = [
        str(address).partition(":")[2].lower()
        for address in proxies
        if str(address).lower().startswith("smtp:")
    ]
    return list(dict.fromkeys([account.lower(), *others]))


def _headers_of(found: Json) -> list[MailHeaders]:
    read = (_headers(message) for message in found.get("value", []))
    return [headers for headers in read if headers is not None]


def _headers(message: Json) -> MailHeaders | None:
    if "@removed" in message or message.get("isDraft"):
        return None
    internet = cast(list[Json], message.get("internetMessageHeaders") or [])
    named = {
        str(header.get("name", "")).lower(): str(header.get("value", "")) for header in internet
    }
    # The topmost is Exchange's own; a sender can forge those below.
    checked = next(
        (
            str(h.get("value", ""))
            for h in internet
            if str(h.get("name", "")).lower() == "authentication-results"
        ),
        "",
    )
    senders = _addresses([message.get("from")])
    return MailHeaders(
        provider_id=str(message["id"]),
        message_id=str(message.get("internetMessageId") or "").strip(),
        thread_id=str(message.get("conversationId") or ""),
        received=received_seconds(str(message.get("receivedDateTime") or "")),
        subject=str(message.get("subject") or ""),
        sender=senders[0] if senders else None,
        to=_addresses(message.get("toRecipients")),
        cc=_addresses(message.get("ccRecipients")),
        bcc=_addresses(message.get("bccRecipients")),
        list_unsubscribe=named.get("list-unsubscribe", ""),
        list_id=named.get("list-id", ""),
        precedence=named.get("precedence", ""),
        auto_submitted=named.get("auto-submitted", ""),
        service_reason=service_reason(named),
        authentication_results=checked,
    )


def _addresses(recipients: object) -> tuple[MailAddress, ...]:
    found: list[MailAddress] = []
    for recipient in cast(list[object], recipients or []):
        if not isinstance(recipient, dict):
            continue
        email = cast(Json, cast(Json, recipient).get("emailAddress") or {})
        address, name = str(email.get("address") or ""), str(email.get("name") or "")
        if "@" in address:
            # Graph gives the address as the name when it knows none.
            found.append(MailAddress(address, "" if name.lower() == address.lower() else name))
    return tuple(found)


def _next(found: Json) -> str | None:
    link = found.get("@odata.nextLink")
    return str(link) if link else None


def _moment(seconds: int) -> str:
    return datetime.fromtimestamp(seconds, UTC).strftime("%Y-%m-%dT%H:%M:%SZ")


def received_seconds(moment: str) -> float:
    """Graph's `receivedDateTime` as a Unix time; 0 for what isn't one."""
    try:
        return datetime.fromisoformat(moment).timestamp()
    except ValueError:
        return 0.0
