"""An Open item saved before owners were named keeps its meaning ("me" was always the user), and
its check, saved with the old instruction, acts on whose job it is from its next run."""

import json
import shutil
from contextlib import closing
from pathlib import Path

import pytest

from atlas.store import open_items, routines
from atlas.store.db import MIGRATIONS, migrate, open_database

OWNERS = "202610241200_open_item_owners.sql"
# The check's instruction as items saved before owners were named carry it.
OLD_CHECK = (
    "Follow up Open item mine until it's done or over: The code change ships. Read its sources "
    "for the current state first, then the item (UpdateOpenItems get) for its stage, next step and "
    "history. If the item is no longer open, or its monitoring is paused or stopped, finish "
    "without doing anything. If it's done, over or no longer applies, resolve the item and end "
    "this follow-up. If it's still going on, do what you can now and keep or move the next "
    "check. Show useful progress with PublishResultCard; ask with ask_user only for something "
    "that blocks the outcome; when nothing changed, finish quietly."
)


@pytest.mark.no_database
def test_an_item_waiting_on_me_becomes_the_user_s_and_its_check_acts_by_owner(
    tmp_path: Path,
) -> None:
    before = tmp_path / "migrations"
    before.mkdir()
    for migration in MIGRATIONS.glob("*.sql"):
        if migration.name < OWNERS:
            shutil.copy(migration, before)
    with closing(open_database()) as database:
        migrate(database, before)
        for identifier, owner in (("mine", "me"), ("theirs", "them"), ("nobody", "none")):
            database.execute(
                "INSERT INTO open_items(id,goal_key,text,done_when,next,waiting_on,check_at,"
                "created_at,updated_at) VALUES(?,?,'t','d','n',?,1,1,1)",
                (identifier, identifier, owner),
            )
        database.execute(
            "INSERT INTO open_item_history(item_id,revision,at,evidence,snapshot_json) "
            "VALUES('mine',1,1,'e',?)",
            (json.dumps({"id": "mine", "waiting_on": "me"}),),
        )
        database.execute(
            "INSERT INTO routines(id,name,instruction,timezone,created_at) "
            "VALUES('check','Follow unfinished outcome',?,'UTC',1)",
            (OLD_CHECK,),
        )
        database.execute(
            "INSERT INTO open_item_checks(item_id,routine_id,item_revision)"
            " VALUES('mine','check',1)"
        )
        database.commit()
        migrate(database)
        owners = {
            identifier: item.waiting_on
            for identifier in ("mine", "theirs", "nobody")
            if (item := open_items.get(database, identifier)) is not None
        }
        assert owners == {"mine": "user", "theirs": "them", "nobody": "none"}
        [(snapshot,)] = database.execute(
            "SELECT snapshot_json FROM open_item_history WHERE item_id='mine'"
        ).fetchall()
        assert json.loads(snapshot)["waiting_on"] == "user"
        check = routines.find(database, "check")
        assert check is not None
        assert "do what you can now" not in check.instruction
        assert "act on whose job it is (waiting_on)" in check.instruction
        assert "never do it yourself, plan it for them" in check.instruction


def test_a_rewritten_check_says_what_a_newly_saved_one_says() -> None:
    from atlas.proactive import event_messages

    # The newest rewrite of saved checks' words is what a check is told now.
    migration = (MIGRATIONS / "202611011700_checks_say_open_items_md.sql").read_text()
    migration = migration.replace("''", "'")
    source = Path(event_messages.__file__).read_text()
    said = " ".join("".join(part for part in source.split('"')[1::2]).split())
    start = migration.rindex("If it's still going on, act")
    rewritten = migration[start : migration.index("')", start)]
    assert rewritten in said
