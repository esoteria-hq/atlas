"""The user's Not now and Dismiss on an Atlas card (`execution.attention`), What Atlas did's list
of dismissed cards with Bring back (`trail.dismissed`, `trail.bring_back`), and the user's reason
on a Dismiss of a card of Atlas's own work (`trail.dismiss_reason`).
Not now is until 8am the next morning in the user's time zone, worked out here; a result's Dismiss
takes the approval cards its work prepared with it, and Bring back returns them together. An
approval card's own Not now and Dismiss are `approval.decide` (`ApprovalDesk`)."""

from __future__ import annotations

import sqlite3
from collections.abc import Iterable
from dataclasses import dataclass
from datetime import UTC, datetime
from functools import partial
from typing import TYPE_CHECKING, Literal, Protocol

from atlas import config
from atlas.api.contracts.executions import ExecutionAttentionParams, ExecutionAttentionResult
from atlas.api.contracts.rpc import RpcErrorCode
from atlas.api.contracts.trail import (
    DismissedCard,
    DismissedCardKind,
    TrailBringBackParams,
    TrailBringBackResult,
    TrailDismissedParams,
    TrailDismissedResult,
    TrailDismissReasonParams,
    TrailDismissReasonResult,
)
from atlas.api.method_answers import after_the_answer
from atlas.api.routines import Connection, RoutineAccounts
from atlas.api.rpc_errors import RpcError
from atlas.approvals.approvals import CardRefused
from atlas.memory import now_focus, rep_word
from atlas.memory.store import MemoryRefused
from atlas.store import (
    action_reviews,
    approval_attention,
    attention_budget,
    card_dismissals,
    execution_attention,
    execution_cards,
    next_checks,
    open_item_stuck,
    open_items,
    routine_states,
    stuck_cards,
    tasks,
    vault,
    wake_up_rows,
)
from atlas.store.approvals import find_card
from atlas.store.db import transaction
from atlas.store.lesson_offers import STOP_BRINGING

if TYPE_CHECKING:
    from atlas.api.approval_cards import ApprovalDesk
    from atlas.api.ws import RpcConnection


class DeskAccounts(RoutineAccounts, Protocol):
    @property
    def desk(self) -> ApprovalDesk: ...


class DeskConnection(Connection, Protocol):
    """A connection whose accounts take the user's decisions on approval cards."""

    @property
    def accounts(self) -> DeskAccounts: ...


@dataclass(frozen=True)
class _ItemResolution:
    resolution: Literal["fulfilled", "dropped"]
    evidence: str


_STOP_BRINGING_REASON = "The user asked Atlas to stop bringing these."
_STUCK_ITEM_KEYS = (next_checks.STUCK, open_item_stuck.STUCK_KEY)
_DISMISS_REASON_RESOLUTIONS: dict[card_dismissals.DismissReason, _ItemResolution] = {
    "already_handled": _ItemResolution(
        resolution="fulfilled",
        evidence="The user marked its card already handled.",
    ),
    "not_useful": _ItemResolution(
        resolution="dropped",
        evidence="The user marked its card not useful.",
    ),
    "stop_bringing": _ItemResolution(
        resolution="dropped",
        evidence=_STOP_BRINGING_REASON,
    ),
}


async def attention(
    connection: RpcConnection, params: ExecutionAttentionParams
) -> ExecutionAttentionResult:
    database, now = connection.database, connection.accounts.clock().timestamp()
    if execution_cards.find(database, params.task_id) is None:
        return await _chat_question(connection, params, now)
    _check_question(connection.database, params)
    try:
        if params.action != "dismiss":
            return _non_dismiss_attention(connection, params, now)
        await _stop_what_holds(connection, params.task_id)
        execution_attention.dismiss(database, params.task_id, now)
    except ValueError as error:
        raise RpcError(RpcErrorCode.INVALID_PARAMS, str(error)) from error
    pending_reviews = [
        card.id
        for card_id in execution_cards.reviews(database, params.task_id)
        if (card := find_card(database, card_id)) is not None and card.status == "pending"
    ]
    if execution_cards.atlas_initiated(database, params.task_id):
        attention_budget.mark_declined(
            database,
            params.task_id,
            now=now,
            suppress_topic=True,
            start_cooldown=bool(pending_reviews),
            reason="dismissed",
        )
    for card_id in pending_reviews:
        connection.accounts.desk.dismiss(card_id, by="pressed", with_card=params.task_id)
    after_the_answer(partial(connection.sessions.invalidate_pages, "cards", "trail"))
    return ExecutionAttentionResult(accepted=True)


def _non_dismiss_attention(
    connection: RpcConnection, params: ExecutionAttentionParams, now: float
) -> ExecutionAttentionResult:
    database = connection.database
    match params.action:
        case "not_now":
            until = execution_attention.next_morning(now, config.rep_timezone() or UTC)
            execution_attention.not_now(database, params.task_id, until)
            after_the_answer(partial(connection.sessions.invalidate_pages, "cards"))
            return ExecutionAttentionResult(accepted=True, until_at=until)
        case "back_now":
            back = execution_attention.back_now(database, params.task_id, now)
            if back:
                after_the_answer(partial(connection.sessions.invalidate_pages, "cards"))
            return ExecutionAttentionResult(accepted=back)
        case "pause_tracking" | "stop_tracking":
            changed = _track_less(connection, params, now)
            if changed:
                after_the_answer(partial(connection.sessions.invalidate_pages, "cards"))
            return ExecutionAttentionResult(accepted=changed)
        case "resume_tracking":
            card = execution_cards.find(database, params.task_id)
            if card is None or card.open_item_id is None:
                raise ValueError("This card follows no open item to resume.")
            next_checks.resume(database, card.open_item_id, now)
            after_the_answer(partial(connection.sessions.invalidate_pages, "cards"))
            return ExecutionAttentionResult(accepted=True)
        case "stop_bringing":
            return _stop_bringing_from_menu(connection, params.task_id, now)
        case "dismiss":
            raise ValueError("Dismiss is handled separately.")


def _stop_bringing_from_menu(
    connection: RpcConnection, task_id: str, now: float
) -> ExecutionAttentionResult:
    database = connection.database
    card = _own_work(database, "atlas", task_id)
    if not _stop_bringing(connection, [card]):
        return ExecutionAttentionResult(accepted=False)
    if _stop_monitoring_item(database, card.open_item_id, now):
        after_the_answer(partial(connection.sessions.invalidate_pages, "cards"))
    return ExecutionAttentionResult(accepted=True)


def _track_less(connection: RpcConnection, params: ExecutionAttentionParams, now: float) -> bool:
    database = connection.database
    card = execution_cards.find(database, params.task_id)
    item = open_items.get(database, card.open_item_id) if card and card.open_item_id else None
    if item is None or item.status != "open":
        raise ValueError("This card follows no open item to pause or stop.")
    paused = params.action == "pause_tracking"
    with transaction(database):
        open_items.change(
            database,
            item.id,
            item.revision,
            {
                "monitoring": "paused" if paused else "stopped",
                "inactive_reason": "The user paused it." if paused else "The user stopped it.",
                "check_at": None,
            },
            evidence="The user pressed " + ("Pause" if paused else "Stop") + " on its card.",
            task_id="",
            now=now,
        )
        _hold_item_checks(database, item.id, "paused" if paused else "stopped")
    return True


def _hold_item_checks(
    database: sqlite3.Connection, item_id: str, state: Literal["paused", "stopped"]
) -> None:
    for (routine_id,) in database.execute(
        "SELECT routine_id FROM open_item_checks WHERE item_id=?", (item_id,)
    ).fetchall():
        routine_states.hold(database, routine_id, state)


def _release_item_stuck_cards(database: sqlite3.Connection, item_id: str) -> None:
    for prefix in _STUCK_ITEM_KEYS:
        stuck_cards.release(database, prefix + item_id)


def _stop_monitoring_item(database: sqlite3.Connection, item_id: str | None, now: float) -> bool:
    if not item_id:
        return False
    item = open_items.get(database, item_id)
    if item is None or item.status != "open" or item.monitoring != "active":
        return False
    with transaction(database):
        _release_item_stuck_cards(database, item.id)
        open_items.change(
            database,
            item.id,
            item.revision,
            {
                "monitoring": "stopped",
                "inactive_reason": _STOP_BRINGING_REASON,
                "check_at": None,
            },
            evidence=_STOP_BRINGING_REASON,
            task_id="",
            now=now,
        )
        _hold_item_checks(database, item.id, "stopped")
    return True


def _own_work(
    database: sqlite3.Connection, card: DismissedCardKind, card_id: str
) -> execution_cards.Card:
    task = action_reviews.task_for(database, card_id) if card == "approval" else None
    task_id = card_id if card == "atlas" else task.id if task else None
    if task_id is None or execution_cards.owning_card(database, task_id) is None:
        raise ValueError("A chat's cards follow the chat: they take no reason.")
    owner = execution_cards.own_work_card(database, task_id)
    if owner is None:
        raise ValueError("Only a card Atlas brought on its own takes this: you asked for this one.")
    return owner


def _stop_rule(database: sqlite3.Connection, card: execution_cards.Card) -> str:
    base = STOP_BRINGING.format(card.title)
    row = wake_up_rows.find(database, card.origin_id) if card.origin_id else None
    row = row or wake_up_rows.first_of(database, card.task_id)
    if row is None:
        return base
    details: list[str] = []
    if row.sender and row.source != next_checks.SOURCE:
        details.append(f"from {row.sender}")
    if row.source and row.source != next_checks.SOURCE:
        details.append(f"via {row.source}")
    return f"{base} ({', '.join(details)})" if details else base


def _stop_bringing(connection: RpcConnection, cards: Iterable[execution_cards.Card]) -> bool:
    card_list = list(cards)
    now = connection.accounts.clock().timestamp()
    at = datetime.fromtimestamp(now, UTC)
    lines = sorted({_stop_rule(connection.database, card) for card in card_list})
    try:
        rep_word.add_lines(
            "preferences",
            lines,
            at=at,
            kept_out=lambda texts: vault.memory_refusal(connection.database, texts),
        )
    except MemoryRefused:
        return False
    for card in card_list:
        attention_budget.mark_declined(
            connection.database,
            card.task_id,
            now=now,
            suppress_topic=True,
            reason="stop_bringing",
        )
    return True


async def dismiss_reason(
    connection: RpcConnection, params: TrailDismissReasonParams
) -> TrailDismissReasonResult:
    """The user's reason on their Dismiss of cards of Atlas's own work, kept for each or for none,
    the last one kept; Stop bringing these is kept only once its rule is in Preferences, from the
    heading and origin of each work's card, every work's rule written together: a rule memory
    refuses keeps out every rule of the press, leaves the reasons as they were and answers not
    accepted."""
    database = connection.database
    try:
        owners = [_dismissed_own(database, params.card, card_id) for card_id in params.ids]
    except ValueError as error:
        raise RpcError(RpcErrorCode.INVALID_PARAMS, str(error)) from error
    if params.reason == "stop_bringing" and not _stop_bringing(connection, owners):
        return TrailDismissReasonResult(accepted=False)
    now = connection.accounts.clock().timestamp()
    with transaction(database):
        _record_dismiss_reasons(database, params)
        _apply_dismiss_reason_budget(connection, params.reason, owners, now)
        closed = _close_dismissed_items(database, params.reason, owners, now)
    if closed:
        after_the_answer(partial(connection.sessions.invalidate_pages, "cards"))
    return TrailDismissReasonResult(accepted=True)


def _close_dismissed_items(
    database: sqlite3.Connection,
    reason: card_dismissals.DismissReason,
    owners: list[execution_cards.Card],
    now: float,
) -> bool:
    outcome = _DISMISS_REASON_RESOLUTIONS.get(reason)
    if outcome is None:
        return False
    changed = False
    for owner in owners:
        if not owner.open_item_id:
            continue
        item = open_items.get(database, owner.open_item_id)
        if item is None or item.status != "open":
            continue
        _release_item_stuck_cards(database, item.id)
        open_items.change(
            database,
            item.id,
            item.revision,
            {},
            evidence=outcome.evidence,
            task_id="",
            now=now,
            resolution=outcome.resolution,
        )
        _hold_item_checks(database, item.id, "stopped")
        changed = True
    return changed


def _record_dismiss_reasons(database: sqlite3.Connection, params: TrailDismissReasonParams) -> None:
    for card_id in params.ids:
        card_dismissals.give_reason(database, card_id, params.reason)
        if params.card == "atlas":
            for child_id in card_dismissals.taken_with(database, card_id):
                card_dismissals.give_reason(database, child_id, params.reason)


def _apply_dismiss_reason_budget(
    connection: RpcConnection,
    reason: card_dismissals.DismissReason,
    owners: list[execution_cards.Card],
    now: float,
) -> None:
    database = connection.database
    if reason == "already_handled":
        now_dt = connection.accounts.clock()
        for owner in owners:
            attention_budget.recall_offer(database, owner.task_id, now=now)
            if owner.title:
                now_focus.record_handled(owner.title, now=now_dt)
    elif reason == "wrong_time":
        for owner in owners:
            attention_budget.recall_offer(database, owner.task_id, now=now)
    elif reason == "not_useful":
        for owner in owners:
            attention_budget.mark_declined(
                database, owner.task_id, now=now, suppress_topic=True, reason="not_useful"
            )


def _dismissed_own(
    database: sqlite3.Connection, card: DismissedCardKind, card_id: str
) -> execution_cards.Card:
    dismissal = card_dismissals.find(database, card_id)
    if dismissal is None or dismissal.card != card:
        raise ValueError("This card isn't dismissed, so it takes no reason.")
    if dismissal.withdrawn_reason is not None:
        raise ValueError("Atlas took this card off itself, so it takes no reason.")
    return _own_work(database, card, card_id)


async def _chat_question(
    connection: RpcConnection, params: ExecutionAttentionParams, now: float
) -> ExecutionAttentionResult:
    from atlas.api import task_methods
    from atlas.api.contracts.tasks import TaskContinueParams

    database = connection.database
    _check_question(database, params, required=True)
    try:
        if params.action == "not_now":
            until = execution_attention.next_morning(now, config.rep_timezone() or UTC)
            execution_attention.question_not_now(database, params.task_id, until)
            return ExecutionAttentionResult(accepted=True, until_at=until)
        if params.action == "back_now":
            execution_attention.question_back_now(database, params.task_id)
            return ExecutionAttentionResult(accepted=True)
        if params.action != "dismiss":
            raise ValueError("A chat question only takes Not now, Bring back, or Dismiss.")
        execution_attention.chat_question(database, params.task_id)
    except ValueError as error:
        raise RpcError(RpcErrorCode.INVALID_PARAMS, str(error)) from error
    stopped = await task_methods.stop(
        connection, TaskContinueParams(task_id=params.task_id), keep_open_items=True
    )
    return ExecutionAttentionResult(accepted=stopped.accepted)


def _check_question(
    database: sqlite3.Connection, params: ExecutionAttentionParams, *, required: bool = False
) -> None:
    target = params.question_task_id or params.task_id
    question = execution_attention.question_id(database, target)
    if params.question_task_id:
        work = execution_cards.owning_card(database, target)
        if work != params.task_id:
            raise RpcError(RpcErrorCode.INVALID_PARAMS, "This question belongs to different work.")
    task = tasks.find(database, target)
    asking = (
        task is not None
        and task.status == "waiting"
        and task.wait_reason == "answer"
        and question is not None
    )
    if (required or params.question_id is not None or asking) and (
        not asking or not question or params.question_id != question
    ):
        raise RpcError(
            RpcErrorCode.INVALID_PARAMS, "This question changed. Review its current question."
        )


async def _stop_what_holds(connection: RpcConnection, card_id: str) -> None:
    from atlas.api import task_methods
    from atlas.api.contracts.tasks import TaskContinueParams

    for work in execution_attention.to_stop(connection.database, card_id):
        await task_methods.stop(connection, TaskContinueParams(task_id=work), keep_open_items=True)


async def dismissed(
    connection: RpcConnection, _params: TrailDismissedParams
) -> TrailDismissedResult:
    return TrailDismissedResult(
        cards=[
            DismissedCard(
                card=each.card,
                id=each.card_id,
                heading=each.heading,
                dismissed_at=each.dismissed_at,
                withdrawn_reason=each.withdrawn_reason,
            )
            for each in card_dismissals.listed(connection.database)
        ]
    )


async def bring_back(
    connection: RpcConnection, params: TrailBringBackParams
) -> TrailBringBackResult:
    desk, database = connection.accounts.desk, connection.database
    try:
        if params.card == "approval":
            execution_attention.approval_may_come_back(
                database, params.id, connection.accounts.clock().timestamp()
            )
            desk.bring_back(params.id)
            after_the_answer(partial(connection.sessions.invalidate_pages, "trail"))
            return TrailBringBackResult(accepted=True)
        brought = execution_attention.bring_back(
            database, params.id, connection.accounts.clock().timestamp()
        )
    except (ValueError, CardRefused) as error:
        raise RpcError(RpcErrorCode.INVALID_PARAMS, str(error)) from error
    for card_id in brought.taken:
        try:
            desk.bring_back(card_id)
        except CardRefused:
            card_dismissals.forget(database, card_id)
    after_the_answer(partial(connection.sessions.invalidate_pages, "cards", "trail"))
    return TrailBringBackResult(accepted=True, brought=brought.kind)


def wake(database: sqlite3.Connection, now: float, desk: ApprovalDesk) -> None:
    """Every card whose morning came is back as it was, and each approval card among them is shown
    again wherever it was (`approval.update`). Run by `execution.list`, `approval.list` and the
    recovery loop."""
    execution_attention.wake(database, now)
    for card_id in approval_attention.wake(database, now):
        if card := find_card(database, card_id):
            desk.published(card)
