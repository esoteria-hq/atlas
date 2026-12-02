"""A card the floor keeps always notifies under the usual rules: `quiet` is neither offered nor
taken on a call whose card the floor keeps (an access change, a delete, a list put into a
campaign), and a card the floor keeps that waits in work Atlas brought quietly (a purchase, a send
to many, a campaign's launch) makes that work ring again, whichever call said quiet and in which
order (`card_arrival`, `floor.keeps_its_card`; root AGENTS.md, "When a card comes")."""

import sqlite3
import uuid
from collections.abc import Iterator
from contextlib import closing
from dataclasses import replace
from datetime import UTC, datetime

import pytest

from atlas.memory.store import MemoryStore
from atlas.store import action_reviews, approvals, notifications, sessions, tasks
from atlas.store.approvals import create_card
from atlas.store.db import migrate
from atlas.tools import card_arrival
from atlas.tools.registry import JsonObject, ToolContext, definitions

NOW = 1791532800.0
QUIET = card_arrival.Arrival("quiet", "The user left the last five like it alone.")
EMAIL: JsonObject = {"to": ["dana@northwind.io"], "subject": "Re", "body": "Signed."}
ELEVEN: JsonObject = {**EMAIL, "to": [f"p{n}@northwind.io" for n in range(11)]}
LAUNCH: JsonObject = {"campaign": "Q4 outbound", "leads": 400}


@pytest.fixture
def database() -> Iterator[sqlite3.Connection]:
    with closing(sqlite3.connect(":memory:", isolation_level=None)) as connection:
        connection.execute("PRAGMA foreign_keys=ON")
        migrate(connection)
        yield connection


def wake_up(database: sqlite3.Connection) -> tuple[str, tasks.Task]:
    """A Wake-up's session and task, Atlas's own work, with its Atlas card."""
    session = uuid.uuid4().hex
    sessions.create_session(database, session, source="job", model="gpt-6-luna", now=NOW)
    message = sessions.add_message(database, session, sessions.Message("user", "Go"), now=NOW)
    task = tasks.begin(
        database,
        session_id=session,
        message_id=message,
        instruction="Go",
        trigger="event",
        toolset="chat",
        owner="runner",
        now=NOW,
    )
    database.execute(
        "INSERT INTO execution_cards(task_id,routine_id,title,scheduled_at,origin_kind,origin_id,"
        "visible,communication,category,category_reason) "
        "VALUES(?,NULL,'Northwind pilot',?,'event','evt-1',1,'','answer','')",
        (task.id, NOW),
    )
    return session, task


def _call(
    database: sqlite3.Connection, session: str, task: tasks.Task, kind: str, payload: JsonObject
) -> ToolContext:
    """A card tool's call in the Wake-up that made a pending card of `kind`."""
    call = uuid.uuid4().hex
    create_card(
        database,
        session_id=session,
        tool_call_id=call,
        connection_id=None,
        account="maya@northwind.io",
        kind=kind,  # pyright: ignore[reportArgumentType] - the tests pass the Literal's values as plain strings
        payload=payload,
        summary="Pilot follow-up",
        now=NOW,
    )
    return ToolContext(
        session_id=session,
        memory=MemoryStore(),
        database=database,
        trigger="event",
        clock=lambda: datetime.fromtimestamp(NOW, UTC),
        tool_call_id=call,
        task=task,
    )


@pytest.mark.parametrize("tool", ["ShareFile", "DeleteSlackMessage", "CreateInstantlyCampaign"])
def test_quiet_is_not_offered_on_a_tool_whose_card_the_floor_keeps(tool: str) -> None:
    [offered] = [d for d in definitions("chat", users_own=False) if d["name"] == tool]

    assert "quiet" not in offered["parameters"]["properties"]
    assert "heading" in offered["parameters"]["properties"]


def test_quiet_is_still_offered_on_a_draft_and_a_comment() -> None:
    offered = {d["name"]: d for d in definitions("chat", users_own=False)}

    for tool in ("DraftExternalMessage", "CreateLinearComment"):
        assert "quiet" in offered[tool]["parameters"]["properties"], tool


@pytest.mark.parametrize(
    ("tool", "arguments"),
    [
        ("ShareFile", {"file_id": "f-1", "people": ["raj@globex.com"]}),
        ("DeleteSlackMessage", {"channel": "C0DEALS", "ts": "1.2"}),
        ("CreateInstantlyCampaign", {"name": "Q4 outbound"}),
    ],
)
def test_quiet_on_a_call_whose_card_the_floor_keeps_is_refused(
    tool: str, arguments: JsonObject
) -> None:
    assert card_arrival.refused_for(tool, arguments) == card_arrival.FLOOR_KEEPS
    assert card_arrival.refused_for("CreateLinearComment", {"fields": {}}) is None


@pytest.mark.parametrize(
    ("kind", "payload"),
    [
        ("email.send", ELEVEN),
        ("instantly.send", LAUNCH),
        ("finance.buy", {"merchant": "Ramp", "amount": 120}),
        ("credits.spend", {"credits": 40}),
    ],
)
def test_a_floor_card_made_quiet_rings_as_usual(
    database: sqlite3.Connection, kind: str, payload: JsonObject
) -> None:
    session, task = wake_up(database)

    kept = card_arrival.keep_for_call(_call(database, session, task, kind, payload), QUIET)

    assert kept == "floor"
    assert notifications.quiet_reason(database, task.id) is None


def test_a_floor_card_after_a_quiet_one_makes_its_work_ring_again(
    database: sqlite3.Connection,
) -> None:
    session, task = wake_up(database)
    first = _call(database, session, task, "email.send", EMAIL)
    assert card_arrival.keep_for_call(first, QUIET) == "kept"
    assert notifications.quiet_reason(database, task.id) == QUIET.reason

    card_arrival.keep_for_call(_call(database, session, task, "email.send", ELEVEN), None)

    assert notifications.quiet_reason(database, task.id) is None


def test_quiet_after_a_floor_card_still_waiting_is_not_kept(
    database: sqlite3.Connection,
) -> None:
    session, task = wake_up(database)
    card_arrival.keep_for_call(_call(database, session, task, "instantly.send", LAUNCH), None)

    kept = card_arrival.keep_for_call(_call(database, session, task, "email.send", EMAIL), QUIET)

    assert kept == "floor"
    assert notifications.quiet_reason(database, task.id) is None


def test_a_quiet_draft_clear_of_the_floor_stays_quiet(database: sqlite3.Connection) -> None:
    session, task = wake_up(database)

    kept = card_arrival.keep_for_call(_call(database, session, task, "email.send", EMAIL), QUIET)

    assert kept == "kept"
    assert notifications.quiet_reason(database, task.id) == QUIET.reason


def _subagent(database: sqlite3.Connection, parent: tasks.Task) -> tuple[str, tasks.Task]:
    """A computerUse Subagent the Wake-up started, in a session of its own."""
    session = uuid.uuid4().hex
    sessions.create_session(database, session, source="job", model="gpt-6-luna", now=NOW)
    message = sessions.add_message(database, session, sessions.Message("user", "Pay"), now=NOW)
    task = tasks.begin(
        database,
        session_id=session,
        message_id=message,
        instruction="Pay the renewal",
        trigger="event",
        toolset="computer",
        owner="runner",
        now=NOW,
        parent_id=parent.id,
        subagent_type="computerUse",
    )
    return session, task


PAY: JsonObject = {"button": "Pay $1,200", "url": "https://billing.example.com"}


def _waits_in(
    database: sqlite3.Connection,
    session: str,
    helper: tuple[str, tasks.Task],
    kind: str,
    payload: JsonObject,
) -> ToolContext:
    """The Subagent's call that made a card of `kind`, which waits where the user is, the chat of
    `session`, still bound to the Subagent (`WaitsInParentChat`, `auto_review_gate._card`)."""
    helper_session, task = helper
    context = _call(database, helper_session, task, kind, payload)
    [card] = approvals.cards_of_call(database, helper_session, context.tool_call_id)
    action_reviews.bind(database, card.id, task)
    approvals.move_to_session(database, card.id, session)
    return replace(context, task=task)


@pytest.mark.parametrize(
    ("kind", "payload"),
    [
        ("browser.send", PAY),
        ("auto_review.action", {"tool": "ShareFile", "arguments": {"file_id": "f-1"}}),
    ],
)
def test_a_subagents_floor_card_waiting_in_its_parents_chat_makes_its_work_ring(
    database: sqlite3.Connection, kind: str, payload: JsonObject
) -> None:
    session, task = wake_up(database)
    card_arrival.keep_for_call(_call(database, session, task, "email.send", EMAIL), QUIET)
    helper = _subagent(database, task)

    kept = card_arrival.keep_for_call(_waits_in(database, session, helper, kind, payload), None)

    assert kept == "floor"
    assert notifications.quiet_reason(database, task.id) is None
    assert notifications.may_ring(database, task.id, NOW)


def test_a_quiet_result_or_question_is_not_kept_while_a_floor_card_waits_in_its_work(
    database: sqlite3.Connection,
) -> None:
    """PublishResultCard and AskUserQuestion keep how their card arrives themselves
    (`card_arrival.keep`), here after a Subagent's payment card waits in the parent's chat."""
    session, task = wake_up(database)
    _waits_in(database, session, _subagent(database, task), "browser.send", PAY)

    card_arrival.keep(database, task.id, QUIET, NOW)

    assert notifications.quiet_reason(database, task.id) is None
