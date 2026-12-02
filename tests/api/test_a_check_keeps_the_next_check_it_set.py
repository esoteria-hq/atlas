"""A check's run that sets its item's Next check keeps it: the check comes due and runs even when
it came due while that run still went on, and the run itself carries on after it waited, whether
it moved the check or cleared it (formal/wake_ups: NoCheckDropped, NeverStoppedByItsOwnCheck;
docs/adr/2026-11-15-a-due-next-check-starts-a-wake-up.md)."""

import time
from contextlib import closing
from datetime import timedelta

import pytest

from atlas import config
from atlas.store import execution_cards, open_items, tasks
from atlas.store.db import connect
from atlas.store.lifecycles import TASKS
from tests.api.open_item_writes import file_call
from tests.api.rpc import Rpc
from tests.api.test_a_due_next_check_starts_a_wake_up import (
    at,
    check_cards,
    check_rows,
    is_check,
    tracked,
    wait_until,
)
from tests.fakes.clock import MovableClock
from tests.fakes.fake_openai import FakeOpenAI, ToolCall
from tests.fakes.holds import Hold


@pytest.fixture
def clock() -> MovableClock:
    return MovableClock(at(8))


def _item(identifier: str) -> open_items.Item:
    with closing(connect()) as database:
        found = open_items.get(database, identifier)
    assert found is not None
    return found


def _status(card: execution_cards.Card) -> str:
    with closing(connect()) as database:
        task = tasks.find(database, card.task_id)
    assert task is not None
    return task.status


def _sets_check(item: str, when: float) -> ToolCall:
    """The check's run writes its item's Next check for `when`."""
    return ToolCall(
        "UpdateOpenItems",
        file_call(
            {
                "action": "edit",
                "id": item,
                "check_at": when,
                "check_reason": "their answer is due by then",
                "evidence": "Asked Acme for the PO; they answer within minutes.",
            }
        ),
    )


def _clears_check(item: str) -> ToolCall:
    """The check's run leaves its item waiting for news: nothing more to check."""
    return ToolCall(
        "UpdateOpenItems",
        file_call(
            {
                "action": "edit",
                "id": item,
                "check_at": None,
                "check_reason": "nothing more to check until Acme writes",
                "evidence": "Acme said they will send the PO when it is signed.",
            }
        ),
    )


def _checks_asked(fake: FakeOpenAI) -> int:
    return sum(1 for body in fake.requests if is_check(body))


def _fenced() -> list[str]:
    with closing(connect()) as database:
        return [why for (why,) in database.execute("SELECT why FROM task_fences")]


def test_a_check_its_run_set_that_came_due_while_it_ran_still_runs(
    rpc: Rpc, fake_openai: FakeOpenAI, clock: MovableClock
) -> None:
    config.save_rep_timezone("UTC")
    item = tracked(fake_openai, rpc, "acme", at(9).timestamp())
    later = at(9, 6).timestamp()
    slow = Hold()
    fake_openai.reply(_sets_check(item, later), when=is_check)
    fake_openai.reply(slow, "Nothing changed yet.", when=is_check)
    fake_openai.reply("Acme's PO isn't in yet.", when=is_check)

    clock.now = at(9, 5)
    slow.wait_reached()
    assert _item(item).check_at == later
    # The run goes on past its own Next check, the clock moving in steps its lease outlives.
    for seconds in (20, 40, 60, 80):
        time.sleep(0.5)
        clock.now = at(9, 5) + timedelta(seconds=seconds)
    wait_until(lambda: len(check_rows(item)) == 2)
    slow.release()

    wait_until(
        lambda: (
            len(check_cards(item)) == 2
            and _status(check_cards(item)[1]) not in TASKS.group("unfinished")
        )
    )
    assert [_status(card) for card in check_cards(item)] == ["completed", "completed"]
    assert _checks_asked(fake_openai) == 3
    assert _fenced() == []


def test_a_check_that_set_its_items_next_check_carries_on_after_a_busy_model(
    rpc: Rpc, fake_openai: FakeOpenAI, clock: MovableClock
) -> None:
    config.save_rep_timezone("UTC")
    item = tracked(fake_openai, rpc, "acme", at(9).timestamp())
    fake_openai.reply(_sets_check(item, at(12).timestamp()), when=is_check)
    fake_openai.fail(503, when=is_check)
    fake_openai.reply("Asked Acme; their answer is due at noon.", when=is_check)

    clock.now = at(9, 5)
    wait_until(lambda: bool(check_cards(item)) and _status(check_cards(item)[0]) == "waiting")
    clock.now = at(9, 5) + timedelta(seconds=10)

    wait_until(lambda: _status(check_cards(item)[0]) not in TASKS.group("unfinished"))
    assert _status(check_cards(item)[0]) == "completed"
    assert _checks_asked(fake_openai) == 3
    assert _item(item).check_at == at(12).timestamp()
    assert _fenced() == []


def test_a_check_that_cleared_its_items_next_check_carries_on_after_a_busy_model(
    rpc: Rpc, fake_openai: FakeOpenAI, clock: MovableClock
) -> None:
    config.save_rep_timezone("UTC")
    item = tracked(fake_openai, rpc, "acme", at(9).timestamp())
    fake_openai.reply(_clears_check(item), when=is_check)
    fake_openai.fail(503, when=is_check)
    fake_openai.reply("Acme will send the PO once it is signed.", when=is_check)

    clock.now = at(9, 5)
    wait_until(lambda: bool(check_cards(item)) and _status(check_cards(item)[0]) == "waiting")
    assert _item(item).check_at is None
    clock.now = at(9, 5) + timedelta(seconds=10)

    wait_until(lambda: _status(check_cards(item)[0]) not in TASKS.group("unfinished"))
    assert _fenced() == []
    assert _status(check_cards(item)[0]) == "completed"
    assert _checks_asked(fake_openai) == 3
    assert _item(item).check_at is None
