"""Discriminated union of per-status approval card lifecycle states (`ApprovalCard.lifecycle`)."""

from typing import Annotated, Literal

from pydantic import BaseModel, ConfigDict, Field

# How a card was decided: as `DecisionBy`, or by the user's typed "send it" in the chat while its
# draft card showed (it counts as pressing Send), which only the engine records.
type CardDecidedBy = Literal["pressed", "spoken", "typed"]
type AllowNextTimeState = Literal["offered", "saved"]


class CardRateLimited(BaseModel):
    """A send the provider is rate limiting: who ("Gmail", "Slack") and when Atlas tries again, in
    Unix seconds ("{connector} is rate limiting, retrying in {n} s")."""

    model_config = ConfigDict(extra="forbid")
    provider: str
    retry_at: float


class FailedBefore(BaseModel):
    """When (Unix seconds) and through which connection a returned card was turned back.

    The connection needed reconnecting; the card's old yes is spent, so it
    goes only on a new one."""

    model_config = ConfigDict(extra="forbid")
    at: float
    connection_id: str


class PendingLifecycle(BaseModel):
    """A card waiting for the user's decision, optionally set aside or previously turned back."""

    model_config = ConfigDict(extra="forbid")

    status: Literal["pending"] = "pending"
    set_aside_until: float | None = Field(
        default=None,
        description=(
            "Set aside by the user's Not now until this moment, when it is back on Approvals and "
            "Home and told again; null while it isn't. It still waits for the user's yes."
        ),
    )
    failed_before: FailedBefore | None = Field(
        default=None,
        description="Set on a waiting card whose send its connection turned back; null otherwise.",
    )
    problem: str | None = Field(
        default=None,
        description=(
            "Set when a non-sending action (such as Save to Drafts) failed and left the card "
            "waiting for the user; null otherwise."
        ),
    )


class SendingLifecycle(BaseModel):
    """A card approved by the user and currently being carried out."""

    model_config = ConfigDict(extra="forbid")

    status: Literal["sending"] = "sending"
    decided_at: float | None = None
    decided_by: CardDecidedBy | None = None
    checking: bool = Field(
        default=False,
        description=("Atlas is checking whether the last try went through before trying again."),
    )
    rate_limited: CardRateLimited | None = Field(
        default=None,
        description=(
            "Its send is waiting out the provider's rate limit before Atlas tries again; null "
            "otherwise."
        ),
    )
    problem: str | None = None
    always_allowed: bool = False


class SentLifecycle(BaseModel):
    """A card that went through, with its provider link and receipt identifiers."""

    model_config = ConfigDict(extra="forbid")

    status: Literal["sent"] = "sent"
    decided_at: float | None = None
    decided_by: CardDecidedBy | None = None
    link: str | None = Field(
        default=None,
        description=(
            "Where the user sees what it did in its own app once it went, wherever the provider "
            "gives a way there; null when the provider gives none."
        ),
    )
    link_app: str | None = Field(
        default=None,
        description=(
            'The app `link` opens in, for its "Open in …" key: Gmail, Outlook, Google Calendar, '
            "Slack, HubSpot, Linear; null with no link."
        ),
    )
    result_id: str | None = None
    provider_accepted: str | None = Field(
        default=None,
        description="This provider accepted a messaging request; delivery has not been verified.",
    )
    problem: str | None = Field(
        default=None,
        description=(
            "Set when the primary action went through but a follow-up step (such as adding a CRM "
            "note) failed; null otherwise."
        ),
    )
    always_allowed: bool = Field(
        default=False,
        description=(
            'A held action the user decided with Always allow (its card reads "Always allowed"), '
            "not once."
        ),
    )


class FailedLifecycle(BaseModel):
    """A card whose approved send failed, optionally stuck for Try again."""

    model_config = ConfigDict(extra="forbid")

    status: Literal["failed"] = "failed"
    decided_at: float | None = None
    decided_by: CardDecidedBy | None = None
    problem: str | None = None
    stopped_on: str | None = None
    stuck: bool = Field(
        default=False,
        description=(
            "Its yes failed with nothing gone and the user hasn't dismissed it: it stays in "
            "front of them as a stuck card, with Try again and Dismiss."
        ),
    )
    set_aside_until: float | None = Field(
        default=None,
        description="Set when a stuck failed card was set aside with Not now; null otherwise.",
    )


class UnknownLifecycle(BaseModel):
    """A card whose send outcome Atlas could not confirm."""

    model_config = ConfigDict(extra="forbid")

    status: Literal["unknown"] = "unknown"
    decided_at: float | None = None
    decided_by: CardDecidedBy | None = None
    checking: bool = Field(
        default=False,
        description=(
            "Atlas is checking whether it went, in Sent or on the calendar, by its card stamp."
        ),
    )
    problem: str | None = None


class DismissedLifecycle(BaseModel):
    """A card dismissed by the user, saved to Drafts, expired, or withdrawn by Atlas."""

    model_config = ConfigDict(extra="forbid")

    status: Literal["dismissed"] = "dismissed"
    decided_at: float | None = None
    decided_by: CardDecidedBy | None = Field(
        default=None,
        description=(
            "Null means Atlas withdrew it; otherwise the user clicked, spoke or typed the decision."
        ),
    )
    problem: str | None = None
    allow_next_time: AllowNextTimeState | None = Field(
        default=None,
        description=(
            'On a chat\'s Auto Review card that expired with a rule to save: "offered" while its '
            'Always allow next time can save that rule (`always_allow_next_time`), "saved" once '
            "the rule is in Allow automatically. Null on every other card."
        ),
    )


type CardLifecycle = Annotated[
    PendingLifecycle
    | SendingLifecycle
    | SentLifecycle
    | FailedLifecycle
    | UnknownLifecycle
    | DismissedLifecycle,
    Field(discriminator="status"),
]
