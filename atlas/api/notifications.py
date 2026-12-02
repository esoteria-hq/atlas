"""Authenticated socket handlers for the rep's notification queue: each notice says what its card
needs and the card's heading, and opens that card."""

from atlas.api.card_views import cards_viewed
from atlas.api.contracts.notifications import (
    NotificationAckParams,
    NotificationAckResult,
    NotificationClaimParams,
    NotificationClaimResult,
    TaskNotification,
)
from atlas.api.contracts.registry_desktop import NOTIFICATION_ACK, NOTIFICATION_CLAIM
from atlas.api.method_answers import answered_by
from atlas.api.routines import Connection
from atlas.store import (
    briefs,
    execution_cards,
    meetings,
    notifications,
    page_asks,
    tasks,
)
from atlas.store.approvals import find_card
from atlas.store.db import transaction
from atlas.tools.registry import parse_arguments
from atlas.tools.step_words import step_words


async def claim(connection: Connection, params: NotificationClaimParams) -> NotificationClaimResult:
    briefs.publish(connection.database)
    database = connection.database
    with transaction(database):
        if params.viewing_document_id and (doc := briefs.get(database, params.viewing_document_id)):
            notifications.settle(database, [doc["task_id"]])
        viewed = {*params.viewing_execution_ids}
        if params.viewing_execution_id:
            viewed.add(params.viewing_execution_id)
        for card in viewed:
            notifications.settle(
                database, [card, *(work for work, _, _ in execution_cards.family(database, card))]
            )
    notices = notifications.claim(
        connection.database,
        params.device_id,
        params.viewing_session_id or viewed_page_session(connection, params),
        connection.accounts.clock().timestamp(),
    )
    waiting = [str(n.pop("waiting")) for n in notices]
    return NotificationClaimResult(
        notifications=[
            TaskNotification.model_validate(n).model_copy(
                update=destinations(connection, str(n["task_id"]), str(n["session_id"]))
                | opened_card(connection, n, needed)
            )
            for n, needed in zip(notices, waiting, strict=True)
        ]
    )


def opened_card(connection: Connection, notice: dict[str, object], waiting: str) -> dict[str, str]:
    """The one card the notice opens (`card_id`) and the heading it reads now, `waiting` being the
    task that needs the rep: for an approval its newest pending approval card, as Approvals shows
    it (a chat's own too, in that chat); for a question or a stuck card, that task, a "did it go
    through?" question reading as its card does, and none when no Atlas card owns it (its chat
    opens)."""
    database, work = connection.database, str(notice["task_id"])
    if posted := notice.pop("card_id", None):
        # An approval card Atlas posted by itself (a renewal quote): the notice opens it.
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


def _unsure_heading(connection: Connection, task_id: str) -> str | None:
    """A "did it go through?" question's heading, as its card reads: what the step was doing, or
    a helper's by what that helper was doing; None for work not waiting on one."""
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


def viewed_page_session(connection: Connection, params: NotificationClaimParams) -> str | None:
    """The kept ask session of the meeting, document or person whose page is in front."""
    database = connection.database
    if params.viewing_meeting_id:
        return meetings.chat_session(database, params.viewing_meeting_id)
    if params.viewing_document_id:
        return page_asks.session(database, "document", params.viewing_document_id)
    if params.viewing_person_id:
        return page_asks.session(database, "person", params.viewing_person_id)
    return None


def destinations(connection: Connection, task_id: str, session_id: str) -> dict[str, str | None]:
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
    connection: Connection, params: NotificationAckParams
) -> NotificationAckResult:
    return NotificationAckResult(
        accepted=notifications.acknowledge(connection.database, params.device_id, params.ids)
    )


def destination(connection: Connection, task_id: str) -> str | None:
    return execution_cards.owning_card(connection.database, task_id)


def document_destination(connection: Connection, task_id: str) -> str | None:
    row = connection.database.execute(
        "SELECT id FROM briefs WHERE task_id=? AND stale=0 AND body!=''", (task_id,)
    ).fetchone()
    return row[0] if row else None


NOTIFICATION_ANSWERS = (
    answered_by(NOTIFICATION_CLAIM, claim),
    answered_by(NOTIFICATION_ACK, acknowledge),
)
