"""A reply the user dismissed stays dismissed: work the user's own words didn't start that proposes
it again (from the same account, on the same thread, to the same people, answering the same email)
is refused and its card forgotten unseen, however long ago they dismissed it,
until a newer email arrives on the thread; the user's own request may propose it again. Asked at
the action decision's interface (`decide_card`)."""

import asyncio
import json
import sqlite3
import uuid
from datetime import UTC, datetime

import pytest

from atlas.memory.store import MemoryStore
from atlas.store import approvals, email_draft_saves, sessions, tasks
from atlas.store.approvals import Card, DecidedBy, create_card
from atlas.tools.action_decision.carry_out import carry_out
from atlas.tools.action_decision.decision import CardDecision, Refused, WaitsOnCard, Withdraws
from atlas.tools.action_decision.when_a_card_is_made import decide_card
from atlas.tools.registry import JsonObject, ToolContext

NOW = 1794111780.0  # 8 Nov 2026, 10:13 IST, when the user dismissed the first reply.
PROPOSED = json.dumps({"approval_id": "<its card>", "message": "Ready for the user's yes."})
KUSH = "1a154a40455a5fa8"


def _reply(
    answering: str | None = "m-kush-1",
    body: str = "Hey Kush, can we talk Wednesday?",
    to: str = "kush@brace.so",
) -> JsonObject:
    """A reply on Kush's thread answering `answering`; None when the thread couldn't be read."""
    return {
        "to": [to],
        "subject": "Re: love your work",
        "body": body,
        "thread_id": KUSH,
        "replying_to": {"message_id": answering, "sender": "Kush Thakker <kush@brace.so>"}
        if answering
        else None,
    }


@pytest.fixture
def database(database_in_memory: sqlite3.Connection) -> sqlite3.Connection:
    return database_in_memory


def _context(
    database: sqlite3.Connection,
    trigger: str,
    *,
    at: float = NOW + 120,
    parent: tasks.Task | None = None,
) -> ToolContext:
    """A call in a fresh run: the user's chat request (`chat`) or a Wake-up nobody asked for
    (`event`), as first discovery's batches are; with `parent`, a Subagent's job under it."""
    session = parent.session_id if parent else uuid.uuid4().hex
    if parent is None:
        sessions.create_session(
            database, session, source="chat" if trigger == "chat" else "job", model="m", now=at
        )
    message = sessions.add_message(database, session, sessions.Message("user", "Go"), now=at)
    task = tasks.begin(
        database,
        session_id=session,
        message_id=message,
        instruction="Go",
        trigger=trigger,
        toolset="child" if parent else "chat" if trigger == "chat" else "first_discovery",
        owner="runner",
        now=at,
        parent_id=parent.id if parent else None,
        subagent_type="knowledgeWork" if parent else None,
    )
    return ToolContext(
        session_id=session,
        memory=MemoryStore(),
        database=database,
        trigger=trigger,
        clock=lambda: datetime.fromtimestamp(at, UTC),
        tool_call_id="call-1",
        task=task,
    )


def _proposed(context: ToolContext, payload: JsonObject, *, account: str = "rowan") -> Card:
    return create_card(
        context.database,
        session_id=context.session_id,
        tool_call_id=context.tool_call_id,
        connection_id=f"google-{account}",
        account=f"{account}@gmail.com",
        kind="email.send",
        payload=payload,
        summary=f"Email to {payload['to'][0]}: {payload['subject']}",
        now=context.clock().timestamp(),
    )


def _dismissed(database: sqlite3.Connection, payload: JsonObject, by: DecidedBy | None) -> Card:
    """A card an earlier run proposed, which the user dismissed (`by`), or Atlas withdrew (None)."""
    card = _proposed(_context(database, "event", at=NOW - 120), payload)
    approvals.dismiss(database, card.id, now=NOW, by=by)
    return card


def _decide(card: Card, context: ToolContext) -> CardDecision:
    return asyncio.run(decide_card(card, PROPOSED, context))


def _status(database: sqlite3.Connection, card: Card) -> str | None:
    found = approvals.find_card(database, card.id)
    return found.status if found else None


def test_a_reply_the_user_dismissed_is_refused_when_atlas_proposes_it_again(
    database: sqlite3.Connection,
) -> None:
    """8 Nov: first discovery's next batch drafted the Kush reply the user had dismissed."""
    _dismissed(database, _reply(), "pressed")
    context = _context(database, "event")
    again = _proposed(context, _reply(body="Hey Kush, sorry for the slow reply."))

    decision = _decide(again, context)

    assert isinstance(decision, Refused)
    assert "dismissed" in decision.reason
    assert "kush@brace.so" in decision.reason
    asyncio.run(carry_out(decision, PROPOSED, context))
    # Forgotten unseen: nothing lists it, not even as withdrawn.
    assert _status(database, again) is None


def test_it_stays_refused_long_after_the_dismissal(database: sqlite3.Connection) -> None:
    _dismissed(database, _reply(), "pressed")
    context = _context(database, "event", at=NOW + 40 * 86400)

    assert isinstance(_decide(_proposed(context, _reply()), context), Refused)


def test_a_subagent_of_atlas_own_work_is_refused_and_its_card_withdrawn(
    database: sqlite3.Connection,
) -> None:
    _dismissed(database, _reply(), "pressed")
    wake_up = _context(database, "event")
    assert wake_up.task is not None
    context = _context(database, "job", parent=wake_up.task)
    again = _proposed(context, _reply())

    decision = _decide(again, context)

    assert isinstance(decision, Refused)
    assert decision.withdraws == Withdraws(again, unseen=True)


def test_a_reply_to_a_newer_email_on_the_thread_waits_for_the_user(
    database: sqlite3.Connection,
) -> None:
    """Kush wrote again: something new to answer, so the reply is no repeat."""
    _dismissed(database, _reply(), "pressed")
    context = _context(database, "event")
    again = _proposed(context, _reply(answering="m-kush-2"))

    assert _decide(again, context) == WaitsOnCard(PROPOSED, again.id)


def test_a_reply_whose_thread_couldnt_be_read_now_is_refused(
    database: sqlite3.Connection,
) -> None:
    """Nothing shows a newer email, so it may be the same reply."""
    _dismissed(database, _reply(), "pressed")
    context = _context(database, "event")

    assert isinstance(_decide(_proposed(context, _reply(answering=None)), context), Refused)


def test_a_dismissed_reply_whose_thread_couldnt_be_read_blocks_nothing(
    database: sqlite3.Connection,
) -> None:
    """What it answered is unknown, so a reply now can't be shown to be the same one."""
    _dismissed(database, _reply(answering=None), "pressed")
    context = _context(database, "event")
    again = _proposed(context, _reply(answering="m-kush-2"))

    assert _decide(again, context) == WaitsOnCard(PROPOSED, again.id)


@pytest.mark.parametrize(
    "different",
    [
        pytest.param({"thread_id": "1a-another-thread"}, id="another thread"),
        pytest.param({"to": ["priya@brace.so"]}, id="another person on the thread"),
    ],
)
def test_a_dismissal_covers_that_reply_not_everyone_on_it(
    database: sqlite3.Connection, different: JsonObject
) -> None:
    _dismissed(database, _reply(), "pressed")
    context = _context(database, "event")
    again = _proposed(context, {**_reply(), **different})

    assert _decide(again, context) == WaitsOnCard(PROPOSED, again.id)


def test_the_same_reply_from_another_account_waits_for_the_user(
    database: sqlite3.Connection,
) -> None:
    _dismissed(database, _reply(), "pressed")
    context = _context(database, "event")
    again = _proposed(context, _reply(), account="rowan-work")

    assert _decide(again, context) == WaitsOnCard(PROPOSED, again.id)


def test_the_users_own_request_may_propose_the_dismissed_reply_again(
    database: sqlite3.Connection,
) -> None:
    _dismissed(database, _reply(), "pressed")
    context = _context(database, "chat")
    again = _proposed(context, _reply())

    assert _decide(again, context) == WaitsOnCard(PROPOSED, again.id)


def test_a_card_atlas_withdrew_itself_is_no_dismissal_of_the_users(
    database: sqlite3.Connection,
) -> None:
    _dismissed(database, _reply(), None)
    context = _context(database, "event")
    again = _proposed(context, _reply())

    assert _decide(again, context) == WaitsOnCard(PROPOSED, again.id)


def test_a_reply_the_user_saved_to_drafts_is_refused_as_waiting_there_not_as_dismissed(
    database: sqlite3.Connection,
) -> None:
    """They kept it in their Gmail Drafts: a second card would be a duplicate, and nothing they
    turned down."""
    _saved_to_drafts(database, _reply())
    context = _context(database, "event")
    again = _proposed(context, _reply(body="Hey Kush, sorry for the slow reply."))

    decision = _decide(again, context)

    assert isinstance(decision, Refused)
    assert "saved this reply to their Gmail Drafts" in decision.reason
    assert "dismissed" not in decision.reason
    assert decision.withdraws == Withdraws(again, unseen=True)


def test_a_reply_saved_to_drafts_comes_back_once_a_newer_email_arrives(
    database: sqlite3.Connection,
) -> None:
    _saved_to_drafts(database, _reply())
    context = _context(database, "event")
    again = _proposed(context, _reply(answering="m-kush-2"))

    assert _decide(again, context) == WaitsOnCard(PROPOSED, again.id)


def _saved_to_drafts(database: sqlite3.Connection, payload: JsonObject) -> None:
    """A card an earlier run proposed, which the user saved to their Gmail Drafts."""
    card = _proposed(_context(database, "event", at=NOW - 120), payload)
    assert email_draft_saves.claim(database, card, payload, now=NOW) is not None
    email_draft_saves.finish(
        database,
        card.id,
        "dismissed",
        problem="Saved to your Gmail Drafts.",
        draft_id="draft-1",
        mailbox="Gmail",
    )


def test_a_new_email_with_no_thread_is_never_held(database: sqlite3.Connection) -> None:
    """With no thread, nothing new can arrive to bring it back, so only replies are held."""
    email: JsonObject = {"to": ["sam@acme.com"], "subject": "Pilot pricing", "thread_id": None}
    _dismissed(database, email, "pressed")
    context = _context(database, "event")
    again = _proposed(context, email)

    assert _decide(again, context) == WaitsOnCard(PROPOSED, again.id)
