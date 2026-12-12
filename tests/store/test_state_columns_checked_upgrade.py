"""A profile holding every state those columns were ever written in upgrades to the CHECKs that
close them, every row kept as it was."""

import sqlite3
from contextlib import closing

import pytest

from atlas.store.db import migrate, open_database

UPGRADE = "202611101500_state_columns_are_checked.sql"

SECRET_REQUEST_STATES = ("waiting", "saved", "declined", "ended")
FINANCIAL_CARD_STATES = (
    "pending",
    "retry",
    "researching",
    "assessed",
    "ignored",
    "stopped",
    "blocked",
)
COMPACTION_OUTCOMES = (
    "started",
    "failed",
    "summarized",
    "applied",
    "stale",
    "rejected",
    "pruned",
    "tidied",
)
DEMONSTRATION_STATES = (
    "recording",
    "captured",
    "learning",
    "cancelled",
    "failed",
    "generating",
    "draft",
    "saving",
    "saved",
)

TABLES = ("secret_requests", "financial_cards", "compaction_attempts", "demonstrations")


@pytest.mark.no_database
@pytest.mark.parametrize(
    ("table", "write"),
    [
        ("secret_requests", "UPDATE secret_requests SET state='lost'"),
        ("financial_cards", "UPDATE financial_cards SET state='lost'"),
        ("compaction_attempts", "UPDATE compaction_attempts SET outcome='lost'"),
        ("demonstrations", "UPDATE demonstrations SET state='lost'"),
    ],
)
def test_a_state_no_release_wrote_is_refused(table: str, write: str) -> None:
    with closing(open_database()) as database:
        migrate(database)
        _hold_every_state(database)
        with pytest.raises(sqlite3.IntegrityError, match="CHECK constraint failed"):
            database.execute(write)


def _hold_every_state(database: sqlite3.Connection) -> None:
    database.execute(
        "INSERT INTO sessions(id,source,model,started_at,last_activity_at)"
        " VALUES('s1','chat','model',1,1)"
    )
    for state in SECRET_REQUEST_STATES:
        database.execute(
            "INSERT INTO secret_requests (id,session_id,tool_call_id,task_id,name,label,"
            "description,state,asked_at,settled_at) VALUES (?,'s1',?,NULL,'KEY','Key','',?,1,?)",
            (f"secret-{state}", f"call-{state}", state, None if state == "waiting" else 2),
        )
    for state in FINANCIAL_CARD_STATES:
        database.execute(
            "INSERT INTO financial_cards (card_key,kind,card_id,seed,state,attempts)"
            " VALUES (?,'execution',?,'{}',?,1)",
            (f"execution:{state}", f"task-{state}", state),
        )
    for outcome in COMPACTION_OUTCOMES:
        database.execute(
            "INSERT INTO compaction_attempts (boundary,session_id,task_id,attempts,outcome,model,"
            "before_tokens,updated_at,trigger) VALUES (?,'s1',NULL,1,?,'model',1000,1,'manual')",
            (f"boundary-{outcome}", outcome),
        )
    for state in DEMONSTRATION_STATES:
        database.execute(
            "INSERT INTO demonstrations (id,session_id,task_id,epoch,goal,state,started_at,"
            "deadline,cleanup_pending) VALUES (?,'s1','t1',1,'Log a call',?,1,601,1)",
            (f"demo-{state}", state),
        )
    database.commit()
