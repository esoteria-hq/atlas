"""Atlas mailboxes over /ws (ws.HANDLERS takes them from ATLAS_MAILBOX_ANSWERS):
`atlas_mailbox.list`, the rep's Atlas mailboxes as Settings → Account lists them
(`store.atlas_mailboxes`), and `approval.quote_months`, a waiting Quote card's months for its Atlas
mailboxes, priced again by `approvals.mailbox_quotes.with_months` (a renewal quote's by
`approvals.mailbox_renewals.with_months`) and kept on the card in place; every client then hears
the card as approval.update."""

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
from atlas.api.contracts.registry_atlas_mailboxes import APPROVAL_QUOTE_MONTHS, ATLAS_MAILBOX_LIST
from atlas.api.contracts.rpc import RpcErrorCode
from atlas.api.method_answers import after_the_answer, answered_by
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
    answered_by(ATLAS_MAILBOX_LIST, listing),
    answered_by(APPROVAL_QUOTE_MONTHS, months),
)
