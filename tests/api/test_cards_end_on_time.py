"""Every card Atlas brings ends on time (.scratch/card-lifecycle/spec.md), through the engine with
a fake clock: a question, a ready-to-approve card and a stuck card leave Home within minutes of
the end of the user's working day as gone unanswered, with proactivity and the rounds off and no
model call; the item stays open and Bring back works. A result fades at the end of its day and
stays in What Atlas did."""

import time
import uuid
from contextlib import closing
from datetime import UTC, datetime, timedelta

import pytest

from atlas import config, paths
from atlas.api.card_endings import EVERY
from atlas.store import open_items, sessions, stuck_cards, tasks
from atlas.store.db import connect, transaction
from tests.api.rpc import Rpc
from tests.fakes.clock import MovableClock
from tests.fakes.fake_openai import FakeOpenAI
from tests.waits import HANG_GUARD

# The test clock's 15:00 UTC on 9 October is 11:00 in New York, whose working day ends at 20:00:
# midnight UTC.
END = datetime(2026, 10, 10, 0, 0, tzinfo=UTC)
KINDS = {"answer": "question", "approval": "ready-to-approve card", "blocked": "stuck card"}


@pytest.fixture(autouse=True)
def proactivity_off() -> None:
    paths.config_file().write_text("proactivity:\n  enabled: false\n")
    config.save_rep_timezone("America/New_York")


def a_card(clock: MovableClock, *, waits_on: str | None) -> tuple[str, str]:
    """An Atlas card on an open item, in front of the user since now, its work waiting on them
    for `waits_on` or finished with a result: (card, item)."""
    now = clock.now.timestamp()
    with closing(connect()) as database, transaction(database):
        item = open_items.add(
            database,
            {
                "goal_key": "kush",
                "text": "Kush's intro call",
                "done_when": "A call time is confirmed",
                "waiting_on": "user",
                "check_at": None,
            },
            evidence="Kush's email.",
            task_id="",
            now=now,
        )
        session = uuid.uuid4().hex
        sessions.create_session(database, session, source="event", model="gpt", now=now)
        message = sessions.add_message(database, session, sessions.Message("user", "Look"), now=now)
        task = tasks.begin(
            database,
            session_id=session,
            message_id=message,
            instruction="Look into Kush's intro",
            trigger="event",
            toolset="proactive",
            owner="atlas",
            now=now,
        )
        database.execute(
            "INSERT INTO execution_cards(task_id,routine_id,title,scheduled_at,origin_kind,"
            "origin_id,visible,communication,shown_at,open_item_id) "
            "VALUES(?,NULL,'Reply to Kush?',?,'event','obs',1,?,?,?)",
            (task.id, now, "Kush asked for an intro call this week.", now, item.id),
        )
        if waits_on is None:
            tasks.finish(database, task, "completed", now=now, result="Told the user.")
        else:
            database.execute(
                "UPDATE tasks SET status='waiting',wait_reason=?,updated_at=? WHERE id=?",
                (waits_on, now, task.id),
            )
    return task.id, item.id


def listed(rpc: Rpc) -> list[str]:
    return [card["id"] for card in rpc.call("execution.list")["cards"]]


def gone(rpc: Rpc, card: str) -> None:
    """Wait for the end-time tick's next pass to take `card` off Home."""
    deadline = time.monotonic() + HANG_GUARD
    while card in listed(rpc):
        assert time.monotonic() < deadline, "the card is still on Home"
        time.sleep(0.05)


@pytest.mark.parametrize("waits_on", ["answer", "approval", "blocked"])
def test_a_card_waiting_on_the_user_leaves_at_the_end_of_their_day_with_proactivity_off(
    rpc: Rpc, clock: MovableClock, fake_openai: FakeOpenAI, waits_on: str
) -> None:
    card, item = a_card(clock, waits_on=waits_on)
    clock.now = END - timedelta(minutes=1)
    time.sleep(1)
    assert card in listed(rpc)

    clock.now = END + timedelta(seconds=EVERY)
    gone(rpc, card)

    after = rpc.call("execution.get", {"task_id": card})["card"]
    assert after["dismissed"] is True
    assert after["withdrawn_reason"].startswith(f"This {KINDS[waits_on]} went unanswered")
    assert after["task"]["status"] == "stopped"
    with closing(connect()) as database:
        found = open_items.get(database, item)
    assert found is not None and found.status == "open"
    assert fake_openai.requests == []

    assert rpc.call("trail.bring_back", {"card": "atlas", "id": card}) == {
        "accepted": True,
        "brought": "card",
    }
    assert card in listed(rpc)


def test_a_card_leaves_at_its_items_deadline_when_that_comes_first(
    rpc: Rpc, clock: MovableClock
) -> None:
    card, item = a_card(clock, waits_on="answer")
    with closing(connect()) as database:
        found = open_items.get(database, item)
        assert found is not None
        open_items.change(
            database,
            item,
            found.revision,
            {"deadline": (clock.now + timedelta(hours=2)).timestamp()},
            evidence="The call is at 1 pm.",
            task_id="",
            now=clock.now.timestamp(),
        )
    clock.now += timedelta(hours=2, seconds=EVERY)
    gone(rpc, card)


def test_a_stuck_card_leaves_at_the_end_of_the_day_and_its_block_raises_a_fresh_one(
    rpc: Rpc, clock: MovableClock
) -> None:
    with closing(connect()) as database:
        stuck = stuck_cards.raise_card(
            database,
            key="offer:1",
            title="Atlas couldn't follow the offer",
            reason="The thread can't be read.",
            now=clock.now.timestamp(),
        )
    assert stuck in listed(rpc)
    clock.now = END + timedelta(seconds=EVERY)
    gone(rpc, stuck)

    clock.now = END + timedelta(hours=10)  # 10:00 in New York the next day
    with closing(connect()) as database:
        again = stuck_cards.raise_card(
            database,
            key="offer:1",
            title="Atlas couldn't follow the offer",
            reason="The thread can't be read.",
            now=clock.now.timestamp(),
        )
    assert again != stuck
    assert listed(rpc) == [again]
    assert rpc.call("execution.get", {"task_id": again})["card"]["stuck_reason"]


def test_a_result_fades_at_the_end_of_the_day_and_stays_in_what_atlas_did(
    rpc: Rpc, clock: MovableClock
) -> None:
    card, item = a_card(clock, waits_on=None)
    clock.now = END - timedelta(minutes=1)
    assert listed(rpc) == [card]
    clock.now = END
    assert listed(rpc) == []
    records = rpc.call("trail.list")["records"]
    assert "result:" + card in {record["id"] for record in records}
    assert rpc.call("execution.get", {"task_id": card})["card"]["dismissed"] is False
    with closing(connect()) as database:
        found = open_items.get(database, item)
    assert found is not None and found.status == "open"
