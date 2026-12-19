"""An unanswered card is remembered on its Open item, through the engine with a fake clock."""

import json
import time
import uuid
from contextlib import closing
from datetime import UTC, datetime, timedelta

import pytest

from atlas import config, paths
from atlas.api.card_endings import EVERY
from atlas.store import open_items, sessions, tasks
from atlas.store.db import connect, transaction
from tests.api.rpc import Rpc
from tests.fakes.clock import MovableClock
from tests.waits import HANG_GUARD

END = datetime(2026, 10, 10, 0, 0, tzinfo=UTC)


@pytest.fixture(autouse=True)
def proactivity_off() -> None:
    paths.config_file().write_text("proactivity:\n  enabled: false\n")
    config.save_rep_timezone("America/New_York")


def a_card(
    clock: MovableClock, waits_on: str, *, deadline: datetime | None = None
) -> tuple[str, str]:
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
        if deadline is not None:
            open_items.change(
                database,
                item.id,
                item.revision,
                {"deadline": deadline.timestamp()},
                evidence="The call must be booked by then.",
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
            "VALUES(?,NULL,'Reply to Kush',?,'event','obs',1,?,?,?)",
            (task.id, now, "Kush asked for an intro call this week.", now, item.id),
        )
        database.execute(
            "UPDATE tasks SET status='waiting',wait_reason=?,updated_at=? WHERE id=?",
            (waits_on, now, task.id),
        )
        if waits_on == "answer":
            from atlas.store import open_item_notes

            arguments = {"questions": [{"question": "Offer Kush Tuesday?", "options": ["Yes"]}]}
            database.execute(
                "INSERT INTO task_steps(task_id,call_id,name,arguments,status,output) "
                "VALUES(?,'call-1','AskUserQuestion',?,'completed','{}')",
                (task.id, json.dumps(arguments)),
            )
            open_item_notes.asked(database, item.id, "call-1", "Offer Kush Tuesday?", now)
    return task.id, item.id


def listed(rpc: Rpc) -> list[str]:
    return [card["id"] for card in rpc.call("execution.list")["cards"]]


def gone(rpc: Rpc, card: str) -> None:
    deadline = time.monotonic() + HANG_GUARD
    while card in listed(rpc):
        assert time.monotonic() < deadline, "the card is still on Home"
        time.sleep(0.05)


def decisions_asked(item: str) -> str:
    block = paths.open_items_file().read_text().split(f"(id: {item})", 1)[1]
    return next(line for line in block.splitlines() if line.startswith("- Decisions asked: "))


@pytest.mark.parametrize(
    ("waits_on", "remembered"),
    [
        (
            "answer",
            '"Offer Kush Tuesday?" (09 Oct) (not responded: question, asked 09 Oct 11:00, went '
            "unanswered 09 Oct 20:00)",
        ),
        (
            "approval",
            '"Reply to Kush: Kush asked for an intro call this week." (09 Oct) (not responded: '
            "ready-to-approve card, asked 09 Oct 11:00, went unanswered 12 Oct 11:00)",
        ),
        (
            "blocked",
            '"Reply to Kush: Kush asked for an intro call this week." (09 Oct) (not responded: '
            "stuck card, asked 09 Oct 11:00, went unanswered 09 Oct 20:00)",
        ),
    ],
)
def test_a_card_that_went_unanswered_is_remembered_on_its_item(
    rpc: Rpc, clock: MovableClock, waits_on: str, remembered: str
) -> None:
    card, item = a_card(clock, waits_on)
    assert decisions_asked(item) == (
        '- Decisions asked: "Offer Kush Tuesday?" (09 Oct)'
        if waits_on == "answer"
        else "- Decisions asked: none"
    )

    expires = (
        clock.now + timedelta(hours=72, seconds=EVERY)
        if waits_on == "approval"
        else END + timedelta(seconds=EVERY)
    )
    clock.now = expires
    gone(rpc, card)

    assert decisions_asked(item) == f"- Decisions asked: {remembered}"
    with closing(connect()) as database:
        found = open_items.get(database, item)
    assert found is not None and found.status == "open"
    assert "answered:" not in decisions_asked(item)
