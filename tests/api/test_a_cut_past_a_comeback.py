"""The user's own cut (Ask it again, or an edit of an earlier message) past a Comeback still
waiting for a place: the cut takes away its hidden wake, so it is let go rather than run without
one, and its item's check comes back after the user's turn, as when the user wrote before it was
picked up (docs/adr/2026-11-16-a-due-check-on-a-chats-item-comes-back-in-that-chat.md)."""

from contextlib import closing

import pytest

from atlas import config
from atlas.store import tasks
from atlas.store.db import connect
from tests.api.comeback_chats import (
    at,
    chat_with_item,
    check_rows,
    is_comeback,
    says,
    wait_until,
)
from tests.api.rpc import Rpc
from tests.api.test_when_a_comeback_starts import asks, one_place
from tests.fakes.clock import MovableClock
from tests.fakes.fake_openai import FakeOpenAI

ASKED = "Track this outcome through its remaining steps."


@pytest.fixture
def clock() -> MovableClock:
    return MovableClock(at(8))


def _turns(session: str) -> list[tasks.Task]:
    with closing(connect()) as database:
        return [
            found
            for (task_id,) in database.execute(
                "SELECT id FROM tasks WHERE session_id=? AND parent_id IS NULL ORDER BY rowid",
                (session,),
            )
            if (found := tasks.find(database, task_id)) is not None
        ]


def test_a_cut_past_a_comeback_waiting_for_a_place_lets_it_go_and_comes_back_after(
    rpc: Rpc, fake_openai: FakeOpenAI, clock: MovableClock
) -> None:
    config.save_rep_timezone("UTC")
    session, item = chat_with_item(fake_openai, rpc, at(9).timestamp())
    taken = one_place(rpc, fake_openai, clock)
    clock.now = at(9)
    wait_until(lambda: len(check_rows(item)) == 1)
    [(_, first)] = check_rows(item)
    fake_openai.reply(says("Still tracking the Lisbon hotel."), when=asks(ASKED))
    fake_openai.reply("", when=is_comeback)
    [asked] = [
        m
        for m in rpc.call("session.history", {"session_id": session})["messages"]
        if m["role"] == "rep"
    ]

    rpc.call(
        "prompt.submit",
        {
            "session_id": session,
            "text": ASKED,
            "truncate_before_message_id": asked["id"],
            "confirm_truncate": True,
        },
    )
    taken.release()
    clock.now = at(9, 1)

    wait_until(lambda: len(check_rows(item)) == 2)
    wait_until(lambda: all(tasks.terminal(turn) for turn in _turns(session)))
    with closing(connect()) as database:
        let_go = tasks.find(database, str(first))
    assert let_go is not None and let_go.status == "stopped"
    [*_, again] = check_rows(item)
    with closing(connect()) as database:
        came = tasks.find(database, str(again[1]))
    assert came is not None and came.status == "completed"
    assert sum(is_comeback(body) for body in fake_openai.requests) == 1
