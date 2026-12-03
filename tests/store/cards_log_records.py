"""Atlas's own work recorded for the Cards log tests the way the engine records it: an app's change
admitted as a Wake-up with its card (as `proactive.events.enqueue` does), a Finding shown, a
question asked, the drafts and Results its work made, the user's replies on the thread, a change
the Decision model left asleep, a chat of the user's and a routine's run."""

import json
import sqlite3
import uuid
from contextlib import closing
from datetime import UTC, datetime

from atlas.store import (
    action_reviews,
    approvals,
    card_seen,
    execution_cards,
    observations,
    requested_actions,
    sessions,
    tasks,
)
from atlas.store.db import connect, transaction
from tests.api.document_records import card_of_run, routine, run_of, work

AT = datetime(2026, 11, 16, 15, 0, tzinfo=UTC)
NOW = AT.timestamp()
HOUR = 3600.0
DAY = 24 * HOUR
DANA = "dana@globex.com"


def change(thread: str, *, at: float = NOW, sender: str = DANA, by_user: bool = False) -> str:
    """An email on `thread` Atlas was told of at `at`, the user's own when `by_user`; its row."""
    version = uuid.uuid4().hex
    context: dict[str, object] = {
        "message": {"thread_id": thread, "subject": "Pricing", "sender": {"address": sender}},
        "from_user": by_user,
    }
    with closing(connect()) as database:
        seen = observations.Observation("mail.changed", "acme-mail", version, version, at, context)
        return observations.receive(database, seen, at).id


def users_reply(thread: str, at: float) -> None:
    change(thread, at=at, sender="rowan@acme.com", by_user=True)


def asleep(thread: str, *, at: float = NOW) -> str:
    """An email on `thread` the Decision model left asleep, as it keeps its verdict."""
    row = change(thread, at=at)
    with closing(connect()) as database, transaction(database):
        database.execute(
            "INSERT INTO ambient_decisions(observation_id,decided_at,woke,scores_json,item_id,"
            "model) VALUES(?,?,0,'{}',NULL,'decider')",
            (row, at),
        )
        database.execute(
            "UPDATE proactive_observations SET admitted=1,closed_reason=? WHERE id=?",
            ("Nothing worth a look.", row),
        )
    return row


def wake_up(thread: str, *, at: float = NOW, title: str = "Dana asked about pricing") -> str:
    """A Wake-up an email on `thread` started at `at`, with its card; the card's task id."""
    row = change(thread, at=at)
    with closing(connect()) as database, transaction(database):
        task = _recorded_work(database, title, at)
        observations.admit(database, row, task.id)
        database.execute(
            "INSERT INTO execution_cards(task_id,routine_id,title,scheduled_at,origin_kind,"
            "origin_id) VALUES(?,NULL,?,?,'event',?)",
            (task.id, title, at, row),
        )
    return task.id


def _recorded_work(database: sqlite3.Connection, title: str, at: float) -> tasks.Task:
    """A Wake-up's work as history, in the caller's transaction: a running engine never sees it
    half made, and its lease runs far ahead, so the engine's recovery never takes it up and runs
    it (as `toolset` "event", which no run has, it would fail into a card of its own)."""
    session = uuid.uuid4().hex
    sessions.create_session(database, session, source="event", model="gpt", now=at)
    sessions.set_title(database, session, title, source="rep")
    message = sessions.add_message(database, session, sessions.Message("user", title), now=at)
    task = tasks.begin(
        database,
        session_id=session,
        message_id=message,
        instruction=title,
        trigger="event",
        toolset="event",
        owner="atlas",
        now=at,
    )
    database.execute("UPDATE tasks SET lease_until=? WHERE id=?", (at + 365 * 86400, task.id))
    return task


def ended(task_id: str, *, at: float = NOW) -> None:
    """The work ended, done."""
    with closing(connect()) as database, transaction(database):
        database.execute(
            "UPDATE tasks SET status='completed',updated_at=? WHERE id=?", (at, task_id)
        )


def finding(task_id: str, *, at: float = NOW, words: str = "Dana asked for Q4 pricing.") -> None:
    """The work's card says what it found, and comes in front of the user."""
    with closing(connect()) as database:
        execution_cards.communicate(
            database,
            task_id,
            title="Dana asked for Q4 pricing",
            text=words,
            category="grow",
            reason="An open deal",
            quiet=False,
        )
        execution_cards.surface(database, task_id, at)
        database.commit()
    ended(task_id, at=at)


def asks(task_id: str, *, at: float = NOW) -> None:
    """The work asks the user a question on its card and waits for the answer."""
    question = {"questions": [{"question": "Which price list?", "options": ["2025", "2026"]}]}
    with closing(connect()) as database, transaction(database):
        database.execute(
            "INSERT INTO task_steps VALUES (?,?,?,?,'completed',NULL)",
            (task_id, "call-ask", "AskUserQuestion", json.dumps(question)),
        )
        database.execute(
            "UPDATE tasks SET status='waiting',wait_reason='answer',updated_at=? WHERE id=?",
            (at, task_id),
        )
    with closing(connect()) as database:
        execution_cards.surface(database, task_id, at)
        database.commit()


def answered(task_id: str, *, at: float) -> None:
    """The user answered the card's question, kept as `task.continue` keeps it."""
    with closing(connect()) as database, transaction(database):
        database.execute(
            "INSERT OR IGNORE INTO execution_answers VALUES(?,?,?,?,?)",
            (task_id, "call-ask", "[]", "2026", at),
        )
        database.execute("UPDATE tasks SET status='ready',wait_reason=NULL WHERE id=?", (task_id,))


EMAIL = {
    "to": [DANA],
    "cc": [],
    "bcc": [],
    "subject": "Re: Pricing",
    "body": "Hi Dana,\n\nOur Q4 pricing is attached.\n\nRowan",
    "thread_id": "pricing",
}


def draft(task_id: str, *, at: float = NOW) -> str:
    """A reply the card's work drafted for the user's yes; its card id."""
    with closing(connect()) as database:
        task = tasks.find(database, task_id)
        assert task is not None
        card = approvals.create_card(
            database,
            session_id=task.session_id,
            tool_call_id=uuid.uuid4().hex,
            connection_id="acme-mail",
            account="rowan@acme.com",
            kind="email.send",
            payload=EMAIL,
            summary=f"Email to {DANA}: Re: Pricing",
            now=at,
        )
        action_reviews.bind(database, card.id, task)
        database.execute(
            "UPDATE tasks SET status='waiting',wait_reason='approval',updated_at=? WHERE id=?",
            (at, task_id),
        )
        database.commit()
        execution_cards.surface(database, task_id, at)
        database.commit()
        return card.id


def result(task_id: str, *, at: float = NOW) -> str:
    """A reply the card's work sent with nobody deciding: the user's rule let it go."""
    with closing(connect()) as database:
        task = tasks.find(database, task_id)
        assert task is not None
        card = approvals.create_card(
            database,
            session_id=task.session_id,
            tool_call_id=uuid.uuid4().hex,
            connection_id="acme-mail",
            account="rowan@acme.com",
            kind="email.send",
            payload=EMAIL,
            summary=f"Email to {DANA}: Re: Pricing",
            now=at,
        )
        requested_actions.record(
            database, card.id, task.id, requested_actions.Allowed("rule", "Reply to Dana freely")
        )
        approvals.start_sending(database, card.id, EMAIL, now=at)
        approvals.finish(database, card.id, "sent", result_id="sent-1")
        database.commit()
    ended(task_id, at=at)
    return card.id


def sent(card_id: str, *, at: float, body: str | None = None) -> None:
    """The user pressed Send, after changing the body to `body` when given, and it went."""
    payload = {**EMAIL, "body": body} if body is not None else EMAIL
    with closing(connect()) as database:
        approvals.start_sending(database, card_id, payload, now=at, by="pressed")
        approvals.finish(database, card_id, "sent", result_id="sent-1")
        database.commit()


def send_failed(card_id: str, *, at: float) -> None:
    with closing(connect()) as database:
        approvals.start_sending(database, card_id, EMAIL, now=at, by="pressed")
        approvals.finish(database, card_id, "failed", problem="Gmail refused it.")
        database.commit()


def seen(card_id: str, card: card_seen.SeenCardKind, *, at: float) -> None:
    with closing(connect()) as database:
        card_seen.mark(database, [(card_id, card)], now=at)


def users_chat(*, at: float = NOW) -> str:
    """A chat of the user's with a draft in it; the draft's card id."""
    task = work("chat", "Email Dana the pricing", datetime.fromtimestamp(at, UTC))
    with closing(connect()) as database:
        card = approvals.create_card(
            database,
            session_id=task.session_id,
            tool_call_id=uuid.uuid4().hex,
            connection_id="acme-mail",
            account="rowan@acme.com",
            kind="email.send",
            payload=EMAIL,
            summary=f"Email to {DANA}: Re: Pricing",
            now=at,
        )
        action_reviews.bind(database, card.id, task)
        database.commit()
        return card.id


def routine_run(*, at: float = NOW) -> str:
    """A run of a routine the user saved, with its card: the user asked for that work."""
    when = datetime.fromtimestamp(at, UTC)
    routine_id = routine("Weekly pipeline read", when)
    run = run_of(routine_id, when)
    card_of_run(run, routine_id, when)
    finding(run.id, at=at)
    return run.id
