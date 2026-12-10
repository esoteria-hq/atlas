"""Atlas mailboxes over /ws: `atlas_mailbox.list` and a Quote card's `approval.quote_months`."""

from __future__ import annotations

from functools import partial
from typing import TYPE_CHECKING

from atlas.api.card_views import card_viewed
from atlas.api.contracts.atlas_mailboxes import (
    AtlasMailbox,
    AtlasMailboxList,
    AtlasMailboxListParams,
    QuoteMonthsParams,
    QuoteMonthsResult,
)
from atlas.api.contracts.rpc import RpcErrorCode
from atlas.api.method_answers import after_the_answer, rpc
from atlas.api.rpc_errors import RpcError
from atlas.approvals import card_summaries, mailbox_quotes, mailbox_renewals
from atlas.approvals.approvals import (
    AlreadyDecided,
    CardRefused,
    already_decided,
    check_revision,
    waiting_card,
)
from atlas.approvals.sales_quotes import QuoteRefused
from atlas.store import approvals as cards
from atlas.store import atlas_mailboxes

if TYPE_CHECKING:
    from atlas.api.ws import RpcConnection


async def listing(connection: RpcConnection, _: AtlasMailboxListParams) -> AtlasMailboxList:
    return AtlasMailboxList(
        mailboxes=[
            AtlasMailbox(
                address=mailbox.address,
                domain=mailbox.domain,
                order_id=mailbox.order_id,
                months=mailbox.months,
                ends_at=mailbox.ends_at,
                state=mailbox.state,
            )
            for mailbox in atlas_mailboxes.mailboxes(connection.database)
        ]
    )


async def months(connection: RpcConnection, params: QuoteMonthsParams) -> QuoteMonthsResult:
    database = connection.database
    try:
        card = waiting_card(database, params.approval_id)
        check_revision(card, params.expected_revision)
        if card.kind != "sales.quote":
            raise CardRefused("This card buys no Atlas mailboxes.")
        repriced = (
            mailbox_renewals.with_months(card.payload, params.months)
            if card.payload.get("renewing")
            else mailbox_quotes.with_months(card.payload, params.months)
        )
        changed = cards.change_waiting(
            database,
            card.id,
            repriced,
            expected_revision=card.content_revision,
            summary=card_summaries.following(card, repriced),
        )
        if changed is None:
            raise already_decided(database, card.id)
    except AlreadyDecided as error:
        raise RpcError(RpcErrorCode.ALREADY_DECIDED, str(error)) from error
    except (CardRefused, QuoteRefused) as error:
        raise RpcError(RpcErrorCode.INVALID_PARAMS, str(error)) from error
    after_the_answer(partial(connection.accounts.desk.published, changed))
    now = connection.accounts.clock().timestamp()
    return QuoteMonthsResult(card=card_viewed(database, changed, now=now))


ATLAS_MAILBOX_ANSWERS = (
    rpc(
        "atlas_mailbox.list",
        listing,
        (
            "The user's Atlas mailboxes, the soonest to end first: each one's address, domain,"
            " the order that bought it, the months paid for, when they end and its state"
            " (ordered, ready, ending, ended)."
        ),
    ),
    rpc(
        "approval.quote_months",
        months,
        (
            "Keep a waiting Quote card's Atlas mailboxes for `months` (the card's 1, 3 and 12"
            " buttons): the engine prices its mailboxes and domains for them and the total"
            " again, at the price it checked; the card answers still waiting and"
            " approval.update follows. A card that buys no Atlas mailboxes, months out of range"
            " or an unknown card is refused (invalid params); a decided card is refused"
            " (already decided)."
        ),
    ),
)
