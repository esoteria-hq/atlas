"""Not now sets a card aside until 8am the next morning in the rep's time zone, Dismiss removes it
for good (a result's Dismiss takes its approval cards along) and What Atlas did brings it back; an
untouched result leaves Home at the end of its working day, a day after it came with no time zone
saved, and stays in What Atlas did (GLOSSARY: Card attention). The approval cards' own:
`test_card_attention_reviews.py`."""

import json
import time
import uuid
from contextlib import closing
from datetime import UTC, datetime, timedelta

import pytest

from atlas import config
from atlas.store import notifications, sessions, stuck_cards, tasks
from atlas.store.db import connect, transaction
from tests.api.rpc import Rpc, RpcError
from tests.fakes.clock import MovableClock

# The test clock's 15:00 UTC on 9 October is 11:00 in New York; its next 8am is noon UTC on the
# 10th.
_NEXT_MORNING = datetime(2026, 10, 10, 12, 0, tzinfo=UTC).timestamp()


def result_card(at: datetime, title: str = "Acme's renewal moved to Friday") -> str:
    """An Atlas card whose own work finished with a result to know, on Home since `at`."""
    now = at.timestamp()
    with closing(connect()) as database, transaction(database):
        session = uuid.uuid4().hex
        sessions.create_session(database, session, source="event", model="gpt", now=now)
        message = sessions.add_message(database, session, sessions.Message("user", "Look"), now=now)
        task = tasks.begin(
            database,
            session_id=session,
            message_id=message,
            instruction="Look into the renewal",
            trigger="event",
            toolset="proactive",
            owner="atlas",
            now=now,
        )
        database.execute(
            "INSERT INTO execution_cards(task_id,routine_id,title,scheduled_at,origin_kind,"
            "origin_id,visible,communication,shown_at) VALUES(?,NULL,?,?,'event','obs',1,?,?)",
            (task.id, title, now, "Priya moved the renewal call to Friday.", now),
        )
        tasks.finish(database, task, "completed", now=now, result="Told the rep.")
    return task.id


def _listed(rpc: Rpc) -> list[str]:
    return [card["id"] for card in rpc.call("execution.list")["cards"]]


def attend(rpc: Rpc, params: dict[str, str]):
    question = rpc.call("task.questions", {"task_id": params["task_id"]})
    if question.get("question_id") and question.get("questions"):
        params = {**params, "question_id": question["question_id"]}
    return rpc.call("execution.attention", params)


def test_not_now_sets_a_card_aside_until_eight_the_next_morning_in_the_reps_time_zone(
    rpc: Rpc, clock: MovableClock
) -> None:
    config.save_rep_timezone("America/New_York")
    card = result_card(clock.now)
    assert _listed(rpc) == [card]
    aside = attend(rpc, {"task_id": card, "action": "not_now"})
    assert aside == {"accepted": True, "until_at": _NEXT_MORNING}
    assert _listed(rpc) == []
    assert rpc.call("execution.get", {"task_id": card})["card"]["set_aside_until"] == _NEXT_MORNING
    clock.now = datetime.fromtimestamp(_NEXT_MORNING - 60, UTC)
    assert _listed(rpc) == []
    clock.now = datetime.fromtimestamp(_NEXT_MORNING, UTC)
    assert _listed(rpc) == [card]
    assert rpc.call("execution.get", {"task_id": card})["card"]["set_aside_until"] is None


def test_a_waiting_card_back_in_the_morning_tells_the_rep_nothing_new(
    rpc: Rpc, clock: MovableClock
) -> None:
    config.save_rep_timezone("America/New_York")
    with closing(connect()) as database:
        card = stuck_cards.raise_card(
            database,
            key="offer:1",
            title="Atlas couldn't follow the offer",
            reason="The thread can't be read.",
            now=clock.now.timestamp(),
        )
    assert _notice_kinds(rpc) == ["stuck"]
    attend(rpc, {"task_id": card, "action": "not_now"})
    clock.now = datetime.fromtimestamp(_NEXT_MORNING, UTC)
    assert card in _listed(rpc)
    assert _notice_kinds(rpc) == []


def test_the_one_hour_not_now_and_not_interested_are_gone(rpc: Rpc, clock: MovableClock) -> None:
    card = result_card(clock.now)
    for action in ("postpone", "decline", "restore"):
        with pytest.raises(RpcError, match="action"):
            rpc.call(
                "execution.attention",
                {"task_id": card, "action": action, "until_at": time.time() + 3600},
            )
    assert _listed(rpc) == [card]


def test_a_dismissed_result_leaves_for_good_and_what_atlas_did_brings_it_back(
    rpc: Rpc, clock: MovableClock
) -> None:
    card = result_card(clock.now)
    assert attend(rpc, {"task_id": card, "action": "dismiss"}) == {
        "accepted": True,
        "until_at": None,
    }
    clock.now += timedelta(days=2)
    assert _listed(rpc) == []
    assert rpc.call("execution.get", {"task_id": card})["card"]["dismissed"] is True
    [dismissed] = rpc.call("trail.dismissed")["cards"]
    assert dismissed["card"] == "atlas"
    assert dismissed["id"] == card
    assert dismissed["heading"] == "Acme's renewal moved to Friday"
    assert rpc.call("trail.bring_back", {"card": "atlas", "id": card}) == {
        "accepted": True,
        "brought": "card",
    }
    assert _listed(rpc) == [card]
    assert rpc.call("execution.get", {"task_id": card})["card"]["dismissed"] is False
    assert rpc.call("trail.dismissed")["cards"] == []


def test_dismissing_a_stuck_card_stops_its_work_and_dismisses_it(
    rpc: Rpc, clock: MovableClock
) -> None:
    with closing(connect()) as database:
        card = stuck_cards.raise_card(
            database,
            key="offer:1",
            title="Atlas couldn't follow the offer",
            reason="The thread can't be read.",
            now=clock.now.timestamp(),
        )
    assert attend(rpc, {"task_id": card, "action": "dismiss"})["accepted"]
    assert card not in _listed(rpc)
    after = rpc.call("execution.get", {"task_id": card})["card"]
    assert (after["stuck_reason"], after["dismissed"]) == (None, True)
    assert [each["id"] for each in rpc.call("trail.dismissed")["cards"]] == [card]
    assert _notice_kinds(rpc) == []


def test_dismissing_a_question_card_stops_the_work_waiting_for_the_answer(
    rpc: Rpc, clock: MovableClock
) -> None:
    card = result_card(clock.now)
    with closing(connect()) as database, transaction(database):
        database.execute(
            "UPDATE tasks SET status='waiting',wait_reason='answer' WHERE id=?", (card,)
        )
    assert attend(rpc, {"task_id": card, "action": "dismiss"})["accepted"]
    after = rpc.call("execution.get", {"task_id": card})["card"]
    assert (after["task"]["status"], after["dismissed"], after["needs_you"]) == (
        "stopped",
        True,
        False,
    )


@pytest.mark.parametrize("wait", ["sign-in", "check-in", "budget", "try-again", "connect"])
def test_dismissing_a_stuck_card_stops_the_work_waiting_on_the_rep(
    rpc: Rpc, clock: MovableClock, wait: str
) -> None:
    # A stuck card has no Stop: its Dismiss is the rep's stop, a sign-in's as much as any other.
    card = result_card(clock.now)
    with closing(connect()) as database, transaction(database):
        database.execute("UPDATE tasks SET status='waiting',wait_reason=? WHERE id=?", (wait, card))
    assert attend(rpc, {"task_id": card, "action": "dismiss"})["accepted"]
    after = rpc.call("execution.get", {"task_id": card})["card"]
    assert (after["task"]["status"], after["dismissed"], after["needs_you"]) == (
        "stopped",
        True,
        False,
    )


def test_a_card_whose_work_its_dismiss_stopped_isnt_brought_back_and_says_why(
    rpc: Rpc, clock: MovableClock
) -> None:
    """Brought back, it would show nowhere: its work is stopped and holds nothing to show."""
    asking = result_card(clock.now)
    with closing(connect()) as database, transaction(database):
        database.execute(
            "UPDATE tasks SET status='waiting',wait_reason='answer' WHERE id=?", (asking,)
        )
    with closing(connect()) as database:
        stuck = stuck_cards.raise_card(
            database,
            key="offer:2",
            title="Atlas couldn't follow the offer",
            reason="The thread can't be read.",
            now=clock.now.timestamp(),
        )
    for card in (asking, stuck):
        assert attend(rpc, {"task_id": card, "action": "dismiss"})["accepted"]
        with pytest.raises(RpcError) as refused:
            rpc.call("trail.bring_back", {"card": "atlas", "id": card})
        assert "stopped" in refused.value.message
    assert sorted(each["id"] for each in rpc.call("trail.dismissed")["cards"]) == sorted(
        [asking, stuck]
    )


def test_an_untouched_result_with_no_time_zone_leaves_home_a_day_later(
    rpc: Rpc, clock: MovableClock
) -> None:
    card = result_card(clock.now)
    clock.now += timedelta(days=1) - timedelta(minutes=1)
    assert _listed(rpc) == [card]
    clock.now += timedelta(minutes=1)
    assert _listed(rpc) == []
    records = rpc.call("trail.list")["records"]
    [kept] = [record for record in records if record["id"] == "result:" + card]
    assert kept["text"] == "Acme's renewal moved to Friday"
    assert kept["link"] == {"to": "card", "id": card, "tab": None}
    assert rpc.call("execution.get", {"task_id": card})["card"]["id"] == card


def test_results_that_faded_never_push_a_card_that_needs_the_rep_off_home(
    rpc: Rpc, clock: MovableClock
) -> None:
    for each in range(200):
        result_card(clock.now + timedelta(seconds=each), f"Result {each}")
    clock.now += timedelta(days=1, hours=1)
    stuck = result_card(clock.now, "Acme's questionnaire is behind a sign-in")
    with closing(connect()) as database:
        stuck_cards.stuck(database, stuck, "The portal needs a sign-in.", now=clock.now.timestamp())
    assert _listed(rpc) == [stuck]


def _notice_kinds(rpc: Rpc) -> list[str]:
    claimed = rpc.call("notification.claim", {"device_id": "mac"})["notifications"]
    return [notice["kind"] for notice in claimed]


def test_a_card_stuck_while_set_aside_comes_back_at_once_and_tells_the_rep(
    rpc: Rpc, clock: MovableClock
) -> None:
    config.save_rep_timezone("America/New_York")
    card = result_card(clock.now)
    attend(rpc, {"task_id": card, "action": "not_now"})
    with closing(connect()) as database:
        stuck_cards.stuck(database, card, "Atlas lost the thread.", now=clock.now.timestamp())
    assert _listed(rpc) == [card]
    assert rpc.call("execution.get", {"task_id": card})["card"]["set_aside_until"] is None
    assert _notice_kinds(rpc) == ["stuck"]


def test_a_card_set_aside_whose_work_asks_a_new_question_comes_back_and_tells_the_rep(
    rpc: Rpc, clock: MovableClock
) -> None:
    config.save_rep_timezone("America/New_York")
    card = result_card(clock.now)
    attend(rpc, {"task_id": card, "action": "not_now"})
    asked = {"questions": [{"question": "Which owner should it have?"}]}
    with closing(connect()) as database:
        with transaction(database):
            database.execute(
                "INSERT INTO task_steps VALUES(?,?,'AskUserQuestion',?,'completed','{}')",
                (card, "ask", json.dumps(asked)),
            )
            database.execute(
                "UPDATE tasks SET status='waiting',wait_reason='answer' WHERE id=?", (card,)
            )
        notifications.record(database, card, clock.now.timestamp())
    assert _listed(rpc) == [card]
    assert _notice_kinds(rpc) == ["question"]


def test_a_dismissed_card_that_becomes_stuck_comes_back_and_tells_the_rep(
    rpc: Rpc, clock: MovableClock
) -> None:
    card = result_card(clock.now)
    attend(rpc, {"task_id": card, "action": "dismiss"})
    with closing(connect()) as database:
        stuck_cards.stuck(database, card, "Atlas lost the thread.", now=clock.now.timestamp())
    assert _listed(rpc) == [card]
    assert rpc.call("execution.get", {"task_id": card})["card"]["dismissed"] is False
    assert rpc.call("trail.dismissed")["cards"] == []
    assert _notice_kinds(rpc) == ["stuck"]


def _chat_question(at: datetime) -> str:
    """A chat's run waiting for the rep's answer to its question, with its notice."""
    now = at.timestamp()
    with closing(connect()) as database:
        with transaction(database):
            session = uuid.uuid4().hex
            sessions.create_session(database, session, source="chat", model="gpt", now=now)
            message = sessions.add_message(
                database, session, sessions.Message("user", "Draft the renewal"), now=now
            )
            task = tasks.begin(
                database,
                session_id=session,
                message_id=message,
                instruction="Draft the renewal",
                trigger="chat",
                toolset="chat",
                owner="atlas",
                now=now,
            )
            tasks.start_step(
                database,
                task,
                "review-question",
                "AskUserQuestion",
                '{"questions":[{"question":"Which version?"}]}',
            )
            tasks.complete_step(
                database, task, "review-question", '{"questions":[{"question":"Which version?"}]}'
            )
            database.execute(
                "UPDATE tasks SET status='waiting',wait_reason='answer' WHERE id=?", (task.id,)
            )
        notifications.record(database, task.id, now)
    return task.id


def test_a_chats_question_set_aside_waits_until_eight_and_its_notice_settles(
    rpc: Rpc, clock: MovableClock
) -> None:
    config.save_rep_timezone("America/New_York")
    asking = _chat_question(clock.now)

    aside = attend(rpc, {"task_id": asking, "action": "not_now"})

    assert aside == {"accepted": True, "until_at": _NEXT_MORNING}
    assert rpc.call("task.questions", {"task_id": asking})["set_aside_until"] == _NEXT_MORNING
    assert _notice_kinds(rpc) == []
    clock.now = datetime.fromtimestamp(_NEXT_MORNING, UTC)
    rpc.call("execution.list")
    assert rpc.call("task.questions", {"task_id": asking})["set_aside_until"] is None


def test_bring_it_back_now_undoes_not_now_on_a_card_and_on_a_chats_question(
    rpc: Rpc, clock: MovableClock
) -> None:
    # Live 2026-10-20 a set-aside card was gone from Approvals and Home until 8am, and a set-aside
    # question in a chat had no way back.
    config.save_rep_timezone("America/New_York")
    card = result_card(clock.now)
    attend(rpc, {"task_id": card, "action": "not_now"})
    assert _listed(rpc) == []
    aside = rpc.call("execution.list", {"set_aside": True})["cards"]
    assert [each["id"] for each in aside] == [card]
    assert attend(rpc, {"task_id": card, "action": "back_now"})["accepted"]
    assert _listed(rpc) == [card]
    assert rpc.call("execution.list", {"set_aside": True})["cards"] == []
    assert rpc.call("execution.get", {"task_id": card})["card"]["set_aside_until"] is None

    asking = _chat_question(clock.now)
    attend(rpc, {"task_id": asking, "action": "not_now"})
    assert attend(rpc, {"task_id": asking, "action": "back_now"})["accepted"]
    assert rpc.call("task.questions", {"task_id": asking})["set_aside_until"] is None


def test_a_dismissed_card_isnt_brought_back(rpc: Rpc, clock: MovableClock) -> None:
    # Code review of PR 103: Bring it back now said yes on a card dismissed meanwhile (from
    # another window), so "Atlas couldn't bring it back." never showed.
    config.save_rep_timezone("America/New_York")
    card = result_card(clock.now)
    attend(rpc, {"task_id": card, "action": "not_now"})
    attend(rpc, {"task_id": card, "action": "dismiss"})

    assert not attend(rpc, {"task_id": card, "action": "back_now"})["accepted"]
    assert _listed(rpc) == []


def test_dismissing_a_chats_question_stops_the_run_waiting_for_it(
    rpc: Rpc, clock: MovableClock
) -> None:
    asking = _chat_question(clock.now)

    assert attend(rpc, {"task_id": asking, "action": "dismiss"})["accepted"]

    [task] = [each for each in rpc.call("task.list")["tasks"] if each["id"] == asking]
    assert task["status"] == "stopped"
