"""Atlas mailboxes on the wire: the rep's Atlas mailboxes as Settings → Account lists them
(`atlas_mailbox.list`), and the months a waiting Quote card keeps its Atlas mailboxes for
(`approval.quote_months`, the card's 1, 3 and 12 buttons). Atlas's suppliers are never named."""

from typing import Literal

from pydantic import BaseModel, ConfigDict, Field

from atlas.api.contracts.approvals import ApprovalCard
from atlas.api.contracts.request_keys import Keyed

# ordered: bought, getting ready to send; ready: sending; ending: its end is near, not renewed;
# ended.
type AtlasMailboxState = Literal["ordered", "ready", "ending", "ended"]


class AtlasMailboxListParams(BaseModel):
    model_config = ConfigDict(extra="forbid")


class AtlasMailbox(BaseModel):
    """One Atlas mailbox: address, domain, order, months paid for, when they end and its state.

    `ends_at` is in seconds since the epoch."""

    model_config = ConfigDict(extra="forbid")
    address: str
    domain: str
    order_id: str
    months: int
    ends_at: float
    state: AtlasMailboxState


class AtlasMailboxList(BaseModel):
    """Every Atlas mailbox of the rep's, the soonest to end first."""

    model_config = ConfigDict(extra="forbid")
    mailboxes: list[AtlasMailbox]


class QuoteMonthsParams(Keyed):
    """How many months a waiting Quote card keeps its Atlas mailboxes for."""

    model_config = ConfigDict(extra="forbid")
    approval_id: str
    expected_revision: int = Field(default=1, ge=1)
    months: int = Field(gt=0)


class QuoteMonthsResult(BaseModel):
    """The card with its Atlas mailboxes for those months, priced again and still waiting."""

    model_config = ConfigDict(extra="forbid")
    card: ApprovalCard
