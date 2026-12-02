"""A waiting card in the user's words: the RPC descriptors of approval.revise and its Undo."""

from atlas.api.contracts.approval_revise import (
    ApprovalReviseParams,
    ApprovalReviseResult,
    ApprovalReviseUndoParams,
    ApprovalReviseUndoResult,
)
from atlas.api.contracts.registry_types import MethodContract

APPROVAL_REVISE = MethodContract(
    "approval.revise",
    ApprovalReviseParams,
    ApprovalReviseResult,
    "Change a waiting card in the user's words (`words`: 'make it shorter', 'say Thursday"
    " instead'): one side call rewrites the fields the card lets the user edit (never who it"
    " reaches), checked as an approval.decide edit is, made over the user's unsent `edits` when"
    " given (the new version keeps them; Undo goes back to them), and the card answers still"
    " waiting, never sent; approval.update follows. A card that can't be changed in words, a"
    " change the card doesn't take or the model couldn't make, or an unknown card is refused"
    " (invalid params) in the user's words; a decided card is refused (already decided); a"
    " change asked of a version the window no longer showed is refused, approval.update then"
    " carrying the card as it stands.",
)
APPROVAL_REVISE_UNDO = MethodContract(
    "approval.revise_undo",
    ApprovalReviseUndoParams,
    ApprovalReviseUndoResult,
    "Put back the waiting card as it was before the user's last change in words;"
    " approval.update follows. A card with no such change is refused (invalid params), a"
    " decided one (already decided).",
)

REVISE_METHODS = (
    APPROVAL_REVISE,
    APPROVAL_REVISE_UNDO,
)
