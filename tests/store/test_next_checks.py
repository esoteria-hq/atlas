"""An Open item's Next check keeps what its check routine carried
(docs/adr/2026-11-15-a-due-next-check-starts-a-wake-up.md)."""

import sqlite3
from contextlib import closing

import pytest

from atlas.store import execution_cards, next_check_authority, next_checks, open_items, stuck_cards
from atlas.store.db import connect
from tests.store.work_origins import NOW, asked

UPGRADE = "202611151400_next_checks_live_on_the_item.sql"
GOAL = {
    "goal_key": "acme-contract",
    "text": "Acme's contract is out for signature.",
    "done_when": "Acme signed.",
    "next": "Look for the signature.",
    "waiting_on": "them",
    "check_at": NOW + 3600,
}


def test_a_check_card_runs_with_what_its_item_keeps() -> None:
    with closing(connect()) as database:
        asking = asked(database, "Follow Acme until they sign")
        item = open_items.add(
            database, dict(GOAL), evidence="The user asked.", task_id=asking.id, now=NOW
        )
        next_check_authority.keep(database, item.id, asking, limits=["Only Acme"], ends_at=None)
        later = asked(database, "Also chase Acme's PO")
        next_check_authority.keep(database, item.id, later, limits=["No email"], ends_at=NOW + 9)
        check = asked(database, "Acme's Next check came due")
        _a_check_card(database, check.id, item.id)

        started = execution_cards.origin(database, check.id)
        kept = next_check_authority.of(database, item.id)

    assert (started.origin, started.continues_task_id) == ("task_continuation", asking.id)
    assert kept is not None and kept.limits == ["Only Acme", "No email"]
    assert kept.ends_at == NOW + 9


def test_an_item_atlas_began_itself_is_checked_as_atlas_s_own() -> None:
    with closing(connect()) as database:
        item = open_items.add(database, dict(GOAL), evidence="Seen.", task_id="", now=NOW)
        check = asked(database, "Acme's Next check came due")
        _a_check_card(database, check.id, item.id)

        assert execution_cards.atlas_initiated(database, check.id)


def test_a_goal_past_its_end_date_stops_following_its_item_and_tells_the_user() -> None:
    with closing(connect()) as database:
        item = open_items.add(database, dict(GOAL), evidence="Seen.", task_id="", now=NOW)
        database.execute("UPDATE open_items SET check_ends_at=? WHERE id=?", (NOW + 60, item.id))

        assert [each.id for each in next_checks.due(database, NOW + 3600)] == []
        next_checks.end_passed(database, NOW + 3600)

        ended = open_items.get(database, item.id)
        assert ended is not None and (ended.monitoring, ended.check_at) == ("paused", None)
        (card,) = database.execute(
            "SELECT task_id FROM execution_cards WHERE origin_kind='follow' AND open_item_id=?",
            (item.id,),
        ).fetchone()
        raised = stuck_cards.find(database, card)
        assert raised is not None and "its deadline passed" in raised.reason


def _a_check_card(database: sqlite3.Connection, task_id: str, item_id: str) -> None:
    database.execute(
        "INSERT INTO execution_cards(task_id,title,scheduled_at,origin_kind,open_item_id) "
        "VALUES(?,'Acme',?,'check',?)",
        (task_id, NOW, item_id),
    )


@pytest.mark.parametrize(
    ("reason", "said"),
    [
        ("Acme said Friday", "It runs because: Acme said Friday. Its sources: "),
        ("Acme said Friday.", "It runs because: Acme said Friday. Its sources: "),
        ("Did Acme sign?", "It runs because: Did Acme sign? Its sources: "),
    ],
)
def test_a_checks_reason_ends_as_a_sentence(reason: str, said: str) -> None:
    with closing(connect()) as database:
        item = open_items.add(
            database, {**GOAL, "check_reason": reason}, evidence="Sent.", task_id="", now=NOW
        )

        assert said in next_checks.context(database, item.id, now=NOW)
