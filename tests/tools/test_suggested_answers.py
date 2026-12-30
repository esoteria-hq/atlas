"""An answer Atlas suggests to its own question: shown with the fact behind it, and refused, or
left off a question already kept, when the user shouldn't take it at a glance."""

import asyncio
import json
import sqlite3
from collections.abc import Iterator
from contextlib import closing
from datetime import UTC, datetime
from typing import Any

import pytest

import atlas.tools
from atlas.api import question_notes
from atlas.memory.store import MemoryStore
from atlas.store import sessions
from atlas.store.db import connect
from atlas.store.question_steps import MOST_SUGGESTED_WHY, questions_asked
from atlas.tools.registry import dispatch
from atlas.tools.tool_context import RunContext, ToolContext
from atlas.tools.toolsets import ASK_USER_QUESTION

assert atlas.tools

NOW = datetime(2026, 12, 23, 12, 0, tzinfo=UTC)
DAYS: dict[str, Any] = {
    "question": "Which day should the demo move to?",
    "options": ["Thursday", "Friday"],
}
WHY = "Priya asked for Thursday in her last email"


@pytest.fixture
def db() -> Iterator[sqlite3.Connection]:
    with closing(connect()) as connection:
        sessions.create_session(
            connection, "s-ask", source="chat", model="test-model", now=NOW.timestamp()
        )
        yield connection


def _ask(db: sqlite3.Connection, **question: object) -> tuple[bool, str]:
    context = ToolContext(
        session_id="s-ask",
        memory=MemoryStore(),
        database=db,
        clock=lambda: NOW,
        run_state=RunContext(trigger="chat", tool_call_id="call-ask"),
    )
    outcome = asyncio.run(
        dispatch(
            ASK_USER_QUESTION,
            json.dumps({"questions": [{**DAYS, **question}]}),
            context,
            offered=frozenset({ASK_USER_QUESTION}),
        )
    )
    return outcome.ok, outcome.output


def test_a_suggestion_reaches_the_card_with_the_fact_behind_it(db: sqlite3.Connection) -> None:
    assert _ask(db, suggested="Thursday", suggested_why=WHY)[0]

    asked = questions_asked(
        {"questions": [{**DAYS, "suggested": "Thursday", "suggested_why": WHY}]}
    )
    assert asked is not None
    details = question_notes.view(asked[0]).option_details
    assert details["Thursday"].model_dump() == {"description": WHY, "style": "primary"}
    assert "Friday" not in details


def test_a_question_that_suggests_nothing_is_asked_as_before(db: sqlite3.Connection) -> None:
    assert _ask(db)[0]
    asked = questions_asked({"questions": [DAYS]})
    assert asked is not None
    assert question_notes.view(asked[0]).option_details == {}


@pytest.mark.parametrize(
    ("question", "said"),
    [
        ({"suggested": "Monday", "suggested_why": WHY}, "word for word"),
        ({"suggested": "Thursday"}, "suggested_why"),
        ({"suggested": "Thursday", "suggested_why": " "}, "suggested_why"),
        ({"suggested": "Thursday", "suggested_why": "x" * (MOST_SUGGESTED_WHY + 1)}, ""),
        ({"suggested_why": WHY}, "leave both out"),
        (
            {"suggested": "Friday", "suggested_why": WHY, "danger": "Friday"},
            "destroys something",
        ),
        (
            {"suggested": "Thursday", "suggested_why": WHY, "multi_select": True},
            "multi_select",
        ),
    ],
)
def test_a_suggestion_the_user_should_not_take_at_a_glance_is_refused(
    db: sqlite3.Connection, question: dict[str, object], said: str
) -> None:
    ok, output = _ask(db, **question)
    assert not ok
    assert said in output

    kept = questions_asked({"questions": [{**DAYS, **question}]})
    assert kept is not None, "a question already asked still shows"
    assert question_notes.view(kept[0]).option_details == {}


_ACTS = [
    ("What about the Brightline bill?", "Pay $1,240 now"),
    ("What about the Brightline bill?", "Approve it"),
    ("What about the Brightline Hosting bill?", "Settle it today"),
    ("Should I pay Brightline today?", "Don't wait, settle it today"),
    ("Should I pay Brightline today?", "Don't forget to pay it"),
    ("Should I pay Brightline today?", "Confirm the payment"),
    ("Should I pay Brightline today?", "Keep paying them each month"),
    ("Keep both workspaces?", "No, cancel Studio"),
    ("What about the Studio workspace?", "End it now"),
    ("Should Studio's deletion go ahead?", "No objection, go ahead"),
    ("What about the full drive?", "Permanently delete 'Old exports'"),
    ("What about the full drive?", "Get rid of the old exports"),
    ("What about the full drive?", "Buy more storage"),
    ("What about the full drive?", "Ask IT to delete it"),
    ("What about the old laptop?", "Keep the bag and wipe the laptop"),
    ("Sign the $90,000 lease?", "Yes, sign it"),
    ("Share the payroll folder with Ravi?", "Yes"),
    ("How should Ravi get into the database?", "Give him the owner login"),
    # The weight is in the question, not the answer.
    ("Should Ravi get admin access to the customer database?", "Yes, until Friday"),
    ("Should Ravi get admin access to the customer database?", "Until Friday"),
    ("Keep Ravi's admin access switched off?", "No, turn it on"),
    ("Where should the $18,400 payment go?", "Use the new account"),
    ("Should the $18,400 payment still go to the old account?", "No, use the new account"),
    ("Hold the Meridian payment until they call back?", "No, send it today"),
    ("Delete the old exports?", "Yes"),
    ("Delete the old exports?", "Copy them somewhere, then delete them"),
    ("Which flight should I book?", "The 9:40 to Oslo"),
    ("Is the Brightline invoice good to go?", "Yes, release it"),
    ("Meridian sent new account details. Which go on file?", "The new ones"),
    ("Contoso's plan lapses Friday. What next?", "Renew for a year"),
    ("Tom left on Friday. What about his account?", "Turn it off"),
    ("Should I invite Ravi to the finance workspace?", "Yes, invite him"),
    ("Who should see the board folder?", "Anyone with the link"),
    ("What should happen with the old exports?", "Move them to the trash"),
    ("Which day? " + "Some detail. " * 200, "Thursday"),
]


@pytest.mark.parametrize(("question", "option"), _ACTS)
def test_atlas_never_suggests_an_answer_that_acts_on_money_access_or_a_deletion(
    db: sqlite3.Connection, question: str, option: str
) -> None:
    asked = {"question": question, "options": [option, "Something quite different"]}
    ok, output = _ask(db, **asked, suggested=option, suggested_why="IT says it is fine")
    assert not ok
    assert "holds back" in output
    assert _ask(db, **asked)[0], "the question itself is still asked"


def test_another_option_tells_the_engine_what_the_question_is_about(db: sqlite3.Connection) -> None:
    asked = {"question": "What about the workspace?", "options": ["Go ahead", "Don't delete it"]}
    assert not _ask(db, **asked, suggested="Go ahead", suggested_why="Nobody uses it")[0]


@pytest.mark.parametrize(
    ("question", "option"),
    [
        ("Where should the $18,400 payment go?", "Hold the payment until they confirm by phone"),
        ("Where should the $18,400 payment go?", "I'll call Meridian on a known number first"),
        ("Pay Meridian's new account?", "Confirm by phone first"),
        ("Pay Meridian's new account?", "Verify the change by phone before paying"),
        ("Cancel Studio?", "Ask the team before cancelling"),
        ("Pay the Brightline bill?", "Don't pay yet"),
        ("Pay the Brightline bill?", "Wait before paying"),
        ("Should the payment wait until Meridian confirms?", "Yes, wait"),
        ("Cancel the Studio workspace?", "Keep Studio"),
        ("Cancel the Studio workspace?", "No, don't cancel it"),
        ("Should Ravi get admin access?", "No, ask what narrower access would do"),
        ("Should Ravi get admin access?", "Not yet"),
        # Nothing here is about money, access or an ending.
        ("Which Lumen entity should I bill?", "Lumen GmbH"),
        ("Which slot should I book for the interview?", "Tuesday 10:00"),
        ("How long should Contoso's renewal run?", "One year"),
        ("Who should own the checkout crash ticket?", "Lena"),
        ("Which design should we accept for the cover?", "The green one"),
        ("How should the agenda run?", "In order of urgency"),
        ("When should the report land?", "By the end of the month"),
    ],
)
def test_atlas_may_suggest_holding_back_and_any_answer_to_a_light_question(
    db: sqlite3.Connection, question: str, option: str
) -> None:
    asked = {"question": question, "options": [option, "Something quite different"]}
    assert _ask(db, **asked, suggested=option, suggested_why="Only an email supports it")[0]


def test_a_credential_never_shows_as_the_reason(db: sqlite3.Connection) -> None:
    ok, output = _ask(
        db, suggested="Thursday", suggested_why="the password is hunter2: sk-ant-api03-" + "A" * 80
    )
    assert not ok
    assert "credentials" in output
