"""After the upgrade, Atlas's own work a provider outage paused waits the outage out like work
paused from now on, due at once, while a chat stays with its user; and a card an Open item's
check made before checks were named for their items takes its item's words for its heading
(live 2026-11-07: eleven cards stayed paused after DeepSeek came back, nine of them headed
"Follow unfinished outcome")."""

import shutil
from contextlib import closing
from pathlib import Path

import pytest

from atlas.proactive.event_messages import check_name
from atlas.store import open_items, task_progress, tasks
from atlas.store.db import MIGRATIONS, migrate, open_database
from tests.store.test_notifications import card_work

UPGRADE = "202611071500_provider_paused_work_waits_it_out.sql"
NAMED = "202611071510_checks_named_for_their_items.sql"
GENERIC = "Follow unfinished outcome"


def _before(tmp_path: Path, upgrade: str) -> Path:
    before = tmp_path / "before"
    before.mkdir()
    for migration in MIGRATIONS.glob("*.sql"):
        if migration.name < upgrade:
            shutil.copy(migration, before)
    return before


@pytest.mark.no_database
def test_own_work_an_outage_paused_is_due_again_and_a_chat_stays_paused(tmp_path: Path) -> None:
    with closing(open_database()) as database:
        migrate(database, _before(tmp_path, UPGRADE))
        own, chat, stopped = (
            card_work(database),
            card_work(database, card=False),
            card_work(database),
        )
        # As the release before left work whose tries ran out: waiting on the user.
        for task in (own, chat, stopped):
            database.execute(
                "UPDATE tasks SET status='waiting',wait_reason='provider-exhausted',owner=NULL "
                "WHERE id=?",
                (task.id,),
            )
        database.execute("UPDATE tasks SET stop_requested=1 WHERE id=?", (stopped.id,))
        migrate(database)

        task_progress.wake(database, now=2)
        found = [tasks.find(database, task.id) for task in (own, chat, stopped)]

    assert [(task.status, task.wait_reason) if task else None for task in found] == [
        ("ready", None),
        ("waiting", "provider-exhausted"),
        ("waiting", "provider-exhausted"),
    ]


@pytest.mark.no_database
def test_a_check_card_headed_follow_unfinished_outcome_takes_its_items_words(
    tmp_path: Path,
) -> None:
    long = (
        "Finish Esoteria Developer ID signing and notarization for the Atlas Mac app before the"
        " pilot starts."
    )
    with closing(open_database()) as database:
        migrate(database, _before(tmp_path, NAMED))
        cards = {}
        for name, words in {"short": "Review PR #94 for Sasha.", "long": long}.items():
            task = card_work(database)
            # As the release before kept an item: its words, and what's left to do.
            database.execute(
                "INSERT INTO open_items(id,goal_key,text,done_when,next,waiting_on,created_at,"
                "updated_at) VALUES(?,?,?,'Done','Check','user',1,1)",
                (f"item-{name}", f"goal-{name}", words),
            )
            database.execute(
                "UPDATE execution_cards SET title=?,open_item_id=? WHERE task_id=?",
                (GENERIC, f"item-{name}", task.id),
            )
            cards[name] = task.id
        named = card_work(database)
        database.execute("UPDATE execution_cards SET title=? WHERE task_id=?", (GENERIC, named.id))
        migrate(database)
        titles = dict(database.execute("SELECT task_id, title FROM execution_cards").fetchall())

    # Word for word as a check made now is named (`event_messages.check_name`).
    assert titles[cards["short"]] == "Review PR #94 for Sasha"
    assert titles[cards["long"]] == check_name(_item(long).text)
    assert titles[cards["long"]].endswith("for the Atlas Mac app…")
    # A card with no item to name it by keeps its heading.
    assert titles[named.id] == GENERIC


def _item(words: str) -> open_items.Item:
    return open_items.Item(
        "item",
        "goal",
        words,
        "Done",
        "Check",
        "user",
        None,
        "[]",
        "open",
        "active",
        "",
        1,
        1,
        1,
        None,
        "[]",
    )
