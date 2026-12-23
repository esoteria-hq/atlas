"""Tests proving background loops and /health do not stall the event loop on sync fs/SQLite I/O."""

import asyncio
import sqlite3
import threading
import time
from contextlib import closing
from datetime import UTC, datetime
from pathlib import Path
from typing import Any, cast

import pytest

from atlas import config, paths
from atlas.api import app_routes, page_changes, rolodex_overviews
from atlas.api.app import create_app
from atlas.api.background_loops import BackgroundLoops
from atlas.api.event_buffers import EventBuffers, Outbox
from atlas.api.rolodex_changes import RolodexFollowers
from atlas.api.rolodex_reading import RolodexReadings
from atlas.harness.agent import Agent
from atlas.store import briefs, rolodex_envelopes, rolodex_pages, rolodex_touches, rolodex_uploads
from atlas.store.connections import save_connection
from atlas.store.db import connect
from atlas.store.rolodex_envelopes import Item
from atlas.store.rolodex_pages import Change, write
from tests.api.rep_client import rep_client
from tests.fakes.clock import MovableClock
from tests.waits import HANG_GUARD


def test_health_caches_release_build_at_startup(monkeypatch: pytest.MonkeyPatch) -> None:
    reads = 0

    def counted_release_build() -> str | None:
        nonlocal reads
        reads += 1
        return "0123456789abcdef0123456789abcdef01234567"

    monkeypatch.setattr(app_routes, "release_build", counted_release_build)
    client = rep_client(create_app(run_briefs=False))
    first = client.get("/health")
    second = client.get("/health")
    third = client.get("/health")

    assert first.status_code == second.status_code == third.status_code == 200
    assert first.json()["build"] == "0123456789abcdef0123456789abcdef01234567"
    assert reads == 1


@pytest.mark.anyio
async def test_rolodex_followers_watch_polls_head_off_event_loop(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    main_thread = threading.get_ident()
    entered, release = threading.Event(), threading.Event()
    threads: list[int] = []

    def slow_head() -> str | None:
        tid = threading.get_ident()
        threads.append(tid)
        if len(threads) >= 2:
            entered.set()
            if tid != main_thread:
                release.wait(HANG_GUARD)
            return "commit-2"
        return "commit-1"

    monkeypatch.setattr(rolodex_pages, "head", slow_head)
    loops = BackgroundLoops()
    followers = RolodexFollowers(loops, check_every=0.01)
    outbox = Outbox(EventBuffers())
    try:
        followers.follow(outbox)
        assert await asyncio.to_thread(entered.wait, HANG_GUARD)
        loop_turn = asyncio.Event()
        asyncio.get_running_loop().call_soon(loop_turn.set)
        await asyncio.wait_for(loop_turn.wait(), HANG_GUARD)
        assert loop_turn.is_set()
    finally:
        release.set()
        await followers.aclose()

    assert len(threads) >= 2
    assert any(tid != main_thread for tid in threads[1:])


@pytest.mark.anyio
async def test_rolodex_overviews_follow_polls_head_off_event_loop(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    main_thread = threading.get_ident()
    entered, release = threading.Event(), threading.Event()
    threads: list[int] = []

    def slow_head() -> str | None:
        tid = threading.get_ident()
        threads.append(tid)
        entered.set()
        if tid != main_thread:
            release.wait(HANG_GUARD)
        return None

    monkeypatch.setattr(rolodex_pages, "head", slow_head)
    monkeypatch.setattr(rolodex_overviews, "LOOK_EVERY", 0.05)

    with closing(connect()) as database:
        writer = rolodex_overviews.Writer(
            model=cast(Any, None),
            database=database,
            clock=lambda: datetime(2026, 12, 1, tzinfo=UTC),
            written=lambda: None,
        )
        task = asyncio.create_task(rolodex_overviews.follow(writer))
        try:
            assert await asyncio.to_thread(entered.wait, HANG_GUARD)
            loop_turn = asyncio.Event()
            asyncio.get_running_loop().call_soon(loop_turn.set)
            await asyncio.wait_for(loop_turn.wait(), HANG_GUARD)
            assert loop_turn.is_set()
        finally:
            release.set()
            task.cancel()
            with pytest.raises(asyncio.CancelledError):
                await task

    assert threads and all(tid != main_thread for tid in threads)


def test_rolodex_uploads_waiting_does_not_create_folder_or_rescan_unchanged_dir(
    isolated_home: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    uploads_dir = paths.rolodex_uploads_dir()
    assert not uploads_dir.exists()

    assert rolodex_uploads.waiting() == []
    assert not uploads_dir.exists()

    rolodex_uploads.save(
        "contacts.csv",
        "name,email\nPriya,priya@acme.com\n",
        kind="csv",
        continues=False,
        now=100.0,
    )
    assert len(rolodex_uploads.waiting()) == 1

    # Once cached by folder mtime, reading again does not re-open the JSON file.
    real_read_text = Path.read_text
    json_reads = 0

    def tracked_read_text(self: Path, *args: Any, **kwargs: Any) -> str:
        nonlocal json_reads
        if self.parent == uploads_dir and self.suffix == ".json":
            json_reads += 1
        return real_read_text(self, *args, **kwargs)

    monkeypatch.setattr(Path, "read_text", tracked_read_text)
    assert len(rolodex_uploads.waiting()) == 1
    assert json_reads == 0


def test_page_changes_settle_and_served_connections_do_not_block_event_loop(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    settle_threads: list[int] = []
    conn_threads: list[int] = []
    loop_thread: list[int] = [0]
    settle_entered = threading.Event()
    conn_entered = threading.Event()
    settle_release = threading.Event()
    conn_release = threading.Event()
    real_publish = briefs.publish
    real_connectors = page_changes.connector_list
    real_look = page_changes.PageChanges._look  # pyright: ignore[reportPrivateUsage] - tracks the loop thread running _look

    async def tracked_look(self: page_changes.PageChanges, due: Any) -> None:
        loop_thread[0] = threading.get_ident()
        await real_look(self, due)

    monkeypatch.setattr(page_changes.PageChanges, "_look", tracked_look)

    def slow_publish(database: sqlite3.Connection) -> None:
        tid = threading.get_ident()
        settle_threads.append(tid)
        if not settle_entered.is_set():
            settle_entered.set()
            if tid != loop_thread[0]:
                settle_release.wait(HANG_GUARD)
        real_publish(database)

    def slow_connectors(*args: Any, **kwargs: Any) -> Any:
        tid = threading.get_ident()
        conn_threads.append(tid)
        if not conn_entered.is_set():
            conn_entered.set()
            if tid != loop_thread[0]:
                conn_release.wait(HANG_GUARD)
        return real_connectors(*args, **kwargs)

    monkeypatch.setattr(page_changes, "connector_list", slow_connectors)
    monkeypatch.setattr(page_changes, "LOOK_EVERY", 0.05)
    from dataclasses import replace

    stored_cls = page_changes._Stored  # pyright: ignore[reportPrivateUsage] - patches the stored look settle hook
    looks_orig = page_changes._LOOKS  # pyright: ignore[reportPrivateUsage] - replaces the test look table
    patched_looks = tuple(
        replace(
            group,
            pages=tuple(
                replace(w, shows=replace(w.shows, settle=slow_publish))
                if isinstance(w.shows, stored_cls) and w.shows.settle is not None
                else w
                for w in group.pages
            ),
        )
        for group in looks_orig
    )
    monkeypatch.setattr(page_changes, "_LOOKS", patched_looks)

    app = create_app(
        clock=MovableClock(datetime(2026, 12, 1, tzinfo=UTC)),
        run_briefs=False,
        own_work={"page_changes"},
        restart_within=0,
    )
    with rep_client(app) as client:
        try:
            assert settle_entered.wait(HANG_GUARD)
            started = time.monotonic()
            resp = client.get("/health")
            elapsed = time.monotonic() - started
            assert resp.status_code == 200
            assert elapsed < 1.0
        finally:
            settle_release.set()

        try:
            assert conn_entered.wait(HANG_GUARD)
            started = time.monotonic()
            resp = client.get("/health")
            elapsed = time.monotonic() - started
            assert resp.status_code == 200
            assert elapsed < 1.0
        finally:
            conn_release.set()

    assert settle_threads and all(tid != loop_thread[0] for tid in settle_threads)
    assert conn_threads and all(tid != loop_thread[0] for tid in conn_threads)


@pytest.mark.anyio
async def test_rolodex_readings_refresh_touches_runs_off_event_loop(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    PRIYA = (
        "---\nkind: person\nname: Priya Shah\nhandles: [priya@northwind.com]\n"
        "updated: 2026-10-09\n---\n\n# Priya Shah\n\nAsked for pricing.\n\nUncertainties: none.\n"
    )
    with closing(connect()) as database:
        write([Change("people/priya-shah.md", PRIYA)], by="atlas", why="reading")
        conn = save_connection(
            database, provider="google", address="dana@acme.com", name="Dana", scopes=(), now=0
        )
        rolodex_envelopes.read_of(
            database, conn.id, "calendar", connected_at=0.0, reads_back_to=0.0
        )
        rolodex_envelopes.read_back(
            database,
            conn.id,
            "calendar",
            [
                Item(
                    "meeting",
                    "m-1",
                    "uid-1",
                    1_700_000_000.0,
                    "Sync",
                    "priya@northwind.com",
                    False,
                    (("priya@northwind.com", "Priya Shah", "organizer"),),
                )
            ],
            cursor=None,
            reached=0.0,
            done=True,
            now=1_700_000_100.0,
        )

        main_thread = threading.get_ident()
        entered, release = threading.Event(), threading.Event()
        threads: list[int] = []
        real_refresh = rolodex_touches.refresh

        def slow_refresh(conn: sqlite3.Connection) -> int:
            tid = threading.get_ident()
            threads.append(tid)
            entered.set()
            if tid != main_thread:
                release.wait(HANG_GUARD)
            return real_refresh(conn)

        monkeypatch.setattr(rolodex_touches, "refresh", slow_refresh)
        agent = Agent(database, None, language_model=config.language_model(), profile="dana")
        readings = RolodexReadings(agent, database, None)
        try:
            readings._refresh_touches(1_700_000_200.0)  # pyright: ignore[reportPrivateUsage] - drives the touch refresh path directly
            assert await asyncio.to_thread(entered.wait, HANG_GUARD)
            loop_turn = asyncio.Event()
            asyncio.get_running_loop().call_soon(loop_turn.set)
            await asyncio.wait_for(loop_turn.wait(), HANG_GUARD)
            assert loop_turn.is_set()
        finally:
            release.set()
            await agent.one_offs.aclose()
            await agent.aclose()

    assert threads and all(tid != main_thread for tid in threads)
