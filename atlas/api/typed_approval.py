"""Conversational typed "yes" on a single open non-floor approval card in a chat."""

from __future__ import annotations

import sqlite3
from collections.abc import AsyncIterator
from typing import TYPE_CHECKING

from atlas.api import question_notes
from atlas.api.contracts.sessions import PromptSubmitParams, PromptSubmitResult
from atlas.api.live_sessions import LiveSession
from atlas.api.task_admission import refuse_if_paused
from atlas.approvals import approvals
from atlas.harness.agent import Run
from atlas.harness.control import RunControl
from atlas.harness.events import MessageComplete, MessageDelta, RunEvent
from atlas.store import review_visibility, sent_messages, tasks
from atlas.store import sessions as stored
from atlas.store.approvals import Card, cards_of_session
from atlas.store.db import transaction
from atlas.tools.action_decision import floor

if TYPE_CHECKING:
    from atlas.api.ws import RpcConnection

CLICK_ONLY_REPLY = "This one needs a click. Press the button on the card above to continue."

_PLAIN_AFFIRMATIVES: frozenset[str] = frozenset(
    {
        "yes",
        "yeah",
        "yep",
        "yup",
        "sure",
        "ok",
        "okay",
        "go ahead",
        "send it",
        "do it",
        "approve",
        "approved",
        "looks good",
        "lgtm",
        "ship it",
        "yes please",
        "yes, go ahead",
        "yes, send it",
        "yes, do it",
    }
)


def is_plain_affirmative(text: str) -> bool:
    """Whether `text` is a short, unambiguous typed yes with no edits, conditions, or questions."""
    normalized = " ".join(text.strip().casefold().split())
    if normalized.endswith((".", "!")):
        normalized = normalized[:-1].rstrip()
    return normalized in _PLAIN_AFFIRMATIVES


def open_chat_cards(database: sqlite3.Connection, session_id: str) -> list[Card]:
    """Every visible pending approval card in `session_id`, across all families."""
    pending = [card for card in cards_of_session(database, session_id) if card.status == "pending"]
    if not pending:
        return []
    hidden = review_visibility.hidden_cards(database, [card.id for card in pending])
    return [card for card in pending if card.id not in hidden]


def needs_a_click(card: Card) -> bool:
    """Whether `card` requires a button press and cannot be approved by typing in chat."""
    return approvals.click_only(card.kind, card.payload) or floor.keeps_its_card(
        card.kind, card.payload
    )


def try_handle(
    connection: RpcConnection,
    session: LiveSession,
    params: PromptSubmitParams,
) -> PromptSubmitResult | None:
    """Approve a single open non-floor card directly when the user types a plain affirmative, or
    refuse cleanly when the card requires a click. Returns None to fall through to a normal run."""
    if not _is_plain_typed_prompt(params):
        return None
    database = connection.database
    current = tasks.current(database, session.id)
    refuse_if_paused(current)
    if _question_waiting(database, current):
        return None
    open_cards = open_chat_cards(database, session.id)
    if len(open_cards) != 1:
        return None
    [card] = open_cards
    if needs_a_click(card):
        return _complete_turn(connection, session, params, CLICK_ONLY_REPLY)
    try:
        connection.accounts.desk.typed_yes(card.id)
    except approvals.CardRefused as refused:
        return _complete_turn(connection, session, params, str(refused))
    return _complete_turn(connection, session, params, f"Approved: {card.summary}.")


def _is_plain_typed_prompt(params: PromptSubmitParams) -> bool:
    return (
        params.on_screen is None
        and params.truncate_before_message_id is None
        and not params.file_ids
        and params.execution_id is None
        and params.canvas_selection is None
        and not params.review_comments
        and is_plain_affirmative(params.text)
    )


def _question_waiting(database: sqlite3.Connection, task: tasks.Task | None) -> bool:
    return (
        task is not None
        and task.status == "waiting"
        and task.wait_reason == "answer"
        and bool(question_notes.waiting(database, task))
    )


def _complete_turn(
    connection: RpcConnection,
    session: LiveSession,
    params: PromptSubmitParams,
    reply_text: str,
) -> PromptSubmitResult:
    database = connection.database
    now = connection.now()
    with transaction(database):
        message_id = stored.add_message(
            database, session.id, stored.Message("user", params.text), now=now
        )
        if reply_text:
            stored.add_message(
                database, session.id, stored.Message("assistant", reply_text), now=now
            )
        if params.client_message_id is not None:
            sent_messages.record(
                database, session.id, params.client_message_id, message_id, "streaming"
            )
    connection.attach(session)
    session.start_run(params.text, _instant_run(message_id, reply_text))
    return PromptSubmitResult(status="streaming", message_id=message_id)


async def _instant_events(reply_text: str) -> AsyncIterator[RunEvent]:
    if reply_text:
        yield MessageDelta(reply_text)
    yield MessageComplete("complete", reply_text)


def _instant_run(message_id: int, reply_text: str) -> Run:
    return Run(
        message_id=message_id,
        events=_instant_events(reply_text),
        control=RunControl(),
    )
