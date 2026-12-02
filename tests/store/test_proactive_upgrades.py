"""Upgrading a profile keeps its pending outcomes and their links while goals become reusable."""

import shutil
import sqlite3
from contextlib import closing
from pathlib import Path

import pytest

from atlas.store import db
from tests.store.legacy_cards import create_legacy_card

RECURRING_GOALS = "202610150510_open_item_goals_recur.sql"


def before(tmp_path: Path, migration: str) -> Path:
    folder = tmp_path / "before"
    folder.mkdir()
    for path in db.MIGRATIONS.glob("*.sql"):
        if path.name < migration:
            shutil.copy(path, folder / path.name)
    shutil.copy(db.MIGRATIONS / "batches.json", folder / "batches.json")
    return folder


def outcome(connection: sqlite3.Connection, identifier: str, goal: str, status: str) -> None:
    connection.execute(
        "INSERT INTO open_items(id,goal_key,text,done_when,next,waiting_on,check_at,status,"
        "created_at,updated_at,sources_json) VALUES(?,?,?,?,?,?,?,?,?,?,?)",
        (
            identifier,
            goal,
            "Invoice sent; payment remains.",
            "Payment verified.",
            "Check payment.",
            "them",
            1791648000 if status == "open" else None,
            status,
            1791558000,
            1791558000,
            '[{"source":"mail.thread","connection_id":"acme","resource":"thread"}]',
        ),
    )
    connection.execute(
        "INSERT INTO open_item_history VALUES(?,1,1791558000,'Tracked.','{}',NULL)", (identifier,)
    )


@pytest.mark.no_database
def test_upgrade_keeps_outcomes_history_and_checks_and_reuses_only_closed_goals(
    tmp_path: Path,
) -> None:
    with closing(db.open_database()) as connection:
        db.migrate(connection, before(tmp_path, RECURRING_GOALS))
        outcome(connection, "september", "acme-invoice", "fulfilled")
        outcome(connection, "pilot", "acme-pilot", "open")
        connection.execute(
            "INSERT INTO routines(id,name,instruction,schedule,timezone,enabled,next_at,"
            "created_at) VALUES('check','Follow unfinished outcome','Check.',NULL,'UTC',1,"
            "1791648000,1791558000)"
        )
        connection.execute(
            "INSERT INTO open_item_checks(item_id,routine_id,item_revision)"
            " VALUES('pilot','check',1)"
        )
        connection.commit()
        kept = connection.execute("SELECT * FROM open_items ORDER BY id").fetchall()
        db.migrate(connection)
        # Later releases add columns (OPEN_ITEMS.md's deadline and check reason); the old ones keep.
        after = connection.execute("SELECT * FROM open_items ORDER BY id").fetchall()
        assert [row[: len(kept[0])] for row in after] == kept
        assert connection.execute("PRAGMA foreign_key_check").fetchall() == []
        assert connection.execute("SELECT count(*) FROM open_item_history").fetchone() == (2,)
        assert connection.execute("SELECT item_id FROM open_item_checks").fetchone() == ("pilot",)
        outcome(connection, "october", "acme-invoice", "open")
        with pytest.raises(sqlite3.IntegrityError):
            outcome(connection, "november", "acme-invoice", "open")


def written_up_meeting(connection: sqlite3.Connection) -> None:
    connection.execute(
        "INSERT INTO sessions(id,source,model,started_at,last_activity_at) "
        "VALUES('brief-session','job','model',1,1)"
    )
    connection.execute(
        "INSERT INTO tasks(id,session_id,message_id,instruction,trigger,toolset,status,"
        "created_at,updated_at) VALUES('brief-task','brief-session',1,'Write up.','job',"
        "'brief','completed',1,1)"
    )
    connection.execute("INSERT INTO meetings(id,snapshot) VALUES('renewal','{}')")
    connection.execute(
        "INSERT INTO briefs(id,kind,occurrence,meeting_id,for_date,title,created_at,task_id,"
        "skill_id,skill_version,body) VALUES('write-up','post','post:renewal','renewal',"
        "'2026-10-09','Renewal','1791558000','brief-task','post','1','## Outcome')"
    )
    connection.execute(
        "INSERT INTO write_up_parts(write_up_id,state,created_at) VALUES('write-up','ready',1)"
    )


@pytest.mark.no_database
def test_upgrade_counts_existing_write_ups_as_observed(tmp_path: Path) -> None:
    # Promises are followed from the Rolodex's pages now (store.promise_observations), so the
    # promises this upgrade counted as observed are no longer followed at all.
    with closing(db.open_database()) as connection:
        db.migrate(connection, before(tmp_path, "202610150520_promises_observed_before_upgrade"))
        written_up_meeting(connection)
        connection.commit()
        assert connection.execute("SELECT count(*) FROM proactive_observations").fetchone() == (0,)
        db.migrate(connection)
        assert connection.execute(
            "SELECT admitted FROM proactive_observations WHERE source='atlas.meeting' "
            "AND resource='renewal' AND version='write-up'"
        ).fetchone() == (1,)


@pytest.mark.no_database
@pytest.mark.parametrize("same_resource", [False, True])
def test_upgrade_fences_changed_sources_on_pending_owner_followups(
    tmp_path: Path, same_resource: bool
) -> None:
    from atlas.authority import AuthorityChanged
    from atlas.store import review_sources
    from atlas.store.approvals import create_card

    with closing(db.open_database()) as connection:
        db.migrate(connection, before(tmp_path, "202610151130_review_source_changes.sql"))
        connection.execute(
            "INSERT INTO sessions(id,source,model,started_at,last_activity_at) "
            "VALUES('event-session','job','model',1,1)"
        )
        for task, parent in (
            ("owner", None),
            ("selected", None),
            ("discussion", None),
            ("helper", "discussion"),
        ):
            connection.execute(
                "INSERT INTO tasks(id,session_id,message_id,instruction,trigger,toolset,"
                "status,parent_id,created_at,updated_at) VALUES(?, 'event-session',1,"
                "'Review the issue.','job','proactive','completed',?,1,1)",
                (task, parent),
            )
        connection.execute(
            "INSERT INTO execution_cards(task_id,title,scheduled_at,origin_kind,origin_id) "
            "VALUES('owner','Pilot',1,'event','original')"
        )
        connection.executemany(
            "INSERT INTO execution_followups VALUES(?,?)",
            [("selected", "owner"), ("discussion", "owner")],
        )
        for identifier, resource, task in (
            ("original", "issue", "selected"),
            ("later", "issue" if same_resource else "other", None),
        ):
            connection.execute(
                "INSERT INTO proactive_observations(id,source,connection_id,resource,version,"
                "occurred_at,received_at,context_json,task_id) VALUES(?,'linear.issue',"
                "'account',?,?,1,1,'{}',?)",
                (identifier, resource, identifier, task),
            )
        card = create_legacy_card(
            connection,
            session_id="event-session",
            tool_call_id="comment",
            connection_id=None,
            account="Linear",
            kind="tool.action",
            payload={},
            summary="Confirm Friday",
            now=1,
        )
        connection.execute("INSERT INTO action_reviews VALUES(?, 'helper','[]')", (card.id,))
        connection.commit()
        db.migrate(connection)
        guards = connection.execute(
            "SELECT source,connection_id,resource,invalidated FROM review_source_guards"
        ).fetchall()
        assert guards == [("linear.issue", "account", "issue", int(same_resource))]
        if same_resource:
            with pytest.raises(AuthorityChanged):
                review_sources.check(connection, card.id)
        else:
            review_sources.check(connection, card.id)
        connection.execute("DELETE FROM proactive_observations")
        late = create_card(
            connection,
            session_id="event-session",
            tool_call_id="after-pruning",
            connection_id=None,
            account="Linear",
            kind="tool.action",
            payload={},
            summary="Confirm Friday",
            now=2,
        )
        review_sources.bind(connection, late.id, "helper")
        if same_resource:
            with pytest.raises(AuthorityChanged):
                review_sources.check(connection, late.id)
        else:
            review_sources.check(connection, late.id)
        assert db.migrate(connection) == []


@pytest.mark.no_database
@pytest.mark.parametrize("origin", ["event", "event-routine", "routine", "brief", "chat"])
def test_upgrade_refuses_event_reviews_whose_origin_was_already_pruned(
    tmp_path: Path, origin: str
) -> None:
    from atlas.authority import AuthorityChanged
    from atlas.store import action_reviews, review_sources, tasks
    from atlas.store.approvals import create_card

    with closing(db.open_database()) as connection:
        db.migrate(connection, before(tmp_path, "202610151130_review_source_changes.sql"))
        connection.execute(
            "INSERT INTO sessions(id,source,model,started_at,last_activity_at) "
            "VALUES('session','job','model',1,1)"
        )
        connection.execute(
            "INSERT INTO tasks(id,session_id,message_id,instruction,trigger,toolset,"
            "status,created_at,updated_at) VALUES('owner','session',1,'Review the issue.',"
            "?,'proactive','completed',1,1)",
            ("event" if origin in {"event-routine", "brief"} else "job",),
        )
        if origin != "chat":
            connection.execute(
                "INSERT INTO execution_cards(task_id,title,scheduled_at,origin_kind,origin_id) "
                "VALUES('owner','Pilot',1,?,'expired-receipt')",
                ("routine" if origin in {"event-routine", "brief"} else origin,),
            )
        if origin in {"event-routine", "brief"}:
            connection.execute(
                "INSERT INTO routines(id,name,instruction,schedule,timezone,enabled,next_at,"
                "created_at) VALUES('routine','Pilot','Review.',NULL,'UTC',1,NULL,1)"
            )
            connection.execute(
                "INSERT INTO routine_runs VALUES('routine','owner',1,?,NULL)",
                ("observation:expired" if origin == "event-routine" else "morning:2026-10-01",),
            )
        card = create_legacy_card(
            connection,
            session_id="session",
            tool_call_id="before-upgrade",
            connection_id=None,
            account="Linear",
            kind="tool.action",
            payload={},
            summary="Confirm Friday",
            now=1,
        )
        connection.execute("INSERT INTO action_reviews VALUES(?,'owner','[]')", (card.id,))
        connection.commit()
        db.migrate(connection)
        late = create_card(
            connection,
            session_id="session",
            tool_call_id="after-upgrade",
            connection_id=None,
            account="Linear",
            kind="tool.action",
            payload={},
            summary="Confirm Friday",
            now=2,
        )
        task = tasks.find(connection, "owner")
        assert task is not None
        action_reviews.bind(connection, late.id, task)
        for review in (card, late):
            if origin.startswith("event"):
                with pytest.raises(AuthorityChanged, match="source.*request|request.*source"):
                    review_sources.check(connection, review.id)
            else:
                review_sources.check(connection, review.id)
