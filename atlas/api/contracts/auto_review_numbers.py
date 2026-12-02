"""Settings → Auto-review's numbers (auto_review.numbers): of the last `days` days, how many actions
Auto Review checked, let go and stopped, and what the user then did with those stopped."""

from pydantic import BaseModel, ConfigDict


class AutoReviewNumbersParams(BaseModel):
    model_config = ConfigDict(extra="forbid")


class AutoReviewNumbersView(BaseModel):
    """`checked` is `allowed` plus `stopped`. Of `stopped` (a block, or a review that failed):
    `then_allowed` the user allowed anyway (Allow once, Always allow, or Send on the card the block
    held), `then_denied` they turned down, `waiting` still wait on their card; the rest Atlas went
    another way about, bringing no card."""

    model_config = ConfigDict(extra="forbid")
    days: int
    checked: int
    allowed: int
    stopped: int
    then_allowed: int
    then_denied: int
    waiting: int
