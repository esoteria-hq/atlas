"""A waiting card changed in the user's words over /ws (ws.HANDLERS takes it from REVISE_ANSWERS):
`approval.revise` has the model rewrite the card's editable fields (`Agent.revise_draft`), refuses
with the model's question or reason when it couldn't tell which change was meant or couldn't make
it, checks a rewrite as the edit model `approval.decide` takes for that kind and then as an edit
(`approvals.revising`), and keeps it on the card, still waiting (a Sales quote's plan priced
afresh, its Atlas mailboxes checked again by `mailbox_quotes.for_revision` when their number
changed); `approval.revise_undo` puts back the version before. A change made while the user has
unsent edits on the card carries them (`edits`): it is made over them and the new version keeps
them, Undo going back to them. Each change reaches every client as approval.update after the
answer, and so does the card as it stands when a change was asked of a version the window no
longer showed."""

from __future__ import annotations

from dataclasses import replace
from typing import TYPE_CHECKING, Any, assert_never

from pydantic import BaseModel, ValidationError

from atlas import config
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
from atlas.api.contracts.registry_revise import APPROVAL_REVISE, APPROVAL_REVISE_UNDO
from atlas.api.contracts.rpc import RpcErrorCode
from atlas.api.method_answers import answered_by
from atlas.api.rpc_errors import RpcError
from atlas.approvals import mailbox_quotes, revising
from atlas.approvals.approvals import (
    AlreadyDecided,
    CardRefused,
    Changed,
    check_revision,
    edited,
    waiting_card,
)
from atlas.approvals.sales_quotes import QuoteRefused
from atlas.card_kinds import CardKind
from atlas.store.approvals import Card, JsonObject

if TYPE_CHECKING:
    from atlas.api.ws import RpcConnection


def _edit_model(kind: CardKind) -> type[BaseModel] | None:
    """The edit model approval.decide takes for a kind words can change; None for one they
    change nothing on, and for a Sales quote, whose plan `_checked` takes as Atlas prices it."""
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
            | "sales.quote"
            | "rule.change"
            | "auto_review.action"
            | "mac_app.use"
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
        # The change is made over what the user sees: their unsent edits, when they have some.
        started = replace(card, payload=edited(card, users)) if users else card
        before = revising.revisable(started)
        revision = await connection.agent.revise_draft(
            revising.described(card), before, params.words
        )
        if revision is None:
            raise CardRefused(revising.UNUSABLE)
        # Atlas couldn't tell which change was meant, or couldn't make it: the rep reads why.
        if revision.outcome != "revised" or revision.fields is None:
            raise CardRefused(revision.reason or revising.UNUSABLE)
        after = revision.fields
        now = connection.accounts.clock().timestamp()
        edits = _checked(card.kind, revising.changed(started, before, after, now=now))
        mailboxes = await _mailboxes(connection, card, {**before, **edits}, now)
        return ApprovalReviseResult(
            card=desk.revise(
                card.id,
                edits,
                mailboxes=mailboxes,
                expected_revision=card.content_revision,
                users=users,
            )
        )
    except Changed as error:
        told_as_it_stands(connection, params.approval_id)
        raise RpcError(RpcErrorCode.INVALID_PARAMS, str(error)) from error
    except AlreadyDecided as error:
        raise RpcError(RpcErrorCode.ALREADY_DECIDED, str(error)) from error
    except (CardRefused, QuoteRefused) as error:
        raise RpcError(RpcErrorCode.INVALID_PARAMS, str(error)) from error


def _users(card: Card, params: ApprovalReviseParams) -> dict[str, Any]:
    """The user's unsent edits the change starts from, checked as approval.decide takes them;
    none on a card no editor changes (a Sales quote's plan is priced, never edited)."""
    if params.edits is None or _edit_model(card.kind) is None:
        return {}
    return _checked(card.kind, params.edits.model_dump(exclude_none=True))


async def _mailboxes(
    connection: RpcConnection, card: Card, plan: dict[str, Any], now: float
) -> JsonObject | None:
    """A Sales quote's Atlas mailboxes for its revised `plan`; None for any other card, and for
    a renewal quote, which prices its own."""
    if card.kind != "sales.quote" or card.payload.get("renewing"):
        return None
    using = connection.accounts.desk.using
    return await mailbox_quotes.for_revision(plan, card.payload, using, config.price_list(), now)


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
    """The edits as approval.decide would take them from the app, or CardRefused. A Sales
    quote's plan is checked as Atlas prices it afresh (`sales_quotes.requoted`)."""
    if kind == "sales.quote":
        return edits
    model = _edit_model(kind)
    if model is None:
        raise KeyError(kind)
    try:
        return model.model_validate(edits).model_dump(exclude_none=True)
    except ValidationError as error:
        raise CardRefused(revising.UNUSABLE) from error


REVISE_ANSWERS = (
    answered_by(APPROVAL_REVISE, revise),
    answered_by(APPROVAL_REVISE_UNDO, undo),
)
