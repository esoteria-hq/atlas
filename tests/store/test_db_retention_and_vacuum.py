"""Tests for SQLite WAL size bounds, incremental vacuum, bounded trace retention, and off-loop
DB upkeep."""

import asyncio
import sqlite3
import threading
import uuid
from contextlib import closing
from datetime import UTC, datetime, timedelta

import pytest

from atlas import paths
from atlas.api import finished_work_expiry
from atlas.connections.reach import Using
from atlas.integrations.providers import Providers
from atlas.proactive import trace_copy
from atlas.store import db, desktop_beats, finished_work, runs, traces
from atlas.store.db import JOURNAL_SIZE_LIMIT, connect, give_back_free_pages, open_database
from atlas.store.sessions import create_session
from tests.fakes.clock import MovableClock
from tests.waits import HANG_GUARD

DAY = 86400.0
NOW = 1_800_000_000.0


@pytest.mark.no_database
def test_open_database_sets_wal_journal_size_limit() -> None:
    with closing(open_database()) as database:
        (limit,) = database.execute("PRAGMA journal_size_limit").fetchone()
        assert limit == JOURNAL_SIZE_LIMIT


def test_give_back_free_pages_skips_write_lock_when_no_pages_are_free() -> None:
    with closing(connect()) as reader, closing(connect()) as writer:
        # Hold an exclusive write lock on `writer`; if `give_back_free_pages` attempts
        # `PRAGMA incremental_vacuum` with 0 free pages, SQLite raises OperationalError.
        reader.execute("PRAGMA busy_timeout = 0")
        assert reader.execute("PRAGMA freelist_count").fetchone()[0] == 0
        writer.execute("BEGIN IMMEDIATE")
        try:
            assert give_back_free_pages(reader, pages=128) is False
        finally:
            writer.execute("ROLLBACK")


@pytest.mark.anyio
async def test_run_off_loop_uses_worker_thread_for_file_db_and_falls_back_for_memory() -> None:
    main_thread = threading.get_ident()
    with closing(connect()) as file_db:
        worker_thread = await db.run_off_loop(file_db, lambda _conn: threading.get_ident())
        assert worker_thread != main_thread

    with closing(sqlite3.connect(":memory:", isolation_level=None)) as mem_db:
        mem_thread = await db.run_off_loop(mem_db, lambda _conn: threading.get_ident())
        assert mem_thread == main_thread


def test_drop_job_calls_before_returns_count_and_drops_only_deleted_calls_texts() -> None:
    with closing(connect()) as database:
        old_at = NOW - 40 * DAY
        recent_at = NOW - 5 * DAY
        traces.begin(
            database,
            {"instructions": "old side prompt", "input": [{"role": "user", "content": "old side"}]},
            model="gpt-6-luna",
            now=old_at,
        )
        traces.begin(
            database,
            {
                "instructions": "recent side prompt",
                "input": [{"role": "user", "content": "recent side"}],
            },
            model="gpt-6-luna",
            now=recent_at,
        )
        # Plant an unrelated orphaned trace_text to verify targeted deletion doesn't full-scan.
        database.execute("INSERT INTO trace_texts (fingerprint, text) VALUES ('orphan-fp', 'keep')")
        before_changes = database.total_changes

        assert traces.drop_job_calls_before(database, NOW - 100 * DAY) == 0
        assert database.total_changes == before_changes

        deleted = traces.drop_job_calls_before(database, NOW - finished_work.KEEP_DAYS * DAY)
        assert deleted == 1
        remaining = {text for (text,) in database.execute("SELECT text FROM trace_texts")}
        assert "old side prompt" not in remaining
        assert "recent side prompt" in remaining
        assert "keep" in remaining


def test_drop_unused_texts_batch_respects_limit_and_keeps_referenced_texts() -> None:
    with closing(connect()) as database:
        create_session(database, "s1", source="chat", model="gpt-6-luna", now=NOW)
        run = runs.begin(
            database,
            session_id="s1",
            task_id=None,
            trigger="chat",
            toolset="chat",
            surface="chat",
            prompt_version=None,
            model="gpt-6-luna",
            now=NOW,
        )
        token = runs.current.set(run)
        try:
            traces.begin(
                None,
                {"instructions": "live prompt", "input": []},
                model="gpt-6-luna",
                now=NOW,
            )
        finally:
            runs.current.reset(token)

        for idx in range(5):
            database.execute(
                "INSERT INTO trace_texts (fingerprint, text) VALUES (?, ?)",
                (f"orphan-{idx}", f"orphan text {idx}"),
            )

        first = traces.drop_unused_texts_batch(database, limit=2)
        second = traces.drop_unused_texts_batch(database, limit=10)
        assert (first, second) == (2, 3)
        remaining = [text for (text,) in database.execute("SELECT text FROM trace_texts")]
        assert remaining == ["live prompt"]


def test_drop_sessionless_beats_before_returns_count_and_skips_empty_write() -> None:
    with closing(connect()) as database:
        desktop_beats.keep(
            database,
            [
                desktop_beats.Beat("open", NOW - 40 * DAY, None, "old"),
                desktop_beats.Beat("open", NOW - 5 * DAY, None, "recent"),
            ],
        )
        before_changes = database.total_changes
        assert desktop_beats.drop_sessionless_before(database, NOW - 100 * DAY) == 0
        assert database.total_changes == before_changes

        cutoff = NOW - finished_work.KEEP_DAYS * DAY
        assert desktop_beats.drop_sessionless_before(database, cutoff) == 1
        assert [beat.detail for beat in desktop_beats.since(database, 0.0)] == ["recent"]


@pytest.mark.anyio
async def test_trace_copy_prunes_30_day_job_calls_throttled_and_off_loop_without_langfuse(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    paths.config_file().write_text("profile: dana\n")
    clock = MovableClock(datetime.fromtimestamp(NOW, UTC))
    with closing(connect()) as database:
        old_at = NOW - (finished_work.KEEP_DAYS + 5) * DAY
        for idx in range(40):
            traces.begin(
                database,
                {"instructions": f"big-side-{idx}-" + ("x" * 2000), "input": []},
                model="gpt-6-luna",
                now=old_at,
            )
        assert database.execute("SELECT count(*) FROM trace_calls").fetchone()[0] == 40

        prune_calls: list[int] = []
        real_drop = traces.drop_job_calls_before

        def tracked_drop(conn: sqlite3.Connection, before: float) -> int:
            prune_calls.append(threading.get_ident())
            return real_drop(conn, before)

        monkeypatch.setattr(traces, "drop_job_calls_before", tracked_drop)

        main_thread = threading.get_ident()
        copier = trace_copy.copier()
        using = Using(database, Providers(), clock)
        await copier(using)
        assert database.execute("SELECT count(*) FROM trace_calls").fetchone()[0] == 0
        assert database.execute("PRAGMA freelist_count").fetchone()[0] == 0
        assert len(prune_calls) == 1
        assert prune_calls[0] != main_thread

        clock.now = clock.now + timedelta(seconds=5)
        await copier(using)
        assert len(prune_calls) == 1

        clock.now = clock.now + timedelta(hours=1)
        await copier(using)
        assert len(prune_calls) == 2


@pytest.mark.anyio
async def test_finished_work_expiry_reclaims_free_pages_even_without_due_work_and_off_loop(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    with closing(connect()) as database:
        # Simulate pages freed by user deletion or glance pruning outside finished_work_expiry.
        database.execute("CREATE TABLE scratch_bloat (payload TEXT)")
        database.executemany("INSERT INTO scratch_bloat VALUES (?)", [("z" * 4000,)] * 400)
        database.execute("DELETE FROM scratch_bloat")
        assert database.execute("PRAGMA freelist_count").fetchone()[0] > 300

        entered, release = threading.Event(), threading.Event()
        real_give_back = finished_work_expiry.give_back_free_pages
        threads_seen: list[int] = []

        def slow_give_back(conn: sqlite3.Connection, *, pages: int) -> bool:
            tid = threading.get_ident()
            threads_seen.append(tid)
            if not entered.is_set():
                entered.set()
                if tid != main_thread:
                    release.wait(HANG_GUARD)
            return real_give_back(conn, pages=pages)

        monkeypatch.setattr(finished_work_expiry, "give_back_free_pages", slow_give_back)

        main_thread = threading.get_ident()
        reclaim_task = asyncio.create_task(finished_work_expiry.reclaim_free_space(database))
        assert await asyncio.to_thread(entered.wait, HANG_GUARD)
        loop_turn = asyncio.Event()
        asyncio.get_running_loop().call_soon(loop_turn.set)
        await asyncio.wait_for(loop_turn.wait(), HANG_GUARD)
        release.set()
        await reclaim_task

        assert loop_turn.is_set()
        assert threads_seen and all(tid != main_thread for tid in threads_seen)
        assert database.execute("PRAGMA freelist_count").fetchone()[0] == 0


@pytest.mark.anyio
async def test_finished_work_expiry_offloads_starts_due_and_forget_starts(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    with closing(connect()) as database:
        at = NOW - (finished_work.START_KEEP_DAYS + 2) * DAY
        session_id = uuid.uuid4().hex
        create_session(database, session_id, source="event", model="gpt-6-luna", now=at)
        run = runs.begin(
            database,
            session_id=session_id,
            task_id=None,
            trigger="event",
            toolset="wake_up",
            surface=None,
            prompt_version=None,
            model="gpt-6-luna",
            now=at,
            start=runs.Start(None, [], {"USER.md": "notes"}, {"messages": []}),
        )
        runs.end(database, run.id, ending="answered", detail=None, usage=runs.Usage(), now=at)

        main_thread = threading.get_ident()
        threads: list[int] = []
        real_starts_due = finished_work.starts_due

        def tracked_starts_due(conn: sqlite3.Connection, *, now: float, limit: int) -> list[str]:
            threads.append(threading.get_ident())
            return real_starts_due(conn, now=now, limit=limit)

        monkeypatch.setattr(finished_work, "starts_due", tracked_starts_due)

        forgot = await finished_work_expiry.forget_starts(database, now=NOW)
        assert forgot == 1
        assert threads == [threads[0]] and threads[0] != main_thread
        assert runs.start_of(database, run.id) is None
