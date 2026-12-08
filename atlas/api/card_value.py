"""The user's own figure for a card over /ws (`approval.value`), in place of Atlas's."""

from __future__ import annotations

from functools import partial
from typing import TYPE_CHECKING

from atlas.api.card_decisions import ALREADY_DECIDED
from atlas.api.card_views import card_viewed
from atlas.api.contracts.approvals import ApprovalValueParams, ApprovalValueResult
from atlas.api.contracts.registry_worth import APPROVAL_VALUE
from atlas.api.contracts.rpc import RpcErrorCode
from atlas.api.method_answers import after_the_answer, answered_by
from atlas.api.rolodex_undone import figures_off
from atlas.api.rpc_errors import RpcError
from atlas.approvals import card_worth
from atlas.store import card_worth as kept_worth
from atlas.store import financial_corrections, rolodex_people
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
    if said is not None and (change := card_worth.onto_the_deal(said, now=now)):
        kept_worth.keep_deal_change(database, card.id, change)
    after_the_answer(partial(connection.accounts.desk.published, card))
    return ApprovalValueResult(card=card_viewed(database, card, now=now))


def _forget(connection: RpcConnection, card: Card, *, now: float) -> ApprovalValueResult:
    if card.status != "pending":
        raise RpcError(RpcErrorCode.ALREADY_DECIDED, ALREADY_DECIDED)
    before = rolodex_people.deals()
    try:
        undone = card_worth.forget(connection.database, card, now=now)
    except card_worth.FigureRefused as error:
        raise RpcError(RpcErrorCode.INVALID_PARAMS, str(error)) from error
    if undone:
        figures_off(connection.accounts, connection.database, before, now=now)
    after_the_answer(partial(connection.accounts.desk.published, card))
    return ApprovalValueResult(card=card_viewed(connection.database, card, now=now))


CARD_VALUE_ANSWERS = (answered_by(APPROVAL_VALUE, value),)
