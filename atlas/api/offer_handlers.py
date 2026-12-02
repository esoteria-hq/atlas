"""Find a time's offer and a meeting's link email: JSON-RPC handlers. Each answers with the card it
drafted, then every client hears of it as approval.request, as of a card a chat proposed."""

from __future__ import annotations

from typing import TYPE_CHECKING

from atlas.api import calendar_offers
from atlas.api.contracts.calendar_offers import (
    CalendarOfferParams,
    CalendarOfferResult,
    CalendarSendLinkParams,
    CalendarSendLinkResult,
)
from atlas.api.contracts.registry_offers import CALENDAR_OFFER, CALENDAR_SEND_LINK
from atlas.api.contracts.rpc import RpcErrorCode
from atlas.api.meeting_handlers import announced, using
from atlas.api.method_answers import answered_by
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
    answered_by(CALENDAR_OFFER, calendar_offer),
    answered_by(CALENDAR_SEND_LINK, calendar_send_link),
)
