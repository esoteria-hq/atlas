"""How a chat's turn state is built from what the engine knows of it: its run in this process,
the user's Stop, its task as stored and the held actions' cards waiting in it."""

from contextlib import closing
from dataclasses import replace
from typing import Any

from atlas.api.turn_states import TurnFacts, built, facts_by
from atlas.store import tasks
from atlas.store.db import connect
from atlas.store.tasks import Task
from tests.store.work_origins import NOW, asked, subagent

TASK = Task(
    id="t1",
    session_id="acme",
    message_id=1,
    instruction="When does Acme renew?",
    trigger="chat",
    toolset="chat",
    parent_id=None,
    status="running",
    wait_reason=None,
    result="",
    stop_requested=False,
    owner=None,
    epoch=1,
    lease_until=0.0,
    iterations=0,
    spent_usd=0.0,
    created_at=100.0,
    updated_at=100.0,
    superseded=False,
)


def _turn(facts: TurnFacts, **live: Any) -> dict[str, Any]:
    return built("acme", facts, now=200.0, **{"running": False, **live}).turn.model_dump()


def _waiting(wait: str, **more: Any) -> TurnFacts:
    return TurnFacts(replace(TASK, status="waiting", wait_reason=wait), **more)


def test_a_question_stands_over_a_card_and_a_card_over_an_answered_turn() -> None:
    assert _turn(_waiting("answer", card_waits=True)) == {"state": "waiting", "on": "answer"}
    answered = TurnFacts(replace(TASK, status="completed"), card_waits=True)
    assert _turn(answered) == {"state": "waiting", "on": "card"}


def test_between_runs_atlas_at_work_is_working_and_what_holds_it_back_is_held() -> None:
    assert _turn(_waiting("children")) == {"state": "working"}
    assert _turn(TurnFacts(replace(TASK, status="ready"))) == {"state": "working"}
    assert _turn(TurnFacts(replace(TASK, status="ready"), held_back=True)) == {"state": "held"}
    assert _turn(_waiting("model")) == {"state": "held"}


def test_a_turn_waiting_only_on_helpers_held_by_the_user_waits_on_their_hand_back() -> None:
    assert _turn(_waiting("children", helpers_held=True)) == {"state": "waiting", "on": "hand_back"}
    assert _turn(_waiting("children", helpers_held=True), running=True) == {"state": "working"}


def test_a_chats_facts_say_whether_only_helpers_held_by_the_user_go_on() -> None:
    with closing(connect()) as database:
        chat = asked(database, "Sign me in to the supplier portal")
        helper = subagent(database, chat, "Open the portal")
        assert tasks.finish(database, helper, "waiting", now=NOW, wait_reason="sign-in")
        busy = subagent(database, chat, "Read the invoices")
        assert tasks.finish(database, chat, "waiting", now=NOW, wait_reason="children")
        facts = facts_by(database)

        assert facts(chat.session_id) == TurnFacts(
            tasks.find(database, chat.id), helpers_held=False
        )
        assert tasks.finish(database, busy, "completed", now=NOW)
        assert facts(chat.session_id) == TurnFacts(tasks.find(database, chat.id), helpers_held=True)
