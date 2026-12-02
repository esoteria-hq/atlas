"""Link's spend requests, as the rep (`.scratch/finance-connections/catalogue.md`, Link, buy calls):
one made for a purchase, which Link sends to the rep's phone to Allow or Deny; its status as Link
has it; the one-time card Link hands over once the rep allowed it; and cancelling it.

The one-time card goes straight from Link's answer into a `OneTimeCard`, held in memory only
(docs/adr/2026-10-12-card-numbers-go-from-the-server-to-the-checkout-never-to-the-model.md): its
number and security code are never returned as data, logged or put in an error, whatever Link
answered.
"""

from dataclasses import dataclass
from typing import Any, cast
from urllib.parse import quote

from atlas.connections.clients import Line
from atlas.integrations import link
from atlas.integrations.cloud_computer_checkout import BillingAddress, OneTimeCard
from atlas.integrations.errors import ProviderError
from atlas.integrations.finance_api import Request

type Json = dict[str, Any]

# Link's statuses of a spend request while it waits for the rep.
WAITING = frozenset({"created", "pending_approval", "requires_action"})
_CREATE = "POST /spend_requests"


@dataclass(frozen=True)
class SpendRequest:
    """A spend request as Link has it now: its id, status and Link's words about it."""

    id: str
    status: str
    details: str = ""


@dataclass(frozen=True)
class Handed:
    """The one-time card Link handed over, and until when it works (Link's words)."""

    card: OneTimeCard
    valid_until: str


async def create(reach: Line, asked: Json, *, once: str) -> SpendRequest:
    """Make the spend request `asked` (Link's own fields), keyed `once` (the purchase card's id),
    so a request sent again makes none. Raises ProviderError in Link's words, httpx errors when
    Link doesn't answer."""
    body = {**asked, "idempotency_key": once}
    await reach.keep_within(link.LIMITS, _CREATE)
    answer = await _send(reach, Request("POST", "/spend_requests", body, _CREATE))
    return _spend_request(answer)


async def status(reach: Line, spend_request_id: str) -> SpendRequest:
    """The spend request as Link has it now. Raises ProviderError, httpx errors."""
    path = f"/spend_requests/{quote(spend_request_id, safe='')}"
    return _spend_request(await _send(reach, Request("GET", path, {}, "GET /spend_requests")))


async def cancel(reach: Line, spend_request_id: str) -> None:
    """Cancel the spend request, so a late Allow pays nothing. Raises ProviderError, httpx
    errors."""
    path = f"/spend_requests/{quote(spend_request_id, safe='')}/cancel"
    await _send(reach, Request("POST", path, {}, "POST /spend_requests/cancel"))


async def one_time_card(reach: Line, spend_request_id: str) -> Handed:
    """The one-time card of a spend request the rep allowed, in memory only. Raises ProviderError
    (never holding the card's details), httpx errors."""
    path = f"/spend_requests/{quote(spend_request_id, safe='')}"
    asked = Request("GET", path, {"include": "card"}, "GET /spend_requests")
    answer = await _send(reach, asked)
    try:
        return _handed(cast(Json, answer["card"]))
    except (KeyError, TypeError, ValueError, AttributeError):
        # Never the error's own words: they could quote what Link sent.
        raise ProviderError("failed", "Link's one-time card couldn't be read.") from None
    finally:
        answer.clear()


def _handed(card: Json) -> Handed:
    found = card.get("billing_address")
    given = cast(Json, found) if isinstance(found, dict) else None
    billing = None
    if given is not None:
        billing = BillingAddress(
            line1=str(given.get("line1") or ""),
            line2=str(given.get("line2") or ""),
            city=str(given.get("city") or ""),
            region=str(given.get("state") or ""),
            postal_code=str(given.get("postal_code") or ""),
            country=str(given.get("country") or ""),
        )
    number, cvc = card["number"], card["cvc"]
    if not isinstance(number, str) or not isinstance(cvc, str) or not number or not cvc:
        raise ValueError("no card")
    one_time = OneTimeCard(
        number=number,
        cvc=cvc,
        expiry_month=int(card["exp_month"]),
        expiry_year=int(card["exp_year"]),
        name=str(given.get("name") or "") if given is not None else "",
        billing_address=billing,
    )
    return Handed(one_time, str(card.get("valid_until") or ""))


async def _send(reach: Line, request: Request) -> Json:
    http = reach.http
    return await reach.call(lambda token: link.send(http, token, request, once=None))


def _spend_request(answer: Json) -> SpendRequest:
    found = answer.get("id")
    if not isinstance(found, str) or not found:
        raise ProviderError("failed", "Link didn't say which spend request it made.")
    details = answer.get("status_details")
    words = (
        str(cast(Json, details).get("message") or "")
        if isinstance(details, dict)
        else str(details or "")
    )
    return SpendRequest(found, str(answer.get("status") or ""), words.strip())
