"""Atlas mailboxes' RPC descriptors: Settings → Account's list of them, and a waiting Quote card's
months for them."""

from atlas.api.contracts.atlas_mailboxes import (
    AtlasMailboxList,
    AtlasMailboxListParams,
    QuoteMonthsParams,
    QuoteMonthsResult,
)
from atlas.api.contracts.registry_types import MethodContract

ATLAS_MAILBOX_LIST = MethodContract(
    "atlas_mailbox.list",
    AtlasMailboxListParams,
    AtlasMailboxList,
    "The user's Atlas mailboxes, the soonest to end first: each one's address, domain, the"
    " order that bought it, the months paid for, when they end and its state (ordered,"
    " ready, ending, ended).",
)
APPROVAL_QUOTE_MONTHS = MethodContract(
    "approval.quote_months",
    QuoteMonthsParams,
    QuoteMonthsResult,
    "Keep a waiting Quote card's Atlas mailboxes for `months` (the card's 1, 3 and 12"
    " buttons): the engine prices its mailboxes and domains for them and the total again, at"
    " the price it checked; the card answers still waiting and approval.update follows. A card"
    " that buys no Atlas mailboxes, months out of range or an unknown card is refused (invalid"
    " params); a decided card is refused (already decided).",
)

ATLAS_MAILBOX_METHODS = (
    ATLAS_MAILBOX_LIST,
    APPROVAL_QUOTE_MONTHS,
)
