"""Lease and acknowledge notifications: each says what its card needs and the card's heading."""

from typing import Literal

from pydantic import BaseModel, ConfigDict, Field

from atlas.api.contracts.request_keys import Keyed


class NotificationClaimParams(BaseModel):
    """Not keyed: a claim leases the notices it answers to this Device for 30 seconds, so a
    repeat whose answer was lost finds them leased and gets them again once the lease ends, and
    each is acknowledged by its own id (`notification.ack`)."""

    model_config = ConfigDict(extra="forbid")
    device_id: str = Field(min_length=1, max_length=128)
    viewing_session_id: str | None = None
    viewing_meeting_id: str | None = None
    viewing_execution_id: str | None = None
    viewing_execution_ids: list[str] = Field(default_factory=list[str], max_length=200)
    viewing_document_id: str | None = None
    viewing_person_id: str | None = Field(
        default=None,
        description=(
            "The Rolodex person whose page is in front: its ask box's answers are seen there."
        ),
    )


class NotificationTarget(BaseModel):
    model_config = ConfigDict(extra="forbid")
    session_id: str
    meeting_id: str | None = None
    execution_id: str | None = None
    document_id: str | None = None
    person_id: str | None = Field(
        default=None,
        description=(
            "A person's page whose ask box the task answers (a document's goes to document_id)."
        ),
    )
    card_id: str | None = Field(
        default=None,
        description=(
            "The one card a click opens on Approvals, by the id Approvals marks it with: "
            "an approval card's own id, else the task a question or stuck card is for "
            "(the work's own for its stuck card); null for a notice no Atlas card owns."
        ),
    )


# What the card needs from the user: an approval card a yes, a question card an answer, a stuck
# card a fix; or, needing nothing, a message Atlas wrote first in a quiet chat (a Comeback's),
# whose heading is its words and which opens that chat. Nothing else notifies.
type NotificationKind = Literal["approval", "question", "stuck", "message"]


class TaskNotification(NotificationTarget):
    id: str
    task_id: str
    kind: NotificationKind
    heading: str = Field(
        description=(
            "The card's heading: the approval card's, the question asked, the stuck "
            "work's, or the heading of the routine run's card whose finding was told; a "
            "message's own words."
        )
    )
    created_at: float


class NotificationClaimResult(BaseModel):
    model_config = ConfigDict(extra="forbid")
    notifications: list[TaskNotification]


class NotificationAckParams(Keyed):
    model_config = ConfigDict(extra="forbid")
    device_id: str = Field(min_length=1, max_length=128)
    ids: list[str] = Field(max_length=16)


class NotificationAckResult(BaseModel):
    model_config = ConfigDict(extra="forbid")
    accepted: bool
