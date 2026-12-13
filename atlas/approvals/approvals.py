"""propose(...) -> approval card; approve / dismiss; execute an approved card, each kind as its
entry in `carrying` says.

A tool proposes and returns at once (docs/adr/2026-10-09-proposing-never-blocks-a-run.md).
"""

import logging
import sqlite3
from collections.abc import Mapping, Sequence
from dataclasses import replace
from typing import Any

from atlas.approvals import (
    card_summaries,
    card_worth,
    clay_research,
    cost_cards,
    email_draft_saves,
    purchases,
)
from atlas.approvals.approval_authority import (
    AlreadyDecided as AlreadyDecided,
)
from atlas.approvals.approval_authority import (
    CardRefused as CardRefused,
)
from atlas.approvals.approval_authority import (
    Changed as Changed,
)
from atlas.approvals.approval_authority import (
    NeedsAClick as NeedsAClick,
)
from atlas.approvals.approval_authority import (
    NoSuchCard as NoSuchCard,
)
from atlas.approvals.approval_authority import already_decided as already_decided
from atlas.approvals.approval_authority import (
    check_approval as check_approval,
)
from atlas.approvals.approval_authority import (
    check_revision as check_revision,
)
from atlas.approvals.approval_authority import (
    click_only as click_only,
)
from atlas.approvals.approval_authority import target_card
from atlas.approvals.approval_authority import waiting_card as waiting_card
from atlas.approvals.card_endings import finish
from atlas.approvals.carrying import MAX_ATTACHED as MAX_ATTACHED
from atlas.approvals.carrying import STILL_RATE_LIMITING as STILL_RATE_LIMITING
from atlas.approvals.carrying import UNKNOWN as UNKNOWN
from atlas.approvals.carrying import UNKNOWN_CHANGE as UNKNOWN_CHANGE
from atlas.approvals.carrying import UNKNOWN_NOTE as UNKNOWN_NOTE
from atlas.approvals.carrying import UNKNOWN_SLACK as UNKNOWN_SLACK
from atlas.approvals.carrying import UNKNOWN_TEXT as UNKNOWN_TEXT
from atlas.approvals.carrying import CarriedByItsRun as CarriedByItsRun
from atlas.approvals.carrying import carrying
from atlas.approvals.carrying import edited as edited
from atlas.approvals.carrying import taking_the_send as taking_the_send
from atlas.approvals.spend_approval import PasskeyAssertion
from atlas.card_kinds import KINDS, CardKind
from atlas.connections.reach import Reach, Using, reach_by_id
from atlas.devices.devices import Devices
from atlas.integrations.errors import AuthorityChanged
from atlas.store import action_permissions, action_reviews, attention_budget, failed_cards
from atlas.store import approvals as cards
from atlas.store import email_draft_saves as stored_draft_saves
from atlas.store import purchases as purchase_store
from atlas.store.approvals import Card, DecidedBy, JsonObject

logger = logging.getLogger(__name__)


def propose(
    database: sqlite3.Connection,
    *,
    session_id: str,
    tool_call_id: str,
    reach: Reach,
    kind: CardKind,
    payload: JsonObject,
    summary: str,
    now: float,
    account: str | None = None,
    card_id: str | None = None,
    reaching: Sequence[str] = (),
) -> Card:
    """A pending card for the user; nothing is done until they approve it. `account` names where
    it acts when the connection has no address; `card_id` is set when the tool needed the id
    first; `reaching` is who it reaches when the payload doesn't say."""
    card = cards.create_card(
        database,
        session_id=session_id,
        tool_call_id=tool_call_id,
        connection_id=reach.connection.id,
        account=account or reach.account,
        kind=kind,
        payload=payload,
        summary=summary,
        now=now,
        card_id=card_id,
    )
    card_worth.value(database, card, reaching=reaching)
    return card


def propose_on_device(
    database: sqlite3.Connection,
    *,
    session_id: str,
    tool_call_id: str,
    device_id: str,
    device_name: str,
    kind: CardKind,
    payload: JsonObject,
    summary: str,
    now: float,
) -> Card:
    card = cards.create_card(
        database,
        session_id=session_id,
        tool_call_id=tool_call_id,
        connection_id=device_id,
        account=device_name,
        kind=kind,
        payload=payload,
        summary=summary,
        now=now,
    )
    card_worth.value(database, card)
    return card


def approve(
    database: sqlite3.Connection,
    card_id: str,
    edits: Mapping[str, Any],
    *,
    now: float,
    by: DecidedBy | None = "pressed",
    expected_revision: int | None = None,
    passkey: PasskeyAssertion | None = None,
) -> Card:
    """`by` None records a scoped yes without a click; its caller must establish that scope
    first. Raises NeedsAClick for a spoken yes on a click-only card, NeedsAPasskey for a spend
    without `passkey`, and CardRefused when the card is unknown, decided, or can't take an edit."""
    card = waiting_card(database, card_id)
    check_revision(card, expected_revision)
    payload = edited(card, edits)
    effective = target_card(card, payload)
    check_approval(database, card, payload, now=now, by=by, passkey=passkey)
    switched = effective.connection_id != card.connection_id
    approved = cards.start_sending(
        database,
        card.id,
        payload,
        now=now,
        by=by,
        expected_revision=card.content_revision,
        summary=card_summaries.following(card, payload),
        connection_id=effective.connection_id if switched else None,
        account=effective.account if switched else None,
    )
    if approved is None:
        current = cards.find_card(database, card_id)
        if current is not None:
            check_revision(current, card.content_revision)
        raise already_decided(database, card_id)
    if by is not None:
        attention_budget.record_approval_outcome(database, card.id, outcome="acted", now=now)
    return approved


def dismiss(
    database: sqlite3.Connection,
    card_id: str,
    *,
    now: float,
    by: DecidedBy | None,
    problem: str | None = None,
) -> Card:
    """The user's no, pressed or spoken; `by` is None when Atlas withdraws the card itself, with
    `problem` saying why when there is more to say."""
    waiting_card(database, card_id)
    dismissed = cards.dismiss(database, card_id, now=now, by=by, problem=problem)
    if dismissed is None:
        raise already_decided(database, card_id)
    if by is not None:
        attention_budget.record_approval_outcome(
            database, card_id, outcome="declined", now=now, reason="approval_dismissed"
        )
    return dismissed


def bring_back(database: sqlite3.Connection, card_id: str, *, now: float) -> Card:
    """The user's dismissed card waits for their yes again (or returns as a stuck failed card
    when it was dismissed after failing). Raises CardRefused when it isn't dismissed, its work
    was stopped or changed since, or what it held was let go."""
    card = cards.find_card(database, card_id)
    if card is None:
        raise CardRefused("This card isn't dismissed.")
    if card.status == "failed":
        restored = failed_cards.undismiss(database, card_id)
        if restored is None:
            raise CardRefused("This card isn't dismissed.")
        return restored
    if card.status != "dismissed":
        raise CardRefused("This card isn't dismissed.")
    if (let_go := carrying(card.kind).let_go(card)) is not None:
        raise CardRefused(let_go)
    try:
        action_reviews.check(database, card_id)
    except AuthorityChanged as error:
        raise CardRefused(str(error)) from error
    back = cards.undismiss(database, card_id)
    if back is None:
        raise CardRefused("This card isn't dismissed.")
    attention_budget.record_approval_outcome(database, card_id, outcome="recalled", now=now)
    return back


async def execute(card: Card, using: Using, devices: Devices) -> Card:
    """Carry out an approved (`sending`) card and record it sent, failed or unknown. Never raises
    for the provider's sake."""
    using = replace(
        using, before_request=action_permissions.guard(using.database, card, using.before_request)
    )
    carried = carrying(card.kind)
    await carried.waits_for(card, using)
    try:
        if using.before_request:
            using.before_request()
    except AuthorityChanged as error:
        return finish(card, using, "failed", problem=str(error))
    return await carried.route(card, using, devices)


async def release(card: Card, using: Using) -> None:
    """A dismissed card lets go of what it held (a parked page, a Link spend request). Never
    raises."""
    await carrying(card.kind).release(card, using)


def settle_interrupted(database: sqlite3.Connection) -> None:
    """At start: cards the last process left sending become unknown and are never retried, but
    for the spends `carried_on` returns."""
    purchase_store.settle_left_paying(
        database, purchases.RAMP, problem=purchases.UNKNOWN_RAMP_PURCHASE
    )
    stored_draft_saves.settle_interrupted(database)
    cards.settle_interrupted(
        database,
        unknown={kind: carrying(kind).unknown for kind in KINDS},
        other=UNKNOWN_CHANGE,
        carrying_on=cost_cards.under_way(database),
    )


def interrupted(database: sqlite3.Connection, card_id: str) -> Card | None:
    """Mark a card whose carrying out broke part way unknown, since it may have gone. None when it
    had already ended."""
    card = cards.find_card(database, card_id)
    if card is None:
        return None
    return cards.finish(database, card_id, "unknown", problem=carrying(card.kind).unknown)


def carried_on(database: sqlite3.Connection) -> list[Card]:
    """At start, after `settle_interrupted`: the cards left `sending`, for `carry_on` to finish."""
    under_way = cost_cards.under_way(database)
    found = (cards.find_card(database, card_id) for card_id in under_way)
    return [card for card in found if card is not None and card.status == "sending"]


async def carry_on(card: Card, using: Using) -> Card:
    """Finish a card the last process left part way, as `execute` does. Never raises for the
    provider's sake."""
    reach = reach_by_id(using, card.connection_id) if card.connection_id else None
    if reach is None:
        problem = (
            f"{card.payload['app']} was disconnected while Atlas was checking on it."
            f" {clay_research.CHECK_CLAY}"
        )
        return finish(card, using, "unknown", problem=problem)
    spent = await cost_cards.carry_on(card, reach, using.database)
    logger.info("carried on a credits.spend card: %s", spent.status)
    return finish(card, using, spent.status, problem=spent.problem, outcome=spent.outcome)


async def save_to_drafts(
    card_id: str,
    using: Using,
    *,
    now: float,
    edits: Mapping[str, Any] | None = None,
    expected_revision: int | None = None,
) -> Card:
    """Save the reviewed email snapshot to Drafts once, sending nothing. Raises CardRefused
    before claiming a stale card; a refused save waits again, an uncertain save stays unknown."""
    saved = await email_draft_saves.save(
        card_id, using, now=now, edits=edits or {}, expected_revision=expected_revision
    )
    attention_budget.record_approval_outcome(using.database, card_id, outcome="acted", now=now)
    return saved
