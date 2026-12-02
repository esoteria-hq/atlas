"""How a chat's turn state is built from what the engine knows of it: its run in this process, the
user's Stop, its task as stored and the held actions' cards waiting in it
(.scratch/state-machines/issues/12-one-turn-state.md)."""

from contextlib import closing
from dataclasses import replace
from typing import Any

import pytest

from atlas.api.turn_states import TurnFacts, built, facts_by
from atlas.store import tasks
from atlas.store.db import connect
from atlas.store.lifecycles import TASKS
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


def test_a_run_going_is_working_and_stopping_once_its_stop_was_taken() -> None:
    assert _turn(TurnFacts(TASK), running=True) == {"state": "working"}
    assert _turn(TurnFacts(TASK), running=True, stop_asked=True) == {"state": "stopping"}


def test_a_run_held_on_a_card_or_a_macs_permission_waits_on_a_card() -> None:
    assert _turn(TurnFacts(TASK, card_waits=True), running=True) == {
        "state": "waiting",
        "on": "card",
    }
    assert _turn(TurnFacts(TASK), running=True, permission_waits=True) == {
        "state": "waiting",
        "on": "card",
    }


@pytest.mark.parametrize(
    ("wait", "on"),
    [
        ("answer", "answer"),
        ("approval", "card"),
        ("reconciliation", "check"),
        ("sign-in", "hand_back"),
        ("login-card", "sign_in"),
        ("check-in", "card"),
    ],
)
def test_a_task_waiting_on_the_user_waits_for_what_its_wait_means(wait: str, on: str) -> None:
    assert _turn(_waiting(wait)) == {"state": "waiting", "on": on}


def test_a_question_stands_over_a_card_and_a_card_over_an_answered_turn() -> None:
    assert _turn(_waiting("answer", card_waits=True)) == {"state": "waiting", "on": "answer"}
    answered = TurnFacts(replace(TASK, status="completed"), card_waits=True)
    assert _turn(answered) == {"state": "waiting", "on": "card"}


def test_a_card_an_earlier_turn_raised_waits_between_runs_but_holds_no_run_going() -> None:
    earlier = TurnFacts(replace(TASK, status="completed"), earlier_card_waits=True)
    assert _turn(earlier) == {"state": "waiting", "on": "card"}
    assert _turn(TurnFacts(TASK, earlier_card_waits=True), running=True) == {"state": "working"}


def test_between_runs_atlas_at_work_is_working_and_what_holds_it_back_is_held() -> None:
    assert _turn(_waiting("children")) == {"state": "working"}
    assert _turn(TurnFacts(replace(TASK, status="ready"))) == {"state": "working"}
    assert _turn(TurnFacts(replace(TASK, status="ready"), held_back=True)) == {"state": "held"}
    assert _turn(_waiting("model")) == {"state": "held"}


def test_a_turn_waiting_only_on_helpers_held_by_the_user_waits_on_their_hand_back() -> None:
    """Grok Bot's app doesn't count a chat waiting on the user's hand-over as running, so it
    offers no Stop there (renderer `index.eager-app-Cji2jV06.js` @3748813)."""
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


def test_a_finished_turn_is_idle_with_how_it_ended() -> None:
    for status, ended in [("completed", "answered"), ("stopped", "stopped"), ("failed", "failed")]:
        assert _turn(TurnFacts(replace(TASK, status=status))) == {"state": "idle", "ended": ended}
    assert _turn(TurnFacts(None)) == {"state": "idle", "ended": None}


def test_every_finished_task_status_says_how_its_turn_ended() -> None:
    for status in TASKS.group("finished"):
        assert _turn(TurnFacts(replace(TASK, status=status)))["ended"] is not None


def test_the_state_names_its_turn_and_how_long_a_client_keeps_it() -> None:
    state = built("acme", TurnFacts(TASK), running=True, now=200.0)
    assert (state.turn_id, state.built_at, state.fresh_for) == ("t1", 200.0, 90.0)
