"""Outbox receipts retain identity across deletion races and upgrades preserve their contents."""

import sqlite3
from contextlib import closing

import pytest

from atlas.store import trace_outbox
from atlas.store.db import MIGRATIONS, connect


@pytest.mark.parametrize("completion", ["sent", "failed"])
def test_a_stale_export_completion_cannot_erase_or_delay_a_new_deletion(completion: str) -> None:
    with closing(connect()) as database:
        trace_outbox.queue_run(database, "export-source", now=10)
        [export] = trace_outbox.due(database, now=10, limit=1)
        trace_outbox.queue_deletion(database, ["export-source"], now=11)

        if completion == "sent":
            trace_outbox.sent(database, export)
        else:
            trace_outbox.failed(database, export, "Lost export reply", now=11)

        [deletion] = trace_outbox.due(database, now=11, limit=1)
        assert deletion.what == "delete"
        assert deletion.id != export.id
        assert deletion.attempts == 0
        assert deletion.trace_ids == ["export-source"]


@pytest.mark.no_database
def test_the_outbox_identity_upgrade_preserves_rows_indexes_and_foreign_keys() -> None:
    with closing(sqlite3.connect(":memory:")) as database:
        database.execute("PRAGMA foreign_keys=ON")
        database.executescript((MIGRATIONS / "202610171500_trace_outbox.sql").read_text())
        database.execute(
            "INSERT INTO trace_outbox (id, what, run_id, trace_ids, mark, queued_at, next_at,"
            " attempts, last_error) VALUES (7, 'score', 'source', '[\"trace\"]', 'thumbs',"
            " 10, 20, 3, 'retry')"
        )
        before = database.execute("SELECT * FROM trace_outbox").fetchall()
        database.executescript(
            (MIGRATIONS / "202610172230_keep_trace_outbox_identities.sql").read_text()
        )
        assert database.execute("SELECT * FROM trace_outbox").fetchall() == before
        assert database.execute("PRAGMA foreign_key_check").fetchall() == []
        indexes = {row[1] for row in database.execute("PRAGMA index_list(trace_outbox)")}
        assert indexes == {
            "trace_outbox_once_per_run",
            "trace_outbox_once_per_job_run",
            "trace_outbox_due",
        }
        database.execute("DELETE FROM trace_outbox")
        database.execute(
            "INSERT INTO trace_outbox (what, queued_at, next_at) VALUES ('delete', 30, 0)"
        )
        assert database.execute("SELECT id FROM trace_outbox").fetchone()[0] > 7


def test_retry_errors_are_scrubbed_before_they_are_persisted(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    secret = "private-langfuse-retry-key"
    monkeypatch.setenv("REVIEW_LANGFUSE_SECRET_KEY", secret)
    with closing(connect()) as database:
        trace_outbox.queue_run(database, "source", now=10)
        [waiting] = trace_outbox.due(database, now=10, limit=1)
        trace_outbox.failed(
            database, waiting, f"Provider echoed {secret}, password=hunter123", now=11
        )
        (error,) = database.execute("SELECT last_error FROM trace_outbox").fetchone()
    assert secret not in error
    assert "hunter123" not in error
    assert "[REDACTED]" in error


@pytest.mark.no_database
def test_the_side_call_upgrade_keeps_rows_indexes_and_never_reuses_an_id() -> None:
    with closing(sqlite3.connect(":memory:")) as database:
        database.execute(
            "CREATE TABLE trace_calls (id TEXT PRIMARY KEY, run_id TEXT, job_run_id INTEGER,"
            " started_at REAL)"
        )
        database.execute(
            "CREATE TABLE trace_tool_calls (run_id TEXT NOT NULL, call_id TEXT NOT NULL,"
            " PRIMARY KEY (run_id, call_id))"
        )
        for name in (
            "202610171500_trace_outbox.sql",
            "202610172230_keep_trace_outbox_identities.sql",
            "202610251200_trace_outbox_refused.sql",
        ):
            database.executescript((MIGRATIONS / name).read_text())
        for row_id in (7, 9):
            database.execute(
                "INSERT INTO trace_outbox (id, what, run_id, queued_at, next_at, refused_at)"
                " VALUES (?, 'run', ?, 10, 20, 30)",
                (row_id, f"run-{row_id}"),
            )
        # The newest was sent: its id must never come back.
        database.execute("DELETE FROM trace_outbox WHERE id = 9")
        before = database.execute("SELECT * FROM trace_outbox").fetchall()

        database.executescript(
            (MIGRATIONS / "202611161300_side_calls_reach_langfuse.sql").read_text()
        )

        assert [row[:11] for row in database.execute("SELECT * FROM trace_outbox")] == before
        indexes = {row[1] for row in database.execute("PRAGMA index_list(trace_outbox)")}
        assert indexes == {
            "trace_outbox_once_per_run",
            "trace_outbox_once_per_job_run",
            "trace_outbox_once_per_coding_job",
            "trace_outbox_once_per_side_call",
            "trace_outbox_once_per_tool_call",
            "trace_outbox_due",
        }
        tool_columns = {row[1] for row in database.execute("PRAGMA table_info(trace_tool_calls)")}
        assert "copied_at" in tool_columns
        database.execute(
            "INSERT INTO trace_outbox (what, call_id, queued_at, next_at)"
            " VALUES ('side', 'call-1', 1, 1)"
        )
        assert database.execute("SELECT max(id) FROM trace_outbox").fetchone() == (10,)


@pytest.mark.no_database
def test_the_side_call_upgrade_copies_none_of_the_side_calls_made_before_it() -> None:
    with closing(sqlite3.connect(":memory:")) as database:
        database.execute(
            "CREATE TABLE trace_calls (id TEXT PRIMARY KEY, run_id TEXT, job_run_id INTEGER,"
            " started_at REAL)"
        )
        database.execute(
            "CREATE TABLE trace_tool_calls (run_id TEXT NOT NULL, call_id TEXT NOT NULL,"
            " PRIMARY KEY (run_id, call_id))"
        )
        for name in (
            "202610171500_trace_outbox.sql",
            "202610172230_keep_trace_outbox_identities.sql",
            "202610251200_trace_outbox_refused.sql",
        ):
            database.executescript((MIGRATIONS / name).read_text())
        database.executemany(
            "INSERT INTO trace_calls (id, run_id, job_run_id, started_at) VALUES (?, ?, ?, 10)",
            [("side", None, None), ("of-a-run", "run-1", None), ("of-a-job", None, 4)],
        )

        database.executescript(
            (MIGRATIONS / "202611161300_side_calls_reach_langfuse.sql").read_text()
        )

        copied = dict(database.execute("SELECT id, copied_at FROM trace_calls").fetchall())
        # Never to be copied: the side call made before the upgrade. A run's or a job's call goes
        # with its run or job, as before.
        assert copied == {"side": -1, "of-a-run": None, "of-a-job": None}
