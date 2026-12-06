"""Card groups on the wire
(docs/adr/2026-11-09-one-card-for-many-approvals.md): the kinds a group can hold, and
`approval.decide_all`, a group's one press."""

from typing import Literal

from pydantic import BaseModel, ConfigDict, Field

from atlas.api.contracts.approvals import ApprovalCard

# The kinds of card a card group can hold: `card_groups` groups only
# these, and the desktop words each one's heading and keys (`card-groups.ts`).
type GroupKind = Literal[
    "email.send",
    "slack.send",
    "imessage.send",
    "browser.send",
    "calendar.change",
    "crm.change",
    "notes.append",
    "tool.action",
    "auto_review.action",
]


class GroupMember(BaseModel):
    """One card of a group the user decided together, at the version the window showed."""

    model_config = ConfigDict(extra="forbid")

    approval_id: str
    expected_revision: int = Field(default=1, ge=1)


type GroupDecision = Literal["approve", "dismiss"]


class ApprovalDecideAllParams(BaseModel):
    """The user's one press on a card group's Allow all (or Send all) or Deny all (or Dismiss
    all). Only a press: there is no spoken "approve all"."""

    model_config = ConfigDict(extra="forbid")

    cards: list[GroupMember] = Field(
        min_length=2,
        max_length=50,
        description="The group's cards as the window showed them, at least two, all of one group.",
    )
    decision: GroupDecision
    decision_id: str | None = Field(
        default=None,
        min_length=1,
        max_length=64,
        description=(
            "Each card's decision is kept under this identity and the card's id, so a press sent "
            "again decides nothing twice."
        ),
    )


class CardLeft(BaseModel):
    """A card of the press the engine left as it was, and why: it is no longer in the group (it
    was decided, or changed so the floor keeps it), or its own decision was refused."""

    model_config = ConfigDict(extra="forbid")

    approval_id: str
    problem: str


class ApprovalDecideAllResult(BaseModel):
    """Each card the press decided, as it left it (sending, or dismissed), and each it left."""

    model_config = ConfigDict(extra="forbid")

    cards: list[ApprovalCard]
    left: list[CardLeft]
