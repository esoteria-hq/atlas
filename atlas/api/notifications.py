"""Authenticated socket handlers for the user's notification queue: each notice says what its card
needs and the card's heading, and opens that card."""

from __future__ import annotations

import sqlite3
from dataclasses import dataclass, field
from functools import partial
from typing import TYPE_CHECKING

from atlas.api.card_views import cards_viewed
from atlas.api.contracts.notifications import (
    NotificationAckParams,
    NotificationAckResult,
    NotificationClaimParams,
    NotificationClaimResult,
    TaskNotification,
)
from atlas.api.contracts.sync import NotificationDismissedPayload
from atlas.api.method_answers import after_the_answer, rpc
from atlas.store import (
    briefs,
    execution_cards,
    meetings,
    notifications,
    page_asks,
    primary_deliveries,
    tasks,
)
from atlas.store.approvals import find_card
from atlas.store.db import transaction
from atlas.tools.registry import parse_arguments
from atlas.tools.step_words import step_words

if TYPE_CHECKING:
    from atlas.api.ws import RpcConnection


def _append_unique(target: list[str], value: str | None) -> None:
    if value and value not in target:
        target.append(value)


def _undelivered_for_tasks(
    database: sqlite3.Connection, task_ids: list[str]
) -> list[tuple[str, str, str, str | None]]:
    if not task_ids:
        return []
    marks = ",".join("?" for _ in task_ids)
    rows = database.execute(
        f"SELECT id, task_id, session_id, card_id FROM task_notifications "
        f"WHERE delivered=0 AND task_id IN ({marks}) ORDER BY created_at ASC, id ASC",
        task_ids,
    ).fetchall()
    return [
        (str(row[0]), str(row[1]), str(row[2]), str(row[3]) if row[3] is not None else None)
        for row in rows
    ]


def _undelivered_for_session(
    database: sqlite3.Connection, session_id: str
) -> list[tuple[str, str, str, str | None]]:
    rows = database.execute(
        "SELECT id, task_id, session_id, card_id FROM task_notifications "
        "WHERE delivered=0 AND (session_id=? OR task_id IN ("
        "SELECT task_id FROM primary_deliveries WHERE session_id=?)) "
        "ORDER BY created_at ASC, id ASC",
        (session_id, session_id),
    ).fetchall()
    return [
        (str(row[0]), str(row[1]), str(row[2]), str(row[3]) if row[3] is not None else None)
        for row in rows
    ]


def _str_list() -> list[str]:
    return []


@dataclass
class _SettledNotices:
    notification_ids: list[str] = field(default_factory=_str_list)
    session_ids: list[str] = field(default_factory=_str_list)
    card_ids: list[str] = field(default_factory=_str_list)
    execution_ids: list[str] = field(default_factory=_str_list)


def _collect_settled(
    database: sqlite3.Connection,
    rows: list[tuple[str, str, str, str | None]],
    settled: _SettledNotices,
) -> None:
    for notice_id, task_id, session_id, card_id in rows:
        _append_unique(settled.notification_ids, notice_id)
        _append_unique(settled.session_ids, session_id)
        _append_unique(settled.card_ids, card_id)
        _append_unique(settled.execution_ids, execution_cards.owning_card(database, task_id))


async def claim(
    connection: RpcConnection, params: NotificationClaimParams
) -> NotificationClaimResult:
    briefs.publish(connection.database)
    database = connection.database
    viewing_session = params.viewing_session_id or viewed_page_session(connection, params)
    settled = _SettledNotices()
    with transaction(database):
        if params.viewing_document_id and (doc := briefs.get(database, params.viewing_document_id)):
            doc_tasks = [doc["task_id"]]
            doc_rows = _undelivered_for_tasks(database, doc_tasks)
            if doc_rows:
                notifications.settle(database, doc_tasks)
                _collect_settled(database, doc_rows, settled)
        viewed = {*params.viewing_execution_ids}
        if params.viewing_execution_id:
            viewed.add(params.viewing_execution_id)
        for card in sorted(viewed):
            family_tasks = [card, *(work for work, _, _ in execution_cards.family(database, card))]
            card_rows = _undelivered_for_tasks(database, family_tasks)
            if card_rows:
                notifications.settle(database, family_tasks)
                _append_unique(settled.execution_ids, card)
                _collect_settled(database, card_rows, settled)
        if viewing_session:
            session_rows = _undelivered_for_session(database, viewing_session)
            if session_rows:
                _collect_settled(database, session_rows, settled)
        notices = notifications.claim(
            connection.database,
            params.device_id,
            viewing_session,
            connection.accounts.clock().timestamp(),
        )
    if settled.notification_ids:
        after_the_answer(
            partial(
                connection.sessions.tell_every_client,
                NotificationDismissedPayload(
                    notification_ids=settled.notification_ids,
                    session_ids=settled.session_ids,
                    card_ids=settled.card_ids,
                    execution_ids=settled.execution_ids,
                    reason="claimed_elsewhere",
                ),
            )
        )
    waiting = [str(n.pop("waiting")) for n in notices]
    return NotificationClaimResult(
        notifications=[
            _build_notification(connection, n, needed)
            for n, needed in zip(notices, waiting, strict=True)
        ]
    )


def _build_notification(
    connection: RpcConnection, notice: dict[str, object], waiting: str
) -> TaskNotification:
    task_id = str(notice["task_id"])
    session_id = str(notice["session_id"])
    if (
        notice["kind"] == notifications.MESSAGE
        and (delivery := primary_deliveries.find(connection.database, task_id)) is not None
    ):
        notice.pop("card_id", None)
        return TaskNotification.model_validate(notice).model_copy(
            update={
                "session_id": delivery.session_id,
                "execution_id": None,
                "document_id": None,
                "meeting_id": None,
                "person_id": None,
                "card_id": None,
            }
        )
    return TaskNotification.model_validate(notice).model_copy(
        update=destinations(connection, task_id, session_id)
        | opened_card(connection, notice, waiting)
    )


def opened_card(
    connection: RpcConnection, notice: dict[str, object], waiting: str
) -> dict[str, str]:
    """The one card the notice opens (`card_id`) and the heading it reads now, `waiting` being the
    task that needs the user: for an approval its newest pending approval card, as Approvals shows
    it (a chat's own too, in that chat); for a question or a stuck card, that task, a "did it go
    through?" question reading as its card does, and none when no Atlas card owns it (its chat
    opens)."""
    database, work = connection.database, str(notice["task_id"])
    if posted := notice.pop("card_id", None):
        return {"card_id": str(posted)}
    owned = execution_cards.owning_card(database, work) is not None
    if notice["kind"] != "approval":
        heading = _unsure_heading(connection, waiting) if notice["kind"] == "question" else None
        return ({"card_id": waiting} if owned else {}) | ({"heading": heading} if heading else {})
    reviews = (
        execution_cards.reviews(database, work)
        if owned
        else [
            str(row[0])
            for row in database.execute(
                "SELECT r.card_id FROM action_reviews r JOIN approvals a ON a.id=r.card_id "
                "WHERE r.task_id=? ORDER BY a.created_at,a.rowid",
                (waiting,),
            )
        ]
    )
    pending = [
        card
        for review in reviews
        if (card := find_card(database, review)) and card.status == "pending"
    ]
    if not pending:
        return {}
    [view] = cards_viewed(database, pending[-1:], now=connection.accounts.clock().timestamp())
    return {"card_id": view.id} | ({"heading": view.heading} if view.heading else {})


def _unsure_heading(connection: RpcConnection, task_id: str) -> str | None:
    task = tasks.find(connection.database, task_id)
    if task is None or task.wait_reason != "reconciliation":
        return None
    if task.parent_id:
        return f"Did this go through: {task.instruction}?"
    unsure = [
        step
        for step in tasks.steps(connection.database, task.id)
        if step["status"] in {"started", "uncertain"}
    ]
    if not unsure:
        return None
    doing = step_words(unsure[0]["name"], parse_arguments(unsure[0]["arguments"]) or {}).doing
    return f"Did this go through: {doing}?"


def viewed_page_session(connection: RpcConnection, params: NotificationClaimParams) -> str | None:
    """The kept ask session of the meeting, document or person whose page is in front."""
    database = connection.database
    if params.viewing_meeting_id:
        return meetings.chat_session(database, params.viewing_meeting_id)
    if params.viewing_document_id:
        return page_asks.session(database, "document", params.viewing_document_id)
    if params.viewing_person_id:
        return page_asks.session(database, "person", params.viewing_person_id)
    return None


def destinations(connection: RpcConnection, task_id: str, session_id: str) -> dict[str, str | None]:
    """Where a notice opens: the run's result, its document, or the page whose ask it answers."""
    page = page_asks.page_of(connection.database, session_id)
    return {
        "execution_id": destination(connection, task_id),
        "document_id": document_destination(connection, task_id)
        or (page[1] if page and page[0] == "document" else None),
        "person_id": page[1] if page and page[0] == "person" else None,
        "meeting_id": meetings.meeting_for_chat(connection.database, session_id),
    }


async def acknowledge(
    connection: RpcConnection, params: NotificationAckParams
) -> NotificationAckResult:
    return NotificationAckResult(
        accepted=notifications.acknowledge(connection.database, params.device_id, params.ids)
    )


def destination(connection: RpcConnection, task_id: str) -> str | None:
    return execution_cards.owning_card(connection.database, task_id)


def document_destination(connection: RpcConnection, task_id: str) -> str | None:
    row = connection.database.execute(
        "SELECT id FROM briefs WHERE task_id=? AND stale=0 AND body!=''", (task_id,)
    ).fetchone()
    return row[0] if row else None


NOTIFICATION_ANSWERS = (
    rpc(
        "notification.claim",
        claim,
        ("Claim useful task notifications once across Devices; suppress the actively viewed chat."),
    ),
    rpc(
        "notification.ack",
        acknowledge,
        "Acknowledge delivered notices without rerunning their tasks.",
    ),
)
