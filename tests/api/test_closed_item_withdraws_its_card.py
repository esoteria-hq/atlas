"""An Open item that closes takes its live card with it, in code, whoever closed it (the tidy-up,
the Round, a chat): the card is withdrawn saying "Its Open item closed" and why, and Bring back
still works; one merged into another hands it on instead
(`test_wake_up_merging_an_item_hands_its_card_on.py`). An item closed as
done keeps a card that only reports what happened, which ends on its own; a card still waiting on
the user goes (docs/adr/2026-11-07-a-done-items-result-card-stays.md). The card's own work
closing its item is never stopped by it
(.scratch/card-lifecycle/issues/01-a-closed-open-items-card-leaves-at-once.md)."""

import time
from collections.abc import Callable
from contextlib import closing
from datetime import timedelta
from typing import Any

import pytest

from atlas import config
from atlas.store import execution_attention, heartbeat_file, open_items
from atlas.store.db import connect
from tests.api.card_drafts import a_card_with_a_draft
from tests.api.document_records import card_of_run, routine, run_of
from tests.api.open_item_steps import perform
from tests.api.rpc import Rpc
from tests.api.test_round_starts_wake_ups import is_round
from tests.api.tidy_ups import a_card_on_its_item, tidying
from tests.fakes.clock import MovableClock
from tests.fakes.fake_openai import FakeOpenAI, ToolCall
from tests.waits import HANG_GUARD


@pytest.fixture
def app_options() -> dict[str, Any]:
    return {"run_briefs": False, "own_work": {"rounds", "tidy_up"}}


def until(check: Callable[[], Any]) -> Any:
    deadline = time.monotonic() + HANG_GUARD
    while not (found := check()):
        assert time.monotonic() < deadline
        time.sleep(0.05)
    return found


def withdrawn(card: str) -> bool:
    with closing(connect()) as database:
        return execution_attention.find(database, card).dismissed


def closed(item: str) -> bool:
    with closing(connect()) as database:
        found = open_items.get(database, item)
        return found is not None and found.status != "open"


def test_an_item_closed_as_done_keeps_the_card_that_reports_it_until_its_day_ends(
    rpc: Rpc, fake_openai: FakeOpenAI, clock: MovableClock
) -> None:
    card, item = a_card_on_its_item(clock)
    closing_it = {"action": "close", "id": item, "why": "done", "evidence": "PR #94 merged."}
    fake_openai.reply(ToolCall("UpdateOpenItems", closing_it), when=tidying)
    fake_openai.reply("Closed the merged PR's item.", when=tidying)

    clock.now += timedelta(hours=1, minutes=1)

    until(lambda: closed(item))
    assert not withdrawn(card)
    assert [each["id"] for each in rpc.call("execution.list")["cards"]] == [card]
    assert rpc.call("execution.get", {"task_id": card})["card"]["withdrawn_reason"] is None


def test_an_item_closed_as_done_takes_a_card_still_waiting_on_the_user_which_can_come_back(
    rpc: Rpc, fake_openai: FakeOpenAI, clock: MovableClock
) -> None:
    card, item = a_card_on_its_item(clock)
    with closing(connect()) as database:
        database.execute(
            "UPDATE tasks SET status='waiting',wait_reason='answer' WHERE id=?", (card,)
        )
        database.commit()
    closing_it = {"action": "close", "id": item, "why": "done", "evidence": "PR #94 merged."}
    fake_openai.reply(ToolCall("UpdateOpenItems", closing_it), when=tidying)
    fake_openai.reply("Closed the merged PR's item.", when=tidying)

    clock.now += timedelta(hours=1, minutes=1)

    until(lambda: withdrawn(card))
    assert rpc.call("execution.list")["cards"] == []
    shown = rpc.call("execution.get", {"task_id": card})["card"]
    assert shown["withdrawn_reason"] == "Its Open item closed: done."
    assert rpc.call("trail.bring_back", {"card": "atlas", "id": card}) == {
        "accepted": True,
        "brought": "card",
    }
    assert [each["id"] for each in rpc.call("execution.list")["cards"]] == [card]


def test_the_work_closing_its_item_keeps_its_own_draft_for_the_user(
    rpc: Rpc, clock: MovableClock
) -> None:
    """Live run 2026-11-25-15-21-00-1366966 (ESO-281): a Wake-up drafted a thanks for an
    accepted quote and left the item open, believing the close would take its draft away."""
    card, draft, item = a_card_with_a_draft(clock.now)
    with closing(connect()) as database:
        found = open_items.get(database, item)
        assert found is not None
        open_items.change(
            database,
            item,
            found.revision,
            {},
            evidence="The buyer accepted the quote.",
            task_id=card,
            now=clock.now.timestamp(),
            resolution="fulfilled",
        )

    assert closed(item)
    assert rpc.call("execution.get", {"task_id": card})["card"]["withdrawn_reason"] is None
    assert draft in [each["id"] for each in rpc.call("approval.list")["cards"]]


def test_a_round_closing_an_item_withdraws_its_card(
    rpc: Rpc, fake_openai: FakeOpenAI, clock: MovableClock
) -> None:
    card, item = a_card_on_its_item(clock)
    closing_it = {"action": "close", "id": item, "why": "dropped", "evidence": "Akash closed it."}
    fake_openai.reply(ToolCall("UpdateOpenItems", closing_it), when=is_round)
    fake_openai.reply(ToolCall("WriteRoundNote", {"note": "Closed PR #94's item."}), when=is_round)

    # With the user's day known and something to go over, this hour's Round starts. The clock
    # stays put: a jump past its lease while it waits on a reply would hand its task back.
    config.save_rep_timezone("UTC")
    heartbeat_file.add("Watch for any charge over $100")

    until(lambda: withdrawn(card))
    shown = rpc.call("execution.get", {"task_id": card})["card"]
    assert shown["withdrawn_reason"] == "Its Open item closed: dropped."
    assert rpc.call("execution.list")["cards"] == []


def a_routine_report(clock: MovableClock) -> str:
    """A saved routine's report on Home, a document of no Open item."""
    routine_id = routine("Friday pipeline", clock.now)
    run = run_of(routine_id, clock.now)
    card_of_run(run, routine_id, clock.now)
    with closing(connect()) as database:
        database.execute("UPDATE tasks SET status='completed' WHERE id=?", (run.id,))
        database.execute(
            "UPDATE execution_cards SET visible=1,shown_at=?,communication='Pipeline is up.' "
            "WHERE task_id=?",
            (clock().timestamp(), run.id),
        )
        database.commit()
    return run.id


def test_a_chat_closing_an_item_withdraws_its_card_and_leaves_documents_alone(
    rpc: Rpc, fake_openai: FakeOpenAI, clock: MovableClock
) -> None:
    card, item = a_card_on_its_item(clock)
    report = a_routine_report(clock)
    session = rpc.call("session.create")["session_id"]

    closed = perform(
        fake_openai,
        rpc,
        session,
        {"action": "close", "id": item, "why": "not needed", "evidence": "The user said so."},
    )

    assert closed["item"]["status"] == "not_applicable"
    assert [each["id"] for each in rpc.call("execution.list")["cards"]] == [report]
    shown = rpc.call("execution.get", {"task_id": card})["card"]
    assert shown["withdrawn_reason"] == "Its Open item closed: not needed."


def test_the_users_discussion_of_a_card_closing_its_item_is_not_stopped_by_it(
    rpc: Rpc, fake_openai: FakeOpenAI, clock: MovableClock
) -> None:
    card, item = a_card_on_its_item(clock)
    closing_it = {"action": "close", "id": item, "why": "done", "evidence": "The user merged it."}
    fake_openai.reply(ToolCall("UpdateOpenItems", closing_it))
    fake_openai.reply("Closed it.")

    asked = rpc.call("execution.ask", {"task_id": card, "text": "I merged it, close this."})

    def finished() -> str | None:
        shown = rpc.call("execution.get", {"task_id": card})["card"]
        work = next(each for each in shown["followups"] if each["id"] == asked["task_id"])
        return work["status"] if work["status"] in {"completed", "stopped", "failed"} else None

    assert until(finished) == "completed"
    assert rpc.call("execution.get", {"task_id": card})["card"]["withdrawn_reason"] is None
