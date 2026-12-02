"""An Open item's Next check keeps what its check routine carried: the upgrade switches every check
routine off and moves whose work it finishes, its limits and its goal's end date onto the item,
which a check's Wake-up runs with; a goal's end date passed stops following the item
(docs/adr/2026-11-15-a-due-next-check-starts-a-wake-up.md)."""

import json
import shutil
import sqlite3
from contextlib import closing
from pathlib import Path

import pytest

from atlas.store import execution_cards, next_check_authority, next_checks, open_items, stuck_cards
from atlas.store.db import MIGRATIONS, connect, migrate, open_database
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


@pytest.mark.no_database
def test_the_upgrade_switches_check_routines_off_and_keeps_their_authority_on_the_item(
    tmp_path: Path,
) -> None:
    before = tmp_path / "migrations"
    before.mkdir()
    for migration in MIGRATIONS.glob("*.sql"):
        if migration.name < UPGRADE:
            shutil.copy(migration, before)
    with closing(open_database()) as database:
        migrate(database, before)
        database.execute(
            "INSERT INTO open_items(id,goal_key,text,done_when,next,waiting_on,check_at,"
            "created_at,updated_at) VALUES('acme','acme','t','d','n','them',?,1,1)",
            (NOW,),
        )
        database.execute(
            "INSERT INTO routines(id,name,instruction,timezone,created_at,enabled,next_at,origin,"
            "continues_task_id,ends_at) VALUES('check','Acme','Follow up.','UTC',1,1,?,"
            "'task_continuation','chat-1',?)",
            (NOW, NOW + 86400),
        )
        database.execute(
            "INSERT INTO routine_automation(routine_id,subject,reason,goal,scope_json,match_key) "
            "VALUES('check','open_item:acme','r','g',?,'m')",
            (json.dumps({"authority_limits": ["Only Acme's deal"]}),),
        )
        database.execute(
            "INSERT INTO routine_origins(routine_id,creator_task_id,owner_task_id,dispatch_key,"
            "request,trigger,created_at) VALUES('check','chat-1','chat-1','k',"
            "'Follow Acme until they sign','chat',1)"
        )
        database.execute(
            "INSERT INTO open_item_checks(item_id,routine_id,item_revision) "
            "VALUES('acme','check',1)"
        )
        database.commit()
        migrate(database)

        assert database.execute("SELECT enabled,next_at FROM routines").fetchone() == (0, None)
        assert next_check_authority.of(database, "acme") == next_check_authority.Kept(
            "task_continuation",
            "chat-1",
            "Follow Acme until they sign",
            ["Only Acme's deal"],
            NOW + 86400,
        )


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
    """The task is the Wake-up of the item's Next check, as `events.enqueue` writes its card."""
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
