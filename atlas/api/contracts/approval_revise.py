"""A waiting card changed in the user's words on the wire: `approval.revise` rewrites its editable
fields from what they said ("make it shorter"), still waiting, and `approval.revise_undo` puts
back the version before."""

from pydantic import BaseModel, ConfigDict, Field

from atlas.api.contracts.approval_edits import ApprovalEdits
from atlas.api.contracts.approvals import ApprovalCard
from atlas.api.contracts.request_keys import Keyed


class ApprovalReviseParams(Keyed):
    model_config = ConfigDict(extra="forbid")

    approval_id: str
    expected_revision: int | None = Field(default=None, ge=1)
    words: str = Field(
        min_length=1,
        max_length=2000,
        description=(
            'The change, in the user\'s words, spoken or typed: "make it shorter", "say '
            'Thursday instead".'
        ),
    )
    edits: ApprovalEdits | None = Field(
        default=None,
        description=(
            "The fields the user changed on the card and hasn't sent, as approval.decide "
            "takes them: the change is made over them, and the new version keeps them, as "
            "a card's edits travel with its Send."
        ),
    )


class ApprovalReviseResult(BaseModel):
    """The card with the change made, still waiting for the user's yes (`edited` true)."""

    model_config = ConfigDict(extra="forbid")

    card: ApprovalCard


class ApprovalReviseUndoParams(Keyed):
    model_config = ConfigDict(extra="forbid")

    approval_id: str
    expected_revision: int | None = Field(default=None, ge=1)


class ApprovalReviseUndoResult(BaseModel):
    """The card as it was before the user's last change in words, still waiting."""

    model_config = ConfigDict(extra="forbid")

    card: ApprovalCard
