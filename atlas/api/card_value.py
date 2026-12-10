"""The user's own figure for a card over /ws (`approval.value`), in place of Atlas's."""

from __future__ import annotations

from functools import partial
from typing import TYPE_CHECKING

from atlas.api.card_decisions import ALREADY_DECIDED
from atlas.api.card_views import card_viewed
from atlas.api.contracts.approvals import ApprovalValueParams, ApprovalValueResult
from atlas.api.contracts.rpc import RpcErrorCode
from atlas.api.method_answers import after_the_answer, rpc
from atlas.api.rpc_errors import RpcError
from atlas.approvals import card_worth
from atlas.store import financial_corrections
from atlas.store.approvals import Card, find_card
from atlas.store.db import transaction

if TYPE_CHECKING:
    from atlas.api.ws import RpcConnection


async def value(connection: RpcConnection, params: ApprovalValueParams) -> ApprovalValueResult:
    database = connection.database
    card = find_card(database, params.approval_id)
    if card is None:
        raise RpcError(RpcErrorCode.INVALID_PARAMS, f"No approval card '{params.approval_id}'.")
    now = connection.accounts.clock().timestamp()
    if params.amount_cents is None:
        return _forget(connection, card, now=now)
    try:
        with transaction(database):
            said = card_worth.say(
                database,
                card,
                params.amount_cents,
                currency=params.currency,
                book=params.book,
                now=now,
            )
            financial_corrections.say(
                database,
                "approval:" + card.id,
                params.amount_cents,
                params.currency,
                params.book,
                now,
            )
    except (card_worth.FigureRefused, ValueError) as error:
        raise RpcError(RpcErrorCode.INVALID_PARAMS, str(error)) from error
    if said is not None:
        card_worth.onto_the_deal(database, said, now=now)
    after_the_answer(partial(connection.accounts.desk.published, card))
    return ApprovalValueResult(card=card_viewed(database, card, now=now))


def _forget(connection: RpcConnection, card: Card, *, now: float) -> ApprovalValueResult:
    if card.status != "pending":
        raise RpcError(RpcErrorCode.ALREADY_DECIDED, ALREADY_DECIDED)
    try:
        again = card_worth.forget(connection.database, card, now=now)
    except card_worth.FigureRefused as error:
        raise RpcError(RpcErrorCode.INVALID_PARAMS, str(error)) from error
    for each in (card, *again):
        after_the_answer(partial(connection.accounts.desk.published, each))
    return ApprovalValueResult(card=card_viewed(connection.database, card, now=now))


CARD_VALUE_ANSWERS = (
    rpc(
        "approval.value",
        value,
        (
            "The user's own figure for a card, typed or spoken (\"it's worth 30k\"): it"
            " replaces Atlas's wherever the card's worth is read (the card, the month's tally,"
            ' a routine\'s worth), marked by "rep" and "You said". On a card with a deal it is'
            " that deal's amount, so the month still counts the deal once; on one without, it"
            " counts on its own. A null amount forgets it and Atlas's figure is the card's"
            " again. Every client hears the card as approval.update. Refused (invalid params)"
            " for an unknown card and a payment."
        ),
    ),
)
