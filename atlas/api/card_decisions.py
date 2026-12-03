"""Card decisions and their durable acknowledgement: one identity admits one exact request, and
the same decision sent again under another identity (Compose's and the window's) is answered as
the first (`_decided_alike`); a Try again never is, as each one is a new attempt. A decision on a
version of the card the window no longer showed is refused, and every window then hears the card
as it stands (`told_as_it_stands`). A card group's one press (`decide_all`) is each of its
cards' own decision, one after another."""

from __future__ import annotations

import json
import sqlite3
import uuid
from dataclasses import replace
from typing import TYPE_CHECKING

from atlas.api.card_groups import group_of
from atlas.api.card_views import card_viewed
from atlas.api.contracts.approvals import (
    ApprovalCard,
    ApprovalDecideParams,
    ApprovalDecideResult,
    ApprovalDecision,
)
from atlas.api.contracts.card_decisions import CardDecisionStatusParams, CardDecisionStatusResult
from atlas.api.contracts.card_groups import (
    ApprovalDecideAllParams,
    ApprovalDecideAllResult,
    CardLeft,
)
from atlas.api.contracts.rpc import RpcErrorCode, SpokenConfirmationData
from atlas.api.rpc_errors import RpcError
from atlas.api.spoken_questions import question
from atlas.approvals import approvals, spoken_approval
from atlas.approvals.approvals import (
    AlreadyDecided,
    CardRefused,
    Changed,
    NeedsAClick,
    check_revision,
)
from atlas.approvals.spend_approval import NeedsAPasskey
from atlas.authority import AuthorityChanged
from atlas.store import action_reviews, card_decisions
from atlas.store.approvals import find_card
from atlas.store.db import transaction

if TYPE_CHECKING:
    from atlas.api.ws import RpcConnection

# Decisions that only move a card in the user's attention read none of its words, so a revision
# the user never saw can't make them wrong (Needs you's Set aside list sends none).
_READS_NO_CONTENT: frozenset[ApprovalDecision] = frozenset({"dismiss", "not_now", "back_now"})
# A decision id sent again with another decision.
ANOTHER_DECISION = "This identity already belongs to a different decision."
# A group's press whose first card keeps a card of its own.
NO_GROUP = "This card isn't one of a group: decide it on its own."
# A card of a group's press that isn't in that group now.
NOT_IN_GROUP = "This one isn't in the group any more: decide it on its own."
ALREADY_DECIDED = "This one was already decided."


def _current(connection: RpcConnection, card_id: str) -> ApprovalCard:
    card = find_card(connection.database, card_id)
    if card is None:
        raise CardRefused("This card is no longer available.")
    return card_viewed(connection.database, card, now=connection.accounts.clock().timestamp())


def told_as_it_stands(connection: RpcConnection, card_id: str) -> None:
    """Every window hears the card as it stands (approval.update), after a decision or change
    refused for a version of it the window no longer showed: one that missed the new version (a
    change made in another window, by Atlas) shows it now, with no reload."""
    card = find_card(connection.database, card_id)
    if card is not None:
        connection.accounts.desk.published(card)


def _decided_alike(database: sqlite3.Connection, card_id: str, request: str) -> bool:
    """Whether the card was already decided as `request` asks, under another identity: Compose
    and the main window each give a decision their own, so the same yes from both is one yes,
    the second answered with the card as the first left it. Who gave it (`by`) doesn't count.
    A Try again never is: each one on a card that failed again is a new attempt, and one while
    the card is still going is refused as the desk refuses it."""
    asked = _without_by(request)
    if asked["decision"] == "try_again":
        return False
    return any(
        decision.problem is None and _without_by(decision.request) == asked
        for decision in card_decisions.on_card(database, card_id)
    )


def _without_by(request: str) -> dict[str, object]:
    return {
        field: value
        for field, value in json.loads(request).items()
        if field not in {"by", "lit", "confirm_id"}
    }


async def status(
    connection: RpcConnection, params: CardDecisionStatusParams
) -> CardDecisionStatusResult:
    accepted = card_decisions.find(connection.database, params.decision_id)
    return CardDecisionStatusResult(
        card=_current(connection, accepted.card_id) if accepted else None,
        problem=accepted.problem if accepted else None,
    )


async def decide(connection: RpcConnection, params: ApprovalDecideParams) -> ApprovalDecideResult:
    database, desk = connection.database, connection.accounts.desk
    # The passkey is checked on its own: each try signs a new challenge, so it is no part of
    # which decision this is, and a Try again on a card that spends is the same decision.
    request = json.dumps(
        params.model_dump(mode="json", exclude={"decision_id", "passkey", "lit", "confirm_id"}),
        sort_keys=True,
    )
    handover = False
    try:
        result = _admit(connection, params, request)
        if isinstance(result, spoken_approval.ConfirmRequired):
            view = card_viewed(database, result.card, now=connection.accounts.clock().timestamp())
            asked = question(view)
            challenge = result.challenge
            raise RpcError(
                RpcErrorCode.NEEDS_A_CONFIRM,
                asked,
                SpokenConfirmationData(
                    question=asked,
                    confirm_id=challenge.id if challenge else None,
                    expires_at=challenge.expires_at if challenge else None,
                ),
            )
        if result is not None:
            return ApprovalDecideResult(card=result)
        handover = params.decision_id is not None
        # Opening the user's Screen, or saving to their mailbox, awaits the provider and must not
        # hold a database transaction.
        if params.decision == "save_draft":
            return ApprovalDecideResult(card=await desk.save_to_drafts(params))
        card = await desk.rep_sends_it(
            params.approval_id, expected_revision=params.expected_revision
        )
        return ApprovalDecideResult(card=card)
    except AlreadyDecided as error:
        if handover and params.decision_id:
            card_decisions.refuse(database, params.decision_id, str(error))
        raise RpcError(RpcErrorCode.ALREADY_DECIDED, str(error)) from error
    except NeedsAClick as error:
        raise RpcError(RpcErrorCode.NEEDS_A_CLICK, str(error)) from error
    except NeedsAPasskey as error:
        raise RpcError(RpcErrorCode.NEEDS_A_PASSKEY, str(error)) from error
    except Changed as error:
        if handover and params.decision_id:
            card_decisions.refuse(database, params.decision_id, str(error))
        told_as_it_stands(connection, params.approval_id)
        raise RpcError(RpcErrorCode.INVALID_PARAMS, str(error)) from error
    except CardRefused as error:
        if handover and params.decision_id:
            card_decisions.refuse(database, params.decision_id, str(error))
        raise RpcError(RpcErrorCode.INVALID_PARAMS, str(error)) from error


def _admit(
    connection: RpcConnection, params: ApprovalDecideParams, request: str
) -> ApprovalCard | spoken_approval.ConfirmRequired | None:
    database, desk = connection.database, connection.accounts.desk
    now = connection.accounts.clock().timestamp()
    with transaction(database):
        previous = card_decisions.find(database, params.decision_id) if params.decision_id else None
        if previous:
            if previous.request != request:
                raise CardRefused(ANOTHER_DECISION)
            if previous.problem:
                raise CardRefused(previous.problem)
            return _current(connection, previous.card_id)
        current = find_card(database, params.approval_id)
        if current and current.status == "pending" and params.decision not in _READS_NO_CONTENT:
            check_revision(current, params.expected_revision)
        if params.decision in ("do_it_myself", "save_draft"):
            if current is None:
                raise CardRefused("This card is no longer available.")
            _record(connection, params, request)
            return None
        # Read before this decision's own receipt is written, which would match itself.
        alike = _decided_alike(database, params.approval_id, request)
        if current and current.status != "pending" and alike:
            _record(connection, params, request)
            return _current(connection, current.id)
        if (
            current
            and (
                current.status == "pending"
                or (current.status == "failed" and params.decision == "dismiss")
            )
            and params.by == "spoken"
            and params.decision in ("approve", "dismiss")
        ):
            effective = current
            if params.decision == "approve":
                edits = params.edits.model_dump(exclude_none=True) if params.edits else {}
                payload = approvals.edited(current, edits)
                effective = replace(
                    current,
                    payload=payload,
                    proposed_payload=current.payload if edits else current.proposed_payload,
                )
                if approvals.click_only(effective.kind, effective.payload):
                    raise NeedsAClick()
                try:
                    action_reviews.check(database, current.id, now=now)
                except AuthorityChanged as error:
                    raise CardRefused(str(error)) from error
                approvals.check_approval(database, current, payload, now=now, by="spoken")
            admission = spoken_approval.admit(
                database,
                effective,
                params.decision,
                lit=params.lit,
                confirm_id=params.confirm_id,
                now=now,
            )
            if isinstance(admission, spoken_approval.ConfirmRequired):
                return admission
        # Written before the decision schedules its send, so a receipt that fails rolls back a yes
        # nothing has started, its confirm and count with it.
        _record(connection, params, request)
        try:
            return desk.decide(params)
        except AlreadyDecided:
            if not alike:
                raise
            return _current(connection, params.approval_id)


def _record(connection: RpcConnection, params: ApprovalDecideParams, request: str) -> None:
    if params.decision_id:
        card_decisions.record(
            connection.database,
            params.decision_id,
            params.approval_id,
            request,
            now=connection.accounts.clock().timestamp(),
        )


async def decide_all(
    connection: RpcConnection, params: ApprovalDecideAllParams
) -> ApprovalDecideAllResult:
    """The user's one press on a card group (GLOSSARY: Card group): each card still in the first
    card's group is decided as a pressed `decide` decides it, in the order given, so every check
    a yes goes through holds for each. A card one Allow already let go with another (Allow once
    lasts the turn, `auto_review_cards.allow_alike`) counts as decided by the press. The press
    wakes a chat once, when every card it decided has its final outcome (`group_presses`). Sent
    again under the same `decision_id`, each card it decided is answered as it was then."""
    database = connection.database
    first = find_card(database, params.cards[0].approval_id)
    group = group_of(database, first) if first is not None else None
    if group is None:
        raise RpcError(RpcErrorCode.INVALID_PARAMS, NO_GROUP)
    press = params.decision_id or uuid.uuid4().hex
    waiting = {
        member.approval_id
        for member in params.cards
        if (card := find_card(database, member.approval_id)) and card.status == "pending"
    }
    decided: list[ApprovalCard] = []
    left: list[CardLeft] = []
    with connection.accounts.desk.presses.pressing() as pressed:
        for member in params.cards:
            card = find_card(database, member.approval_id)
            if card is None or group_of(database, card) != group:
                left.append(CardLeft(approval_id=member.approval_id, problem=NOT_IN_GROUP))
                continue
            identity = f"{press}:{card.id}"
            again = card_decisions.find(database, identity) is not None
            if card.status != "pending" and not again:
                if card.id not in waiting:
                    left.append(CardLeft(approval_id=card.id, problem=ALREADY_DECIDED))
                    continue
                pressed(card.id)
                decided.append(_current(connection, card.id))
                continue
            one = ApprovalDecideParams(
                approval_id=card.id,
                expected_revision=member.expected_revision,
                decision=params.decision,
                decision_id=identity,
            )
            try:
                decided.append((await decide(connection, one)).card)
            except RpcError as refused:
                left.append(CardLeft(approval_id=card.id, problem=refused.message))
                continue
            if not again:
                pressed(card.id)
    return ApprovalDecideAllResult(cards=decided, left=left)
