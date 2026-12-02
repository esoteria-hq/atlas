"""An Open item has one card (.scratch/proactivity/spec.md): a card with something said on it, or
whose work waits on the user's answer, approval or fix, holds its item; a card still at work with
nothing said doesn't; and when the card leaves the user's view, OPEN_ITEMS.md says the item has
none."""

from contextlib import closing
from datetime import UTC, datetime

import pytest

from atlas import paths
from atlas.store import execution_cards, open_items, open_items_file, task_states
from atlas.store.db import connect
from atlas.store.waits import Wait
from tests.api.document_records import work

AT = datetime(2026, 10, 9, 15, 0, tzinfo=UTC)


def a_card_on_an_item(waits_on: str) -> tuple[str, str]:
    """A shown card whose work waits for `waits_on`, on an open item: (card, item)."""
    task = work("chat", "Atlas at work", AT)
    now = AT.timestamp()
    with closing(connect()) as database:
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
        database.execute(
            "INSERT INTO execution_cards(task_id,routine_id,title,scheduled_at,origin_kind,"
            "origin_id,visible,shown_at,open_item_id) VALUES(?,NULL,'Kush',?,'event','o',1,?,?)",
            (task.id, now, now, item.id),
        )
        database.execute(
            "UPDATE tasks SET status='waiting',wait_reason=? WHERE id=?", (waits_on, task.id)
        )
        open_items_file.write(database)
        database.commit()
    return task.id, item.id


@pytest.mark.parametrize(
    ("waits_on", "holds"),
    [
        ("answer", True),
        ("approval", True),
        ("blocked", True),
        ("connect", True),
        ("children", False),
    ],
)
def test_a_card_holds_its_item_only_while_it_waits_on_the_user(waits_on: str, holds: bool) -> None:
    card, item = a_card_on_an_item(waits_on)
    with closing(connect()) as database:
        held = execution_cards.item_card(database, item, besides="", now=AT.timestamp())
    assert (held == card) is holds


def test_a_stuck_card_whose_work_ended_still_holds_its_item() -> None:
    card, item = a_card_on_an_item("blocked")
    with closing(connect()) as database:
        database.execute("UPDATE tasks SET status='failed',wait_reason=NULL WHERE id=?", (card,))
        database.execute(
            "INSERT INTO stuck_cards(task_id,stuck_task_id,reason,fix,stuck_at) "
            "VALUES(?,?,'Its deadline passed.','try_again',?)",
            (card, card, AT.timestamp()),
        )
        held = execution_cards.item_card(database, item, besides="", now=AT.timestamp())
    assert held == card


def test_a_hidden_card_leaves_its_items_live_card_line() -> None:
    card, item = a_card_on_an_item("blocked")
    with closing(connect()) as database:
        execution_cards.hide(database, card)
        database.commit()
    block = paths.open_items_file().read_text().split(f"(id: {item})", 1)[1]
    assert "- Live card: none" in block


@pytest.mark.parametrize("relationship", ["followup", "helper"])
@pytest.mark.parametrize("waits_on", ["answer", "approval", "blocked"])
def test_an_old_card_holds_its_item_while_later_work_needs_the_user(
    relationship: str, waits_on: Wait
) -> None:
    card, item = a_card_on_an_item("answer")
    later = AT.timestamp() + 7 * 86400
    waiting = work("chat", "Later decision", datetime.fromtimestamp(later, UTC))
    with closing(connect()) as database:
        task_states.done(database, card, now=AT.timestamp())
        if relationship == "followup":
            database.execute("INSERT INTO execution_followups VALUES(?,?)", (waiting.id, card))
        else:
            database.execute("UPDATE tasks SET parent_id=? WHERE id=?", (card, waiting.id))
        task_states.wait_on_the_rep(database, waiting.id, waits_on, now=later)
        assert execution_cards.item_card(database, item, besides="new-card", now=later) == card
        task_states.done(database, waiting.id, now=later)
        assert execution_cards.item_card(database, item, besides="new-card", now=later) is None
