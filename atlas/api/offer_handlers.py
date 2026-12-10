"""Find a time's offer and a meeting's link email: JSON-RPC handlers."""

from __future__ import annotations

from typing import TYPE_CHECKING

from atlas.api import calendar_offers
from atlas.api.contracts.calendar_offers import (
    CalendarOfferParams,
    CalendarOfferResult,
    CalendarSendLinkParams,
    CalendarSendLinkResult,
)
from atlas.api.contracts.rpc import RpcErrorCode
from atlas.api.meeting_handlers import announced, using
from atlas.api.method_answers import rpc
from atlas.api.rpc_errors import RpcError

if TYPE_CHECKING:
    from atlas.api.ws import RpcConnection


async def calendar_offer(
    connection: RpcConnection, params: CalendarOfferParams
) -> CalendarOfferResult:
    try:
        offer, card = await calendar_offers.offer(
            using(connection), connection.accounts.side_model, params
        )
    except ValueError as error:
        raise RpcError(RpcErrorCode.INVALID_PARAMS, str(error)) from error
    return CalendarOfferResult(offer_id=offer.id, card=announced(connection, card))


async def calendar_send_link(
    connection: RpcConnection, params: CalendarSendLinkParams
) -> CalendarSendLinkResult:
    try:
        card = await calendar_offers.send_link(using(connection), params)
    except ValueError as error:
        raise RpcError(RpcErrorCode.INVALID_PARAMS, str(error)) from error
    return CalendarSendLinkResult(card=announced(connection, card))


OFFER_ANSWERS = (
    rpc(
        "calendar.offer",
        calendar_offer,
        (
            "Draft the email offering two or three times as a card on Approvals, and follow its"
            " thread once it goes: when a guest's reply picks a time, a card to book it with a"
            " call link waits on Approvals. Followed for 14 days; nothing is sent or booked"
            " without the user's yes. Refused (invalid params) for a time already past, a guest"
            " left out of every draft, or an account that can't send mail or hold the calendar."
        ),
    ),
    rpc(
        "calendar.send_link",
        calendar_send_link,
        (
            "Draft the email with a meeting's join link to the people picked, as a card on"
            " Approvals. Refused (invalid params) for an unknown meeting, one with no link, or"
            " a person left out of every draft."
        ),
    ),
)
