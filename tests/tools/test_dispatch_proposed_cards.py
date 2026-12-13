"""Dispatch hands the card a call proposed to the run's desk, which applies the action decision
on it (`registry.dispatch`)."""

import json
import sqlite3
import uuid
from collections.abc import Iterator
from datetime import UTC, datetime

import pytest

from atlas.memory.store import MemoryStore
from atlas.store import sessions, tasks
from atlas.store.approvals import Card, create_card, find_card
from atlas.tools.action_cards import APPLY, ActionCard
from atlas.tools.action_decision.run_rules import withheld
from atlas.tools.proposed_cards import ProposedCard, TypedYes, proposes
from atlas.tools.registry import (
    NO_CARD_DESK,
    Effects,
    JsonObject,
    ToolContext,
    dispatch,
    register,
    unregister,
)
from atlas.tools.tool_context import CardDesk, DecisionContext, RunContext
from tests.fakes.recording_desk import SENDING, RecordingDesk

pytestmark = pytest.mark.anyio

NOW = 1791532800.0
EMAIL: JsonObject = {"to": ["sam@acme.com"], "subject": "Pilot", "body": "Shall we start Monday?"}
TOOL = "DraftTestEmail"
HELD = "SaveTestNote"


@pytest.fixture
def database(database_in_memory: sqlite3.Connection) -> sqlite3.Connection:
    return database_in_memory


@pytest.fixture(autouse=True)
def tools() -> Iterator[None]:
    register(
        TOOL,
        {"description": "", "parameters": {"type": "object"}},
        _draft,
        namespace="apps",
        step=("draft", "a test email"),
        effects=Effects(makes_card=True),
    )
    register(
        HELD,
        {"description": "", "parameters": {"type": "object"}},
        lambda _args, _context: json.dumps({"saved": True}),
        namespace="apps",
        step=("save", "a test note"),
        effects=Effects(review="card"),
        card=ActionCard("Notes", "Save a test note", APPLY),
    )
    yield
    unregister(TOOL)
    unregister(HELD)


def _draft(args: JsonObject, context: ToolContext) -> str:
    if (waiting := args.get("waiting")) is not None:
        said = json.dumps({"approval_id": waiting, "message": "Sending the draft."})
        return said if args.get("words_only") else proposes(TypedYes(str(waiting)), said)
    card = _card(context, context.run_state.tool_call_id)
    return proposes(ProposedCard(card.id), _proposed(card))


def _proposed(card: Card) -> str:
    return json.dumps({"approval_id": card.id, "message": "Proposed: the email waits."})


def _card(context: ToolContext, call: str) -> Card:
    return create_card(
        context.database,
        session_id=context.session_id,
        tool_call_id=call,
        connection_id=None,
        account="maya@northwind.io",
        kind="email.send",
        payload=EMAIL,
        summary="Email to sam@acme.com: Pilot",
        now=NOW,
    )


def _task(database: sqlite3.Connection, *, parent: tasks.Task | None = None) -> tasks.Task:
    session = uuid.uuid4().hex
    sessions.create_session(database, session, source="chat", model="gpt-6-luna", now=NOW)
    message = sessions.add_message(database, session, sessions.Message("user", "Go"), now=NOW)
    return tasks.begin(
        database,
        session_id=session,
        message_id=message,
        instruction="Go",
        trigger="chat",
        toolset="child" if parent else "chat",
        owner="runner",
        now=NOW,
        parent_id=parent.id if parent else None,
        subagent_type="knowledgeWork" if parent else None,
    )


def _context(
    database: sqlite3.Connection,
    desk: CardDesk | None,
    *,
    task: tasks.Task | None = None,
    in_a_task: bool = True,
) -> ToolContext:
    from atlas.tools.action_review import prepare

    task = task or _task(database)
    return ToolContext(
        session_id=task.session_id,
        memory=MemoryStore(),
        database=database,
        clock=lambda: datetime.fromtimestamp(NOW, UTC),
        run_state=RunContext(
            trigger="chat", tool_call_id="call-1", task=task if in_a_task else None
        ),
        decision=DecisionContext(
            authority_guard=lambda: None, card_desk=desk, prepare_review=prepare
        ),
    )


async def _dispatched(name: str, context: ToolContext, arguments: JsonObject | None = None) -> str:
    outcome = await dispatch(name, json.dumps(arguments or {}), context, offered={name})
    return outcome.output


def _status(database: sqlite3.Connection, card_id: str) -> str | None:
    found = find_card(database, card_id)
    return found.status if found else None


def _only_card(database: sqlite3.Connection) -> Card:
    (row,) = database.execute("SELECT id FROM approvals").fetchall()
    card = find_card(database, row[0])
    assert card is not None
    return card


async def test_a_card_the_call_proposed_is_decided_and_left_waiting_settles_on_the_desk(
    database: sqlite3.Connection,
) -> None:
    desk = RecordingDesk()

    said = await _dispatched(TOOL, _context(database, desk))

    card = _only_card(database)
    assert json.loads(said) == {
        "card": f"“Email to sam@acme.com: Pilot” is now a card in the chat (id: {card.id}).",
        **json.loads(_proposed(card)),
    }
    assert desk.settled_steps == [(said, True)]
    assert _status(database, card.id) == "pending"


async def test_a_subagents_card_is_withheld_and_settles_not_waiting(
    database: sqlite3.Connection,
) -> None:
    desk = RecordingDesk()
    task = _task(database, parent=_task(database))

    said = await _dispatched(TOOL, _context(database, desk, task=task))

    card = _only_card(database)
    assert said == withheld(card)
    assert desk.settled_steps == [(said, False)]
    assert _status(database, card.id) == "dismissed"


async def test_a_withheld_subagent_card_is_never_queued_for_financial_valuation(
    database: sqlite3.Connection,
) -> None:
    from atlas.store import financial

    desk = RecordingDesk()
    task = _task(database, parent=_task(database))

    await _dispatched(TOOL, _context(database, desk, task=task))

    card = _only_card(database)
    queued = financial.request(database, f"approval:{card.id}")
    assert queued is not None
    assert queued["state"] == "ignored"
    assert queued["eligible"] == 0
    assert financial.due(database, 1_800_000_000.0) == []


async def test_a_held_calls_card_its_review_proposed_is_decided_too(
    database: sqlite3.Connection,
) -> None:
    desk = RecordingDesk()
    task = _task(database, parent=_task(database))

    said = await _dispatched(HELD, _context(database, desk, task=task))

    card = _only_card(database)
    assert card.kind == "tool.action"
    assert card.payload["tool"] == HELD
    assert said == withheld(card)
    assert desk.settled_steps == [(said, False)]
    assert _status(database, card.id) == "dismissed"


async def test_a_typed_send_it_is_decided_by_the_desk_as_the_users_yes(
    database: sqlite3.Connection,
) -> None:
    desk = RecordingDesk()
    context = _context(database, desk)
    waiting = _card(context, "call-0")

    said = await _dispatched(TOOL, context, {"waiting": waiting.id})

    assert said == SENDING
    assert desk.typed == [waiting.id]
    assert desk.settled_steps == []


async def test_a_result_that_only_names_a_card_proposes_nothing(
    database: sqlite3.Connection,
) -> None:
    desk = RecordingDesk()
    context = _context(database, desk)
    waiting = _card(context, "call-0")
    arguments = {"waiting": waiting.id, "words_only": True}

    said = await _dispatched(TOOL, context, arguments)

    assert json.loads(said)["approval_id"] == waiting.id
    assert desk.typed == [] and desk.settled_steps == []
    assert _status(database, waiting.id) == "pending"


async def test_a_call_outside_a_task_proposes_to_no_one(database: sqlite3.Connection) -> None:
    desk = RecordingDesk()

    said = await _dispatched(TOOL, _context(database, desk, in_a_task=False))

    card = _only_card(database)
    assert said == _proposed(card)
    assert desk.settled_steps == []


async def test_a_call_that_proposes_a_card_with_no_desk_is_refused_its_card_as_it_was(
    database: sqlite3.Connection,
) -> None:
    said = await _dispatched(TOOL, _context(database, None))

    assert json.loads(said)["error"] == NO_CARD_DESK
    card = _only_card(database)
    assert _status(database, card.id) == "pending"
    bound = database.execute("SELECT count(*) FROM action_reviews WHERE card_id=?", (card.id,))
    assert bound.fetchone() == (0,)
