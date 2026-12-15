"""What became of an approval card, as the engine decided it (`ApprovalCard.outcome`)."""

from typing import Annotated, Literal

from pydantic import BaseModel, ConfigDict, Field

# waiting: for the user. working: approved and under way, Atlas checking whether it went, or a
# paid Sales quote's work still going. went: done, or handed on to the provider. handed_back: one
# the user took to send themselves and handed back, which nothing has confirmed went. saved: an
# email kept in the mailbox's Drafts instead of sent. expired, cancelled (by the user's new
# message), withdrawn, superseded (replaced by a newer draft in the same chat): Atlas withdrew it.
# denied: the user's no to an action Atlas held (an app permission's Don't allow among them).
# dismissed: the user's no to any other card. failed: nothing went. cant_tell: Atlas can't tell
# whether it went.
type CardOutcomeState = Literal[
    "waiting",
    "working",
    "went",
    "handed_back",
    "saved",
    "expired",
    "cancelled",
    "denied",
    "dismissed",
    "withdrawn",
    "superseded",
    "failed",
    "cant_tell",
]


class YesForms(BaseModel):
    """The card's yes in each form, from its yes word ("Book")."""

    model_config = ConfigDict(extra="forbid")
    under_way: str = Field(
        description='Under way: "Booking", as its countdown\'s "Booking in 5 s".'
    )
    went: str = Field(
        description='Gone through: "Booked"; "Sent" for any message, "Posted" in a Slack channel.'
    )
    not_went: str = Field(
        description=(
            'Not gone through: "Didn\'t book"; "Didn\'t send" for a message, "Failed" for '
            "an action Atlas held."
        )
    )


class OutcomeExpired(BaseModel):
    """Nobody answered it in time."""

    model_config = ConfigDict(extra="forbid")
    kind: Literal["expired"]
    waited: float | None = Field(
        description=(
            "How long it waited, in seconds; null for a card an older engine expired, "
            "which kept none."
        )
    )


class OutcomeCancelled(BaseModel):
    """The user's new message in its chat cancelled it before anyone answered it."""

    model_config = ConfigDict(extra="forbid")
    kind: Literal["new_message"]


class OutcomeSuperseded(BaseModel):
    """A newer draft in the same chat replaced this card."""

    model_config = ConfigDict(extra="forbid")
    kind: Literal["superseded"]
    by_card_id: str = Field(description="The newer draft card that superseded this one.")


class OutcomeSavingToDrafts(BaseModel):
    """A save to the mailbox's Drafts, not a send: under way, or not known to have saved."""

    model_config = ConfigDict(extra="forbid")
    kind: Literal["saving_to_drafts"]


class OutcomeSavedToDrafts(BaseModel):
    """Saved to `mailbox`'s Drafts ("Gmail", "Outlook"); nothing was sent."""

    model_config = ConfigDict(extra="forbid")
    kind: Literal["saved_to_drafts"]
    mailbox: str


class OutcomeRateLimited(BaseModel):
    """Its send waits out `provider`'s rate limit."""

    model_config = ConfigDict(extra="forbid")
    kind: Literal["rate_limited"]
    provider: str
    retry_at: float = Field(
        description="When Atlas tries again, in Unix seconds, which the pill counts down to."
    )


type CardOutcomeReason = Annotated[
    OutcomeExpired
    | OutcomeCancelled
    | OutcomeSuperseded
    | OutcomeSavingToDrafts
    | OutcomeSavedToDrafts
    | OutcomeRateLimited,
    Field(discriminator="kind"),
]


class CardOutcome(BaseModel):
    """Where the card stands and the words for it, as the engine decided them."""

    model_config = ConfigDict(extra="forbid")
    state: CardOutcomeState
    word: str | None = Field(
        description=(
            'What its pill says, and its settled line\'s word once it settled: "Sending…", '
            '"Checking…", "Sent", "Booked", "Didn\'t send", "Allowed once", "Denied", '
            '"Expired"; null while it waits, and while a rate limit holds it (the pill '
            "counts down to the reason's `retry_at`)."
        )
    )
    why: str | None = Field(
        description=(
            "The line under its pill's word: why it failed, what Atlas is checking, who "
            "accepted it; null when there is nothing more to say."
        )
    )
    detail: str | None = Field(
        description=(
            "Its settled line's detail once it settled (\"No answer in 30 minutes, so "
            'Atlas didn\'t do this", "In your Outlook Drafts."); null while it waits or '
            "goes, and with nothing to say."
        )
    )
    yes: YesForms
    reason: CardOutcomeReason | None
