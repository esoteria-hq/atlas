"""Look up an acknowledged or unacknowledged card decision without admitting another action."""

from pydantic import BaseModel, ConfigDict, Field

from atlas.api.contracts.approvals import ApprovalCard


class CardDecisionStatusParams(BaseModel):
    model_config = ConfigDict(extra="forbid")

    decision_id: str = Field(min_length=1, max_length=128)


class CardDecisionStatusResult(BaseModel):
    model_config = ConfigDict(extra="forbid")

    # Null means no accepted decision was found; it never asserts an external action failed.
    card: ApprovalCard | None
    # Accepted handover whose later navigation failed; the underlying send remains unapproved.
    problem: str | None = None
