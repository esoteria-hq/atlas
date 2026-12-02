"""When a Comeback starts: its check is held while its chat's turn waits for a place, for the
user's decision or for a sign-in, and starts once that turn ends; a Comeback admitted while every
place is taken waits ready and runs when one frees; the user who writes before it is picked up
has their turn first
(docs/adr/2026-11-16-a-due-check-on-a-chats-item-comes-back-in-that-chat.md)."""

import json
from collections.abc import Callable
from contextlib import closing
from datetime import timedelta
from typing import Any

import pytest

from atlas import config, paths
from atlas.store import tasks
from atlas.store.db import connect
from tests.api.comeback_chats import (
    at,
    chat_with_item,
    check_rows,
    ended,
    is_comeback,
    item_now,
    says,
    turn_of,
    wait_until,
)
from tests.api.rpc import Rpc
from tests.fakes.clock import MovableClock
from tests.fakes.fake_openai import FakeOpenAI, ToolCall, conversation
from tests.fakes.holds import Hold
from tests.fakes.reviewer import blocked, review
from tests.waits import quiet_for

ELSEWHERE = "Draft the Q3 plan."
ASKED = "Does the Alfama have a bar?"
BLOCKED = "This saves a skill nobody asked for."
SKILL = (
    "---\nname: hotel-notes\ndescription: How the user likes hotel notes\n---\n"
    "Price first, then the cancellation terms."
)
BOOKED = "I booked the Harbour myself."


@pytest.fixture
def clock() -> MovableClock:
    return MovableClock(at(8))


def asks(words: str) -> Callable[[dict[str, Any]], bool]:
    return lambda body: words in json.dumps(conversation(body)) and not is_comeback(body)


def one_place(rpc: Rpc, fake: FakeOpenAI, clock: MovableClock, due: int = 9) -> Hold:
    """Work for one place at once, taken by a turn in another chat held at its model call, just
    before the check is due (at the hour `due`): moving the clock past its 60-second lease would
    give it back."""
    clock.now = at(due) - timedelta(seconds=20)
    settings = paths.config_file().read_text() if paths.config_file().exists() else ""
    paths.config_file().write_text(settings + "execution:\n  active_tasks: 1\n")
    taken = Hold()
    fake.reply(taken, says("Here's the Q3 plan."), when=asks(ELSEWHERE))
    elsewhere = rpc.call("session.create")["session_id"]
    rpc.call("prompt.submit", {"session_id": elsewhere, "text": ELSEWHERE})
    taken.wait_reached()
    return taken


def turns_in(session: str) -> list[tasks.Task]:
    with closing(connect()) as database:
        return [
            found
            for (task_id,) in database.execute(
                "SELECT id FROM tasks WHERE session_id=? AND parent_id IS NULL ORDER BY rowid",
                (session,),
            )
            if (found := tasks.find(database, task_id)) is not None
        ]


def asked_at(fake: FakeOpenAI, matches: Callable[[dict[str, Any]], bool]) -> int:
    return next(i for i, body in enumerate(fake.requests) if matches(body))


def test_a_comeback_admitted_while_every_place_is_taken_waits_ready_then_runs(
    rpc: Rpc, fake_openai: FakeOpenAI, clock: MovableClock
) -> None:
    config.save_rep_timezone("UTC")
    _, item = chat_with_item(fake_openai, rpc, at(9).timestamp())
    taken = one_place(rpc, fake_openai, clock)
    fake_openai.reply("", when=is_comeback)

    clock.now = at(9)
    wait_until(lambda: turn_of(item) is not None)
    assert quiet_for(0.75, lambda: any(is_comeback(b) for b in fake_openai.requests))
    waiting = turn_of(item)
    assert waiting is not None and waiting.status == "ready"
    taken.release()

    wait_until(lambda: ended(item))
    assert [stage for stage, _ in check_rows(item)] == ["admitted"]
    assert len([b for b in fake_openai.requests if is_comeback(b)]) == 1


def test_the_users_turn_waiting_for_a_place_holds_the_check_and_goes_first(
    rpc: Rpc, fake_openai: FakeOpenAI, clock: MovableClock
) -> None:
    config.save_rep_timezone("UTC")
    session, item = chat_with_item(fake_openai, rpc, at(9).timestamp())
    taken = one_place(rpc, fake_openai, clock)
    fake_openai.reply("", when=is_comeback)
    fake_openai.reply(says("Yes, a rooftop one."), when=asks(ASKED))
    rpc.send("prompt.submit", {"session_id": session, "text": ASKED})
    wait_until(lambda: turns_in(session)[-1].status == "ready")

    clock.now = at(9)
    assert quiet_for(0.75, lambda: check_rows(item))
    taken.release()

    wait_until(lambda: ended(item))
    assert asked_at(fake_openai, asks(ASKED)) < asked_at(fake_openai, is_comeback)


def test_the_user_writing_before_the_comeback_is_picked_up_goes_first(
    rpc: Rpc, fake_openai: FakeOpenAI, clock: MovableClock
) -> None:
    config.save_rep_timezone("UTC")
    session, item = chat_with_item(fake_openai, rpc, at(9).timestamp())
    taken = one_place(rpc, fake_openai, clock)
    fake_openai.reply("", when=is_comeback)
    fake_openai.reply(says("Yes, a rooftop one."), when=asks(ASKED))
    clock.now = at(9)
    wait_until(lambda: turn_of(item) is not None)

    rpc.send("prompt.submit", {"session_id": session, "text": ASKED})
    wait_until(lambda: len(turns_in(session)) == 3)
    taken.release()

    wait_until(lambda: all(tasks.terminal(turn) for turn in turns_in(session)))
    assert asked_at(fake_openai, asks(ASKED)) < asked_at(fake_openai, is_comeback)


def _set(task_id: str, change: str, *values: str) -> None:
    with closing(connect()) as database:
        database.execute(f"UPDATE tasks SET {change} WHERE id=?", (*values, task_id))
        database.commit()


def test_a_chat_paused_on_a_card_that_holds_its_turn_holds_the_check_until_they_decide(
    rpc: Rpc, fake_openai: FakeOpenAI, clock: MovableClock
) -> None:
    """A card whose yes carries the turn's work on keeps that turn waiting on it
    (`action_reviews.carries_on_waiting`): here the Auto Review card of a call that runs only in
    Atlas's run (a skill saved). Allow carries the turn on to its end, and the Comeback after."""
    config.save_rep_timezone("UTC")
    session, item = chat_with_item(fake_openai, rpc, at(9).timestamp())
    review(fake_openai, blocked(BLOCKED, "Let Atlas save its own skills"))
    fake_openai.reply(ToolCall("UpdateSkill", {"files": {"SKILL.md": SKILL}}, call_id="call-1"))
    retry = {"files": {"SKILL.md": SKILL}, "request_approval": True, "block_reason": BLOCKED}
    fake_openai.reply(ToolCall("UpdateSkill", retry, call_id="call-2"))
    fake_openai.reply("It waits for your Allow.")
    events = rpc.submit(session, "Remember how I like hotel notes written.")
    [card] = [e["payload"]["card"] for e in events if e["type"] == "approval.request"]
    paused = turns_in(session)[-1]
    assert (paused.status, paused.wait_reason) == ("waiting", "approval")
    fake_openai.reply("", when=is_comeback)

    clock.now = at(9, 5)
    assert quiet_for(0.75, lambda: check_rows(item))
    fake_openai.reply(ToolCall("UpdateSkill", {"files": {"SKILL.md": SKILL}}, call_id="call-3"))
    fake_openai.reply("Saved how you like hotel notes.")
    rpc.call("approval.decide", {"approval_id": card["id"], "decision": "approve"})

    wait_until(lambda: ended(item))
    came = turn_of(item)
    assert came is not None and came.session_id == session
    assert came.created_at >= paused.created_at


def test_a_chat_waiting_on_a_sign_in_holds_the_check_until_it_is_done(
    rpc: Rpc, fake_openai: FakeOpenAI, clock: MovableClock
) -> None:
    """The chat's turn waits on a sign-in, as the engine leaves it; the sign-in done ends that
    turn."""
    config.save_rep_timezone("UTC")
    session, item = chat_with_item(fake_openai, rpc, at(9).timestamp())
    [turn] = turns_in(session)
    _set(turn.id, "status='waiting',wait_reason=?", "sign-in")
    fake_openai.reply("", when=is_comeback)

    clock.now = at(9, 5)
    assert quiet_for(0.75, lambda: check_rows(item))
    _set(turn.id, "status='completed',wait_reason=NULL")

    wait_until(lambda: ended(item))
    came = turn_of(item)
    assert came is not None and came.session_id == session


def test_the_users_turn_that_closed_the_item_first_lets_the_comeback_go(
    rpc: Rpc, fake_openai: FakeOpenAI, clock: MovableClock
) -> None:
    config.save_rep_timezone("UTC")
    session, item = chat_with_item(fake_openai, rpc, at(9).timestamp())
    taken = one_place(rpc, fake_openai, clock)
    closed = {"action": "close", "id": item, "why": "done", "evidence": "The user booked it."}
    fake_openai.reply(ToolCall("UpdateOpenItems", closed), when=asks(BOOKED))
    fake_openai.reply(says("Booked; I've closed it."), when=asks(BOOKED))
    clock.now = at(9)
    wait_until(lambda: turn_of(item) is not None)
    [(_, admitted)] = check_rows(item)
    comeback = str(admitted)

    rpc.call("prompt.submit", {"session_id": session, "text": BOOKED})
    wait_until(lambda: len(turns_in(session)) == 3)
    taken.release()

    wait_until(lambda: all(tasks.terminal(turn) for turn in turns_in(session)))
    assert item_now(item).status != "open"
    assert not any(is_comeback(body) for body in fake_openai.requests)
    with closing(connect()) as database:
        let_go = tasks.find(database, comeback)
    assert let_go is not None and let_go.status == "stopped"
    shown = rpc.call("session.history", {"session_id": session})["messages"]
    assert shown[-1]["text"] == "Booked; I've closed it."
