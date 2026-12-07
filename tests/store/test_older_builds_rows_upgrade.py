"""Rows saved by builds before 0.1.10, the first public release, read after the upgrade as they
read before it, and running the upgrade again changes nothing."""

import json
import shutil
import sqlite3
import uuid
from collections.abc import Iterator
from contextlib import closing
from pathlib import Path

import pytest

from atlas.bearer import token_digest
from atlas.store import approvals, atlas_mailboxes, coding_job_tokens, coding_jobs, sessions, tasks
from atlas.store.card_outcomes import Outcome, SavedToDrafts, card_outcome
from atlas.store.db import MIGRATIONS, migrate, open_database
from tests.store.legacy_cards import create_legacy_card

UPGRADES = (
    "202612061700_approvals_keep_what_older_builds_left_out.sql",
    "202612061701_mailbox_orders_keep_their_quotes_lines.sql",
    "202612061702_coding_job_tokens_all_lapse.sql",
    "202612061703_coding_jobs_name_the_task_they_run_as.sql",
)
TABLES = ("approvals", "atlas_mailbox_orders", "coding_job_tokens", "coding_jobs")
LINES = [{"step": "mailboxes", "price_each": 500, "supplier_cost_each": 300, "periods": 1}]
NOW = 1_700_000_000.0


@pytest.fixture
def before_the_upgrade(tmp_path: Path) -> Iterator[sqlite3.Connection]:
    """A database as 0.1.10 left it: every migration but the upgrade."""
    folder = tmp_path / "before"
    folder.mkdir()
    for migration in MIGRATIONS.glob("*.sql"):
        if migration.name not in UPGRADES:
            shutil.copy(migration, folder)
    with closing(open_database()) as database:
        migrate(database, folder)
        yield database


def _rows(database: sqlite3.Connection) -> dict[str, list[tuple[object, ...]]]:
    return {
        table: database.execute(f"SELECT * FROM {table} ORDER BY rowid").fetchall()
        for table in TABLES
    }


def _card(database: sqlite3.Connection, kind: str, payload: dict[str, object]) -> str:
    sessions.create_session(database, f"chat-{kind}", source="chat", model="", now=NOW)
    return create_legacy_card(
        database,
        session_id=f"chat-{kind}",
        tool_call_id=f"call-{kind}",
        connection_id=None,
        account="Atlas",
        kind=kind,  # pyright: ignore[reportArgumentType] - the stored kind, as text
        payload=payload,
        summary="A card an older build made",
        now=NOW,
    ).id


def _task(database: sqlite3.Connection) -> tasks.Task:
    session = uuid.uuid4().hex
    sessions.create_session(database, session, source="chat", model="", now=NOW)
    message = sessions.add_message(database, session, sessions.Message("user", "Fix it"), now=NOW)
    return tasks.begin(
        database,
        session_id=session,
        message_id=message,
        instruction="Fix it",
        trigger="chat",
        toolset="chat",
        owner="atlas",
        now=NOW,
    )


@pytest.mark.no_database
def test_rows_older_builds_saved_read_the_same_after_the_upgrade_twice(
    before_the_upgrade: sqlite3.Connection,
) -> None:
    database = before_the_upgrade
    launch = _card(database, "instantly.send", {"action": "launch", "campaign_id": "c1"})
    saved = _card(database, "email.send", {"to": ["dana@example.com"]})
    database.execute(
        "UPDATE approvals SET status='dismissed', outcome=? WHERE id=?",
        (json.dumps({"saving_to_drafts": True, "saved_to_drafts": "draft-1"}), saved),
    )
    quote = _card(database, "sales.quote", {"lines": LINES})
    database.execute(
        "INSERT INTO atlas_mailbox_orders (id, quote_id, connection_id, domains, months, state,"
        " asked_at) VALUES ('order-1', ?, 'conn', '[\"acme.co\"]', 1, 'placed', ?)",
        (quote, NOW),
    )
    task = _task(database)
    database.execute(
        "INSERT INTO coding_jobs (job_id, task_id, agent, place, repo, title, give_up_at,"
        " started_at) VALUES ('job-1', ?, 'atlas', 'cloud', 'acme/site', 'Fix it', ?, ?)",
        (task.id, NOW + 3600, NOW),
    )
    database.execute(
        "INSERT INTO coding_job_tokens (token_sha256, job_id, task_id, created_at)"
        " VALUES (?, 'job-1', ?, ?)",
        (token_digest("older-token"), task.id, NOW),
    )

    migrate(database)
    upgraded = _rows(database)
    for upgrade in UPGRADES:
        database.executescript((MIGRATIONS / upgrade).read_text())

    assert _rows(database) == upgraded, "the upgrade run again changed a row"
    launched = approvals.find_card(database, launch)
    assert launched is not None
    assert launched.payload["as_proposed"] == {}
    drafted = approvals.find_card(database, saved)
    assert drafted is not None
    assert card_outcome(drafted) == Outcome("saved", SavedToDrafts("Gmail"))
    order = atlas_mailboxes.order_of(database, quote)
    assert order is not None
    assert order.lines == LINES
    [job] = coding_jobs.launched_in(database, task.session_id)
    assert job.runs_as == task.id
    assert coding_job_tokens.holder(database, "older-token", now=NOW + 899) is not None
    assert coding_job_tokens.holder(database, "older-token", now=NOW + 901) is None


@pytest.mark.no_database
def test_rows_0_1_10_saved_are_left_as_they_were(before_the_upgrade: sqlite3.Connection) -> None:
    database = before_the_upgrade
    _card(database, "instantly.send", {"action": "launch", "as_proposed": {"name": "Spring"}})
    saved = _card(database, "email.send", {"to": ["dana@example.com"]})
    database.execute(
        "UPDATE approvals SET status='dismissed', outcome=? WHERE id=?",
        (json.dumps({"saving_to_drafts": True, "mailbox": "Outlook"}), saved),
    )
    before = _rows(database)

    migrate(database)

    assert _rows(database) == before


@pytest.mark.no_database
def test_an_older_builds_card_atlas_has_heard_stays_heard_through_the_upgrade(
    before_the_upgrade: sqlite3.Connection,
) -> None:
    database = before_the_upgrade
    launch = _card(database, "instantly.send", {"action": "launch", "campaign_id": "c1"})
    saved = _card(database, "email.send", {"to": ["dana@example.com"]})
    database.execute(
        "UPDATE approvals SET status='dismissed', outcome=? WHERE id=?",
        (json.dumps({"saving_to_drafts": True, "saved_to_drafts": "draft-1"}), saved),
    )
    approvals.take_outcomes(database, "chat-email.send", now=NOW)
    proposed = approvals.find_card(database, launch)
    assert proposed is not None

    migrate(database)

    assert approvals.unheard(database, "chat-email.send") == []
    drafted = approvals.find_card(database, saved)
    assert drafted is not None
    assert card_outcome(drafted) == Outcome("saved", SavedToDrafts("Gmail"))
    launched = approvals.find_card(database, launch)
    assert launched is not None
    assert launched.content_revision == proposed.content_revision
