"""A Continue the user pressed on a login card before Atlas kept when (`login_cards.continued_at`)
still tells its sign-in work they are there, from the direction it gave the work."""

import sqlite3
from contextlib import closing

from atlas.memory.store import MemoryStore
from atlas.store import db, login_cards, sessions, task_directions, tasks
from atlas.tools.registry import ToolContext
from atlas.tools.tool_context import RunContext
from atlas.tools.users_chat import user_is_there

MIGRATION = db.MIGRATIONS / "202612071201_login_cards_tag_the_users_continue.sql"
NOW = 1_800_000_000.0
PRESSED = "The user pressed Continue on the login card and is there to sign in."


def _card(database: sqlite3.Connection, name: str) -> str:
    sessions.create_session(database, name, source="event", model="", now=NOW)
    said = sessions.add_message(database, name, sessions.Message("user", "Read Acme"), now=NOW)
    run = tasks.begin(
        database,
        session_id=name,
        message_id=said,
        instruction="Read Acme",
        trigger="routine",
        toolset="routine",
        owner="test",
        now=NOW,
    )
    return login_cards.leave(database, run, f"https://{name}.example/login", now=NOW).task_id


def _there(database: sqlite3.Connection, card_id: str) -> bool:
    work = tasks.find(database, card_id)
    assert work is not None
    return user_is_there(
        ToolContext(
            work.session_id,
            MemoryStore(),
            database,
            run_state=RunContext(trigger="event", task=work),
        )
    )


def _after_tagging(times: int) -> dict[str, tuple[float | None, bool]]:
    with closing(db.connect()) as database:
        cards = {name: _card(database, f"{name}-{times}") for name in ("pressed", "untouched")}
        for at in (NOW + 60, NOW + 120):
            task_directions.add_authority(database, cards["pressed"], PRESSED, now=at)
        database.execute("UPDATE login_cards SET continued_at=NULL")
        database.commit()
        for _ in range(times):
            database.executescript(MIGRATION.read_text())
        return {
            name: (
                database.execute(
                    "SELECT continued_at FROM login_cards WHERE task_id=?", (card_id,)
                ).fetchone()[0],
                _there(database, card_id),
            )
            for name, card_id in cards.items()
        }


def test_a_card_continued_before_the_upgrade_has_the_user_at_its_sign_in() -> None:
    assert _after_tagging(1) == {"pressed": (NOW + 120, True), "untouched": (None, False)}


def test_tagging_twice_ends_as_tagging_once() -> None:
    assert _after_tagging(2) == _after_tagging(1)
