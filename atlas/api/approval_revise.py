"""A waiting card changed in the user's words over /ws: `approval.revise` and its undo."""

from __future__ import annotations

from dataclasses import replace
from typing import TYPE_CHECKING, Any, assert_never

from pydantic import BaseModel, ValidationError

from atlas.api import self_improvement_hooks
from atlas.api.card_decisions import told_as_it_stands
from atlas.api.contracts.approval_edits import (
    BrowserEdits,
    CalendarEdits,
    CountEdits,
    CrmEdits,
    SlackEdits,
    TextEdits,
    WordsEdits,
)
from atlas.api.contracts.approval_email import (
    EmailEdits,
)
from atlas.api.contracts.approval_revise import (
    ApprovalReviseParams,
    ApprovalReviseResult,
    ApprovalReviseUndoParams,
    ApprovalReviseUndoResult,
)
from atlas.api.contracts.rpc import RpcErrorCode
from atlas.api.method_answers import rpc
from atlas.api.rpc_errors import RpcError
from atlas.approvals import revising
from atlas.approvals.approvals import (
    AlreadyDecided,
    CardRefused,
    Changed,
    check_revision,
    edited,
    waiting_card,
)
from atlas.card_kinds import CardKind
from atlas.store import attribution, draft_revisions
from atlas.store.approvals import Card

if TYPE_CHECKING:
    from atlas.api.ws import RpcConnection


def _edit_model(kind: CardKind) -> type[BaseModel] | None:
    match kind:
        case "email.send":
            return EmailEdits
        case "calendar.change":
            return CalendarEdits
        case "slack.send":
            return SlackEdits
        case "notes.append":
            return WordsEdits
        case "imessage.send":
            return TextEdits
        case "crm.change":
            return CrmEdits
        case "browser.send":
            return BrowserEdits
        case "credits.spend":
            return CountEdits
        case (
            "google.request"
            | "microsoft.request"
            | "instantly.send"
            | "app.launch"
            | "finance.write"
            | "finance.buy"
            | "tool.action"
            | "rule.change"
            | "auto_review.action"
            | "mac_app.use"
            | "screen_control.lease"
            | "skill.save"
            | "lessons.offer"
        ):
            return None
        case _:
            assert_never(kind)


async def revise(connection: RpcConnection, params: ApprovalReviseParams) -> ApprovalReviseResult:
    database, desk = connection.database, connection.accounts.desk
    try:
        card = waiting_card(database, params.approval_id)
        check_revision(card, params.expected_revision)
        revising.revisable(card)
        users = _users(card, params)
        started = replace(card, payload=edited(card, users)) if users else card
        before = revising.revisable(started)
        revision = await connection.agent.revise_draft(
            revising.described(card), before, params.words
        )
        if revision is None:
            raise CardRefused(revising.UNUSABLE)
        if revision.outcome != "revised" or revision.fields is None:
            raise CardRefused(revision.reason or revising.UNUSABLE)
        after = revision.fields
        edits = _checked(card.kind, revising.changed(started, before, after))
        revised_card = desk.revise(
            card.id,
            edits,
            expected_revision=card.content_revision,
            users=users,
        )
        now = connection.accounts.clock().timestamp()
        if params.words.strip():
            draft_revisions.record(
                database,
                card_id=card.id,
                card_kind=card.kind,
                words=params.words,
                before_payload=before,
                after_payload=after,
                now=now,
            )
        attribution.record(
            database,
            surface="approval.revise",
            outcome="revised",
            card_id=card.id,
            card_kind=card.kind,
            session_id=card.session_id,
            now=now,
        )
        self_improvement_hooks.maybe_trigger_fast_refinement(connection, now=now)
        return ApprovalReviseResult(card=revised_card)
    except Changed as error:
        told_as_it_stands(connection, params.approval_id)
        raise RpcError(RpcErrorCode.INVALID_PARAMS, str(error)) from error
    except AlreadyDecided as error:
        raise RpcError(RpcErrorCode.ALREADY_DECIDED, str(error)) from error
    except CardRefused as error:
        raise RpcError(RpcErrorCode.INVALID_PARAMS, str(error)) from error


def _users(card: Card, params: ApprovalReviseParams) -> dict[str, Any]:
    if params.edits is None or _edit_model(card.kind) is None:
        return {}
    return _checked(card.kind, params.edits.model_dump(exclude_none=True))


async def undo(
    connection: RpcConnection, params: ApprovalReviseUndoParams
) -> ApprovalReviseUndoResult:
    try:
        return ApprovalReviseUndoResult(
            card=connection.accounts.desk.undo_revise(
                params.approval_id, expected_revision=params.expected_revision or 1
            )
        )
    except AlreadyDecided as error:
        raise RpcError(RpcErrorCode.ALREADY_DECIDED, str(error)) from error
    except CardRefused as error:
        raise RpcError(RpcErrorCode.INVALID_PARAMS, str(error)) from error


def _checked(kind: CardKind, edits: dict[str, Any]) -> dict[str, Any]:
    model = _edit_model(kind)
    if model is None:
        raise KeyError(kind)
    try:
        return model.model_validate(edits).model_dump(exclude_none=True)
    except ValidationError as error:
        raise CardRefused(revising.UNUSABLE) from error


REVISE_ANSWERS = (
    rpc(
        "approval.revise",
        revise,
        (
            "Change a waiting card in the user's words (`words`: 'make it shorter', 'say"
            " Thursday instead'): one side call rewrites the fields the card lets the user edit"
            " (never who it reaches), checked as an approval.decide edit is, made over the"
            " user's unsent `edits` when given (the new version keeps them; Undo goes back to"
            " them), and the card answers still waiting, never sent; approval.update follows. A"
            " card that can't be changed in words, a change the card doesn't take or the model"
            " couldn't make, or an unknown card is refused (invalid params) in the user's"
            " words; a decided card is refused (already decided); a change asked of a version"
            " the window no longer showed is refused, approval.update then carrying the card as"
            " it stands."
        ),
    ),
    rpc(
        "approval.revise_undo",
        undo,
        (
            "Put back the waiting card as it was before the user's last change in words;"
            " approval.update follows. A card with no such change is refused (invalid params),"
            " a decided one (already decided)."
        ),
    ),
)
