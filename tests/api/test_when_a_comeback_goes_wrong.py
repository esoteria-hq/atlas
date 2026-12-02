"""When a Comeback goes wrong: Try again on the stuck card of a Comeback that failed twice comes
back again in its chat; a run that lost its lease carries the same turn on, with no second; a chat
deleted while its Comeback runs ends that turn and a later check falls back to a Wake-up; Forget
everything takes the Comeback's row and turn with the rest
(docs/adr/2026-11-16-a-due-check-on-a-chats-item-comes-back-in-that-chat.md)."""

from contextlib import closing
from datetime import datetime
from typing import Any

import pytest

from atlas import config
from atlas.store import open_items, tasks, wake_up_ends
from atlas.store.db import connect
from tests.api.atlas_card_results import RESULT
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
from tests.api.test_when_a_comeback_starts import one_place
from tests.fakes.clock import MovableClock
from tests.fakes.fake_openai import FakeOpenAI, ToolCall, conversation
from tests.fakes.holds import Hold
from tests.waits import quiet_for

CHECK = "This run follows up Open item"


@pytest.fixture
def clock() -> MovableClock:
    return MovableClock(at(8))


def _first_end(item: str, now: float) -> str:
    """How the item's first inbox row (its Comeback's) ended, as the row's end says it."""
    with closing(connect()) as database:
        (row,) = database.execute(
            "SELECT id FROM proactive_observations WHERE source='atlas.check' "
            "AND json_extract(context_json,'$.item')=? ORDER BY received_at,rowid LIMIT 1",
            (item,),
        ).fetchone()
        return wake_up_ends.of(database, [row], now=now)[row].said


def _is_check(body: dict[str, Any]) -> bool:
    return CHECK in str(conversation(body)[0]["content"])


def _shown_on(rpc: Rpc, item: str) -> list[dict[str, Any]]:
    return [c for c in rpc.call("execution.list")["cards"] if c["open_item_id"] == item]


def _turns(session: str) -> list[str]:
    with closing(connect()) as database:
        return [
            str(task_id)
            for (task_id,) in database.execute(
                "SELECT id FROM tasks WHERE session_id=? AND parent_id IS NULL ORDER BY rowid",
                (session,),
            )
        ]


def _task(task_id: str) -> tasks.Task | None:
    with closing(connect()) as database:
        return tasks.find(database, task_id)


def test_try_again_on_a_twice_failed_comeback_comes_back_again(
    rpc: Rpc, fake_openai: FakeOpenAI, clock: MovableClock
) -> None:
    config.save_rep_timezone("UTC")
    session, item = chat_with_item(fake_openai, rpc, at(9).timestamp())

    def fails(now: datetime, comebacks: int) -> None:
        fake_openai.fail(400, "invalid_request_error", when=is_comeback)
        clock.now = now
        wait_until(lambda: len(check_rows(item)) == comebacks and ended(item))

    fails(at(9, 5), 1)
    assert _shown_on(rpc, item) == []
    fails(at(9, 21), 2)
    [stuck] = _shown_on(rpc, item)
    assert stuck["stuck_fix"] == "try_again"
    fake_openai.reply(says("The Harbour is still €210."), when=is_comeback)
    clock.now = at(9, 30)

    assert rpc.call("task.continue", {"task_id": stuck["id"]}) == {"accepted": True}

    wait_until(lambda: len(check_rows(item)) == 3 and ended(item))
    again = turn_of(item)
    assert again is not None and again.status == "completed"
    assert (again.session_id, again.trigger) == (session, "chat")
    assert _shown_on(rpc, item) == []


def test_a_comeback_that_lost_its_lease_carries_the_same_turn_on(
    rpc: Rpc, fake_openai: FakeOpenAI, clock: MovableClock
) -> None:
    config.save_rep_timezone("UTC")
    session, item = chat_with_item(fake_openai, rpc, at(9).timestamp())
    stall = Hold()
    looked = ToolCall("SearchPastChats", {"query": "Harbour hotel"})
    fake_openai.reply(stall, looked, when=is_comeback)
    fake_openai.reply(says("The Harbour is still €210."), when=is_comeback)

    clock.now = at(9, 5)
    stall.wait_reached()
    started = turn_of(item)
    clock.now = at(9, 7)
    stall.release()

    wait_until(lambda: ended(item))
    turn = turn_of(item)
    assert started is not None and turn is not None
    assert (turn.id, turn.status) == (started.id, "completed")
    assert [stage for stage, _ in check_rows(item)] == ["admitted"]
    assert len(_turns(session)) == 2
    shown = rpc.call("session.history", {"session_id": session})["messages"]
    assert [m["text"] for m in shown].count("The Harbour is still €210.") == 1


def test_a_chat_deleted_while_its_comeback_runs_hands_its_check_to_a_wake_up(
    rpc: Rpc, fake_openai: FakeOpenAI, clock: MovableClock
) -> None:
    """With nobody setting a new check: the item's check is set again by itself, and the next
    pass starts its Wake-up, whose card reaches Needs you."""
    config.save_rep_timezone("UTC")
    session, item = chat_with_item(fake_openai, rpc, at(9).timestamp())
    stall = Hold()
    fake_openai.reply(stall, says("The Harbour is still €210."), when=is_comeback)

    clock.now = at(9, 5)
    stall.wait_reached()
    [(_, admitted)] = check_rows(item)
    comeback = str(admitted)
    found = {
        "title": "The Harbour's rate is still €210",
        "summary": "Nothing changed on the Harbour's rate.",
    }
    fake_openai.reply(ToolCall("PublishResultCard", {**RESULT, **found}), when=_is_check)
    fake_openai.reply("Shown the user the Harbour's rate.", when=_is_check)
    rpc.call("session.delete", {"session_id": session})
    stall.release()

    wait_until(lambda: (gone := _task(comeback)) is None or tasks.terminal(gone))
    wait_until(lambda: (turn := turn_of(item)) is not None and turn.trigger == "event")
    wait_until(lambda: bool(_shown_on(rpc, item)))
    assert item_now(item).status == "open"
    assert _shown_on(rpc, item)[0]["title"] == found["title"]
    assert _first_end(item, clock().timestamp()) == "dropped: its chat was deleted"


def test_a_chat_deleted_while_its_comeback_waits_for_a_place_hands_its_check_to_a_wake_up(
    rpc: Rpc, fake_openai: FakeOpenAI, clock: MovableClock
) -> None:
    """The same as a running one: deleting the whole chat is no Stop of the item."""
    config.save_rep_timezone("UTC")
    session, item = chat_with_item(fake_openai, rpc, at(9).timestamp())
    taken = one_place(rpc, fake_openai, clock)
    clock.now = at(9)
    wait_until(lambda: turn_of(item) is not None)
    [(_, admitted)] = check_rows(item)
    found = {"title": "The Harbour's rate is still €210", "summary": "Nothing changed."}
    fake_openai.reply(ToolCall("PublishResultCard", {**RESULT, **found}), when=_is_check)
    fake_openai.reply("Shown the user the Harbour's rate.", when=_is_check)

    rpc.call("session.delete", {"session_id": session})
    taken.release()
    clock.now = at(9, 1)

    assert _task(str(admitted)) is None
    wait_until(lambda: (turn := turn_of(item)) is not None and turn.trigger == "event")
    wait_until(lambda: bool(_shown_on(rpc, item)))
    assert item_now(item).monitoring == "active"
    assert _first_end(item, clock().timestamp()) == "dropped: its chat was deleted"


def test_forget_everything_takes_the_comebacks_row_and_turn(
    rpc: Rpc, fake_openai: FakeOpenAI, clock: MovableClock
) -> None:
    config.save_rep_timezone("UTC")
    _, item = chat_with_item(fake_openai, rpc, at(9).timestamp())
    stall = Hold()
    fake_openai.reply(stall, says("The Harbour is still €210."), when=is_comeback)

    clock.now = at(9, 5)
    stall.wait_reached()
    [(_, admitted)] = check_rows(item)
    comeback = str(admitted)

    rpc.call("rep.forget")
    stall.release()

    assert check_rows(item) == []
    assert _task(comeback) is None
    with closing(connect()) as database:
        assert open_items.get(database, item) is None
    assert quiet_for(0.75, lambda: check_rows(item) or _task(comeback) is not None)
