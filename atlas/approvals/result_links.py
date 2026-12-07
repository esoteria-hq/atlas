"""Where the user sees, in its own app, what an approved card did once it went
(`ApprovalCard.link`)."""

import json
import logging
from typing import cast
from urllib.parse import urlsplit

import httpx

from atlas import item_links
from atlas.connections import mail
from atlas.connections.calendar import event
from atlas.connections.reach import Reach
from atlas.integrations.errors import AuthorityChanged, ProviderError
from atlas.store.approvals import JsonObject

logger = logging.getLogger(__name__)

_NO_LINK = (ProviderError, AuthorityChanged, httpx.HTTPError, KeyError, ValueError)
_ADDRESS_FIELDS = ("html_url", "url", "web_url", "webUrl", "permalink", "link")


async def of_email(reach: Reach, message_id: str) -> str | None:
    try:
        return _web(await mail.link(reach, message_id)) if message_id else None
    except _NO_LINK as error:
        logger.warning("no link to a sent email: %s", type(error).__name__)
        return None


async def of_event(reach: Reach, payload: JsonObject, event_id: str) -> str | None:
    """The event a calendar card made, moved or answered, as its calendar links it; None for a
    cancel."""
    if payload.get("action") == "cancel" or not event_id:
        return None
    calendar_id = str(payload.get("calendar_id") or reach.account)
    try:
        return _web((await event(reach, calendar_id, event_id)).link)
    except _NO_LINK as error:
        logger.warning("no link to a calendar event: %s", type(error).__name__)
        return None


def of_crm_record(reach: Reach, payload: JsonObject, record_id: str) -> str | None:
    """The record a CRM card changed, at its CRM; None for any other CRM."""
    account = reach.connection.crm
    if account is None:
        return None
    provider = reach.connection.provider
    where = account.id if provider == "hubspot" else account.address
    kind = str(payload.get("word") or payload.get("subject") or "")
    return _web(item_links.crm_record(provider, where, kind, record_id))


def of_tool_answer(answer: str) -> str | None:
    """The web address of the item a tool's write made or changed: at the answer's top, or on the
    one item it holds (Linear's `{"issue": {"url": …}}`)."""
    try:
        found: object = json.loads(answer)
    except ValueError:
        return None
    if not isinstance(found, dict):
        return None
    top = cast(JsonObject, found)
    items = [top, *(cast(JsonObject, value) for value in top.values() if isinstance(value, dict))]
    for item in items:
        for field in _ADDRESS_FIELDS:
            if link := _web(item.get(field)):
                return link
    return None


def _web(link: object) -> str | None:
    if not isinstance(link, str):
        return None
    parts = urlsplit(link)
    return link if parts.scheme == "https" and parts.hostname else None
