"""The RPC descriptor of approval.editing, the app saying a card is open in the user's editor."""

from atlas.api.contracts.approval_editing import ApprovalEditingParams, ApprovalEditingResult
from atlas.api.contracts.registry_types import MethodContract

APPROVAL_EDITING = MethodContract(
    "approval.editing",
    ApprovalEditingParams,
    ApprovalEditingResult,
    "The user has a waiting card open in its editor (`editing` true), or closed it (false),"
    " no click: what they type there stays in the app until they press its key, so while"
    " held the card counts as theirs and a newer reply Atlas drafts on its thread is"
    " withdrawn instead of it, the model told theirs stays. A hold lasts"
    " `held_for_seconds` and the app says again before then while the editor stays open;"
    " one not renewed lapses. Each `editor` holds for itself. A card that isn't waiting is"
    " held to no effect; nothing is refused.",
)

EDITING_METHODS = (APPROVAL_EDITING,)
