"""A waiting card open in the user's editor, on the wire: `approval.editing` holds it as theirs
while the editor is open, so a newer reply Atlas drafts never replaces what they are typing."""

from pydantic import BaseModel, ConfigDict, Field

from atlas.api.contracts.request_keys import Keyed


class ApprovalEditingParams(Keyed):
    model_config = ConfigDict(extra="forbid")

    approval_id: str
    editor: str = Field(
        min_length=1,
        max_length=100,
        description=(
            "The app's own name for one open editor, so two windows editing one card each "
            "keep theirs."
        ),
    )
    editing: bool = Field(
        description="True while the editor is open (sent again to renew), false once it closes."
    )


class ApprovalEditingResult(BaseModel):
    """How long the card is held for this editor (0 once released): the app says again before
    then while the editor stays open."""

    model_config = ConfigDict(extra="forbid")

    held_for_seconds: int
