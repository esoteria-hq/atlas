"""The user's own figure for a card over /ws (ws.HANDLERS takes it from CARD_VALUE_ANSWERS):
`approval.value` keeps it in place of Atlas's, both the figure kept with the card
(`approvals.card_worth.say`) and its benefit's (`financial_corrections.say`, which the card's tag
reads), and as the amount of the deal the card is on, on its Rolodex page
(`card_worth.onto_the_deal`), answers with the card as it now reads, and then every client hears
the card as approval.update."""

from __future__ import annotations

from functools import partial
from typing import TYPE_CHECKING

from atlas.api.card_views import card_viewed
from atlas.api.contracts.approvals import ApprovalValueParams, ApprovalValueResult
from atlas.api.contracts.registry_worth import APPROVAL_VALUE
from atlas.api.contracts.rpc import RpcErrorCode
from atlas.api.method_answers import after_the_answer, answered_by
from atlas.api.rpc_errors import RpcError
from atlas.approvals import card_worth
from atlas.store import financial_corrections
from atlas.store.approvals import find_card
from atlas.store.db import transaction

if TYPE_CHECKING:
    from atlas.api.ws import RpcConnection


async def value(connection: RpcConnection, params: ApprovalValueParams) -> ApprovalValueResult:
    database = connection.database
    card = find_card(database, params.approval_id)
    if card is None:
        raise RpcError(RpcErrorCode.INVALID_PARAMS, f"No approval card '{params.approval_id}'.")
    now = connection.accounts.clock().timestamp()
    try:
        # One change: the figure kept with the card (its value, the month's tally) and the
        # benefit's figure its tag, Home and What Atlas did read.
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
    # The deal's page says the user's figure too, once the stores have it: a page that can't take
    # it never undoes the figure.
    if said is not None:
        card_worth.onto_the_deal(said, now=now)
    after_the_answer(partial(connection.accounts.desk.published, card))
    return ApprovalValueResult(card=card_viewed(database, card, now=now))


CARD_VALUE_ANSWERS = (answered_by(APPROVAL_VALUE, value),)
