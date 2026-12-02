"""A Comeback is one run on its Open item: it waits for a Wake-up at work on that item, and once
that is done, a Comeback whose Next check moved meanwhile is let go and its chat shows nothing;
one that ran ends its check as a check's Wake-up does
(docs/adr/2026-11-16-a-due-check-on-a-chats-item-comes-back-in-that-chat.md)."""

from contextlib import closing

import pytest

from atlas import config
from atlas.harness.undelivered_reply import UNSENT_COMEBACK
from atlas.store import open_items, tasks, wake_up_ends
from atlas.store.db import connect
from tests.api.comeback_chats import (
    at,
    chat_with_item,
    check_rows,
    done,
    ended,
    is_comeback,
    move_check,
    says,
    turn_of,
    wait_until,
    wake_up_at_work_on,
)
from tests.api.rpc import Rpc
from tests.fakes.clock import MovableClock
from tests.fakes.fake_openai import FakeOpenAI
from tests.waits import quiet_for


@pytest.fixture
def clock() -> MovableClock:
    return MovableClock(at(8))


def _end_of(item: str, now: float) -> wake_up_ends.End:
    with closing(connect()) as database:
        [(row,)] = database.execute(
            "SELECT id FROM proactive_observations WHERE source='atlas.check' "
            "AND json_extract(context_json,'$.item')=?",
            (item,),
        ).fetchall()
        return wake_up_ends.of(database, [row], now=now)[row]


@pytest.mark.parametrize("hour", [12, None], ids=["moved", "cleared"])
def test_a_comeback_waits_for_the_items_wake_up_and_is_let_go_once_its_check_moved(
    rpc: Rpc, fake_openai: FakeOpenAI, clock: MovableClock, hour: int | None
) -> None:
    moved_to = at(hour).timestamp() if hour is not None else None
    config.save_rep_timezone("UTC")
    session, item = chat_with_item(fake_openai, rpc, at(9).timestamp())
    before = rpc.call("session.history", {"session_id": session})["messages"]
    job = rpc.call("task.list", {"session_id": session, "latest": True})["tasks"]
    holder = wake_up_at_work_on(item)

    clock.now = at(9, 5)
    wait_until(lambda: turn_of(item) is not None)
    assert quiet_for(0.75, lambda: any(is_comeback(b) for b in fake_openai.requests))
    held = _end_of(item, clock().timestamp())
    assert (held.ending, held.why) == (
        "held",
        f"behind task {holder}, at work on its Open item or thread",
    )
    move_check(item, moved_to)
    done(holder)

    wait_until(lambda: ended(item))
    turn = turn_of(item)
    assert turn is not None and turn.status == "stopped"
    assert not any(is_comeback(b) for b in fake_openai.requests)
    assert rpc.call("session.history", {"session_id": session})["messages"] == before
    assert rpc.call("task.list", {"session_id": session, "latest": True})["tasks"] == job
    end = _end_of(item, clock().timestamp())
    assert (end.ending, end.why) == ("dropped", "its Open item's Next check changed since")
    with closing(connect()) as database:
        kept = open_items.get(database, item)
    assert kept is not None
    assert (kept.monitoring, kept.check_at) == ("active", moved_to)


def test_a_comeback_that_spoke_ends_its_check_done_and_clears_its_next_check(
    rpc: Rpc, fake_openai: FakeOpenAI, clock: MovableClock
) -> None:
    config.save_rep_timezone("UTC")
    _, item = chat_with_item(fake_openai, rpc, at(9).timestamp())
    fake_openai.reply(says("The Harbour is still €210; book it?"), when=is_comeback)

    clock.now = at(9, 5)
    wait_until(lambda: ended(item))

    end = _end_of(item, clock().timestamp())
    assert end.said == "done, told: it said “The Harbour is still €210; book it?”"
    assert [stage for stage, _ in check_rows(item)] == ["admitted"]
    with closing(connect()) as database:
        cleared = open_items.get(database, item)
        turn = tasks.find(database, end.task_id or "")
    assert cleared is not None and (cleared.monitoring, cleared.check_at) == ("active", None)
    assert turn is not None and turn.status == "completed"


def test_a_silent_comebacks_end_says_it_told_the_user_nothing(
    rpc: Rpc, fake_openai: FakeOpenAI, clock: MovableClock
) -> None:
    config.save_rep_timezone("UTC")
    session, item = chat_with_item(fake_openai, rpc, at(9).timestamp())
    before = rpc.call("session.history", {"session_id": session})["messages"]
    # Words alone are told once they reached nobody; words it still ends on stay its own.
    reminded = len(fake_openai.requests)
    fake_openai.reply(
        "Nothing new on either hotel; staying quiet.",
        when=lambda body: is_comeback(body) and UNSENT_COMEBACK in str(body),
    )
    fake_openai.reply("Nothing new on either hotel.", when=is_comeback)

    clock.now = at(9, 5)
    wait_until(lambda: ended(item))

    assert sum(UNSENT_COMEBACK in str(body) for body in fake_openai.requests[reminded:]) == 1
    end = _end_of(item, clock().timestamp())
    assert (end.ending, end.how) == ("done", "nothing")
    assert "it said" not in end.said
    assert rpc.call("session.history", {"session_id": session})["messages"] == before
