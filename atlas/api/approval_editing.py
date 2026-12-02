"""`approval.editing` over /ws (ws.HANDLERS takes it from EDITING_ANSWERS): the app holds a
waiting card as the user's while it is open in their editor, and lets go when it closes
(`ApprovalDesk.hold_while_editing`, on `approvals.editing_holds`)."""

from __future__ import annotations

from typing import TYPE_CHECKING

from atlas.api.contracts.approval_editing import ApprovalEditingParams, ApprovalEditingResult
from atlas.api.contracts.registry_approval_editing import APPROVAL_EDITING
from atlas.api.method_answers import answered_by

if TYPE_CHECKING:
    from atlas.api.ws import RpcConnection


async def editing(
    connection: RpcConnection, params: ApprovalEditingParams
) -> ApprovalEditingResult:
    held = connection.accounts.desk.hold_while_editing(
        params.approval_id, params.editor, editing=params.editing
    )
    return ApprovalEditingResult(held_for_seconds=held)


EDITING_ANSWERS = (answered_by(APPROVAL_EDITING, editing),)
