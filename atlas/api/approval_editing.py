"""`approval.editing` over /ws (ws.HANDLERS takes it from EDITING_ANSWERS): the app holds a
waiting card as the user's while it is open in their editor, and lets go when it closes
(`ApprovalDesk.hold_while_editing`, on `approvals.editing_holds`)."""

from __future__ import annotations

from typing import TYPE_CHECKING

from atlas.api.contracts.approval_editing import ApprovalEditingParams, ApprovalEditingResult
from atlas.api.method_answers import rpc

if TYPE_CHECKING:
    from atlas.api.ws import RpcConnection


async def editing(
    connection: RpcConnection, params: ApprovalEditingParams
) -> ApprovalEditingResult:
    held = connection.accounts.desk.hold_while_editing(
        params.approval_id, params.editor, editing=params.editing
    )
    return ApprovalEditingResult(held_for_seconds=held)


EDITING_ANSWERS = (
    rpc(
        "approval.editing",
        editing,
        (
            "The user has a waiting card open in its editor (`editing` true), or closed it"
            " (false), no click: what they type there stays in the app until they press its"
            " key, so while held the card counts as theirs and a newer reply Atlas drafts on"
            " its thread is withdrawn instead of it, the model told theirs stays. A hold lasts"
            " `held_for_seconds` and the app says again before then while the editor stays"
            " open; one not renewed lapses. Each `editor` holds for itself. A card that isn't"
            " waiting is held to no effect; nothing is refused."
        ),
    ),
)
