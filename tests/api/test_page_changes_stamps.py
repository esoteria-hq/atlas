"""Per-page stamps keep unrelated SQLite writes from rebuilding unaffected pages while
immediately invalidating each page when its own backing tables change."""

from collections.abc import Callable
from contextlib import closing
from datetime import timedelta
from types import SimpleNamespace
from typing import Any

import pytest

from atlas import paths
from atlas.api import (
    brief_handlers,
    executions,
    financial,
    model_health,
    page_changes,
    rolodex_pages,
    routine_upcoming,
    routines,
)
from atlas.store import brief_notes, chat_list, connections, rolodex_readings, sessions
from atlas.store.db import connect, transaction
from tests.api.document_records import atlas_s_own_work, brief, card_of_run, routine, run_of
from tests.api.money_findings import money_findings
from tests.api.page_change_cases import (
    MODEL_OFF,
    model_noted,
    named_since,
    pages_told,
    result_went,
)
from tests.api.page_change_cases import app_options as app_options
from tests.api.page_change_cases import looks_often as looks_often
from tests.api.rpc import Rpc
from tests.fakes.clock import MovableClock
from tests.waits import until


@pytest.fixture
def fast_looks(monkeypatch: pytest.MonkeyPatch) -> Callable[[int], None]:
    read = page_changes.PageChanges._read  # pyright: ignore[reportPrivateUsage] - count look passes
    completed = 0

    def counted(changes: page_changes.PageChanges, pages: Any) -> Any:
        nonlocal completed
        moved = read(changes, pages)
        if any(page == "cards" for page, _ in pages):
            completed += 1
        return moved

    def wait(more: int) -> None:
        target = completed + more
        until(lambda: completed >= target)

    monkeypatch.setattr(page_changes.PageChanges, "_read", counted)
    monkeypatch.setattr(page_changes, "LOOK_EVERY", 0.05)
    monkeypatch.setattr(page_changes, "CHATS_EVERY", 0.0)
    monkeypatch.setattr(page_changes, "TRAIL_EVERY", 0.0)
    return wait


def _spy_counts(monkeypatch: pytest.MonkeyPatch) -> dict[str, int]:
    counts: dict[str, int] = {
        "cards": 0,
        "documents": 0,
        "routines": 0,
        "upcoming": 0,
        "connections": 0,
        "money": 0,
        "rolodex": 0,
        "model": 0,
        "chats": 0,
    }

    def wrap(target: object, attr: str, key: str) -> None:
        original = getattr(target, attr)

        def counted(*args: Any, **kwargs: Any) -> Any:
            counts[key] += 1
            return original(*args, **kwargs)

        monkeypatch.setattr(target, attr, counted)

    wrap(executions, "cards_listed", "cards")
    wrap(brief_handlers, "documents_listed", "documents")
    wrap(routines, "routines_shown", "routines")
    wrap(routine_upcoming, "rests_on", "upcoming")
    wrap(page_changes, "connector_list", "connections")
    wrap(financial, "summary_of", "money")
    wrap(rolodex_pages, "first_fill_shown", "rolodex")
    wrap(model_health, "reported", "model")
    wrap(chat_list, "list_chat_sessions", "chats")
    return counts


def test_unrelated_messages_and_glances_skip_unaffected_page_builders(
    clock: MovableClock,
    monkeypatch: pytest.MonkeyPatch,
    request: pytest.FixtureRequest,
    fast_looks: Callable[[int], None],
) -> None:
    counts = _spy_counts(monkeypatch)
    now = clock().timestamp()
    with closing(connect()) as database, transaction(database):
        database.execute(
            "INSERT INTO glances"
            " (id, device_id, taken_at, day, app, bundle_id, title, url, text, kept_at)"
            " VALUES (?, 'mac-1', ?, ?, 'Notes', 'com.apple.Notes', 'Initial note', NULL,"
            " 'Seed glance', ?)",
            ("seed-glance", now - 10, clock.now.date().isoformat(), now - 10),
        )

    rpc: Rpc = request.getfixturevalue("rpc")
    rpc.event()
    fast_looks(2)
    rpc.received()

    before_message = dict(counts)
    session_id = rpc.call("session.create")["session_id"]
    with closing(connect()) as database, transaction(database):
        sessions.create_session(database, session_id, source="chat", model="gpt-5.4", now=now + 1)
        sessions.add_message(
            database, session_id, sessions.Message("user", "Hello Atlas"), now=now + 1
        )
    assert until(named_since(rpc, "chats"))
    fast_looks(3)

    unaffected = (
        "cards",
        "documents",
        "routines",
        "upcoming",
        "connections",
        "money",
        "rolodex",
        "model",
    )
    for page in unaffected:
        assert counts[page] == before_message[page], f"chat message rebuilt unrelated page {page}"

    before_glance = dict(counts)
    with closing(connect()) as database, transaction(database):
        database.execute(
            "INSERT INTO glances"
            " (id, device_id, taken_at, day, app, bundle_id, title, url, text, kept_at)"
            " VALUES (?, 'mac-1', ?, ?, 'Notes', 'com.apple.Notes', 'Second note', NULL,"
            " 'Another unrelated glance', ?)",
            ("later-glance", now + 2, clock.now.date().isoformat(), now + 2),
        )
    fast_looks(3)

    for page in (*unaffected, "chats"):
        assert counts[page] == before_glance[page], f"glance write rebuilt unrelated page {page}"


def test_relevant_writes_invalidate_model_upcoming_rolodex_and_connections(
    clock: MovableClock,
    monkeypatch: pytest.MonkeyPatch,
    request: pytest.FixtureRequest,
    fast_looks: Callable[[int], None],
) -> None:
    counts = _spy_counts(monkeypatch)
    rpc: Rpc = request.getfixturevalue("rpc")
    rpc.event()
    fast_looks(2)
    rpc.received()
    now = clock().timestamp()

    before = dict(counts)
    model_noted(now)
    model_noted(now + 60.0)
    assert until(named_since(rpc, "model"))
    fast_looks(2)
    assert counts["model"] > before["model"]
    assert rpc.call("model.health")["problem"] == MODEL_OFF
    for page in ("cards", "documents", "routines", "upcoming", "money", "rolodex"):
        assert counts[page] == before[page], f"model write rebuilt unrelated page {page}"

    before = dict(counts)
    with closing(connect()) as database:
        brief_notes.set_meetings(database, "pre", "external", now=now)
    assert until(named_since(rpc, "upcoming"))
    fast_looks(2)
    assert counts["upcoming"] > before["upcoming"]
    for page in ("cards", "documents", "routines", "money", "rolodex", "model"):
        assert counts[page] == before[page], f"brief_meetings write rebuilt unrelated page {page}"

    fill = atlas_s_own_work("Fill the Rolodex", clock.now)
    fast_looks(2)
    rpc.received()
    before = dict(counts)
    with closing(connect()) as database:
        rolodex_readings.record(
            database,
            "first_fill",
            fill.id,
            day=clock.now.date().isoformat(),
            now=now,
            mac_on_line=False,
        )
    assert until(named_since(rpc, "rolodex"))
    fast_looks(2)
    assert counts["rolodex"] > before["rolodex"]
    for page in ("cards", "documents", "routines", "upcoming", "money", "model"):
        assert counts[page] == before[page], f"rolodex write rebuilt unrelated page {page}"

    with closing(connect()) as database:
        connections.save_connection(
            database,
            provider="google",
            address="dana@northwind.io",
            name="Dana",
            scopes=("https://www.googleapis.com/auth/calendar",),
            now=now,
        )
    assert until(named_since(rpc, "connections"))
    fast_looks(2)
    rpc.received()
    paths.config_file().write_text("finance:\n  providers:\n    stripe: false\n")
    assert until(lambda: "connections" in pages_told(rpc)())


def test_relevant_writes_invalidate_cards_routines_money_documents_and_trail(
    clock: MovableClock,
    monkeypatch: pytest.MonkeyPatch,
    request: pytest.FixtureRequest,
    fast_looks: Callable[[int], None],
) -> None:
    counts = _spy_counts(monkeypatch)
    rpc: Rpc = request.getfixturevalue("rpc")
    rpc.event()
    fast_looks(2)
    rpc.received()
    now = clock().timestamp()

    routine_id = routine("Renewals", clock.now)
    assert until(named_since(rpc, "routines"))
    run = run_of(routine_id, clock.now)
    card_of_run(run, routine_id, clock.now)
    fast_looks(2)
    rpc.received()

    with closing(connect()) as database, transaction(database):
        database.execute("UPDATE execution_cards SET visible=1 WHERE task_id=?", (run.id,))
    assert until(named_since(rpc, "cards"))

    money_runs = [run_of(routine_id, clock.now).id for _ in range(2)]
    with closing(connect()) as database:
        outcome_ids = money_findings(database, now=now, count=2, runs=money_runs)
    assert until(named_since(rpc, "money"))
    fast_looks(2)
    rpc.received()
    before = dict(counts)
    with closing(connect()) as database, transaction(database):
        database.execute(
            "UPDATE financial_outcomes SET aggregate_cents=aggregate_cents+50000 WHERE id=?",
            (outcome_ids[0],),
        )
    assert until(named_since(rpc, "money"))
    fast_looks(2)
    assert counts["money"] > before["money"]
    for page in ("documents", "upcoming", "rolodex", "model"):
        assert counts[page] == before[page], f"money write rebuilt unrelated page {page}"

    before = dict(counts)
    brief("morning", for_date=clock.now.date().isoformat(), at=clock.now)
    assert until(named_since(rpc, "documents"))
    fast_looks(2)
    assert counts["documents"] > before["documents"]
    for page in ("upcoming", "rolodex", "model"):
        assert counts[page] == before[page], f"brief write rebuilt unrelated page {page}"

    result_went()
    assert until(named_since(rpc, "trail"))


def test_idle_looks_run_zero_table_stamp_queries(
    monkeypatch: pytest.MonkeyPatch,
    request: pytest.FixtureRequest,
    fast_looks: Callable[[int], None],
) -> None:
    refreshes = 0
    original = page_changes.PageStampCache.refresh

    def counted_refresh(self: Any, *args: Any, **kwargs: Any) -> Any:
        nonlocal refreshes
        refreshes += 1
        return original(self, *args, **kwargs)

    monkeypatch.setattr(page_changes.PageStampCache, "refresh", counted_refresh)
    rpc: Rpc = request.getfixturevalue("rpc")
    rpc.event()
    fast_looks(2)
    refreshes_after_warm = refreshes

    fast_looks(5)
    assert refreshes == refreshes_after_warm, (
        "idle looks recomputed table stamps without a DB write"
    )


@pytest.mark.parametrize("ends", ["the rest is over", "a minute passed"])
def test_stamps_slow_to_read_rest_and_then_tell_what_changed_meanwhile(
    ends: str,
    clock: MovableClock,
    monkeypatch: pytest.MonkeyPatch,
    request: pytest.FixtureRequest,
    fast_looks: Callable[[int], None],
) -> None:
    refresh = page_changes.PageStampCache.refresh
    real = page_changes.time
    slow_reads, spent, slept = 0, 0.0, 0.0

    def slow(self: Any, database: Any, version: Any, pages: Any) -> None:
        nonlocal slow_reads, spent
        refresh(self, database, version, pages)
        if "cards" in pages:
            slow_reads += 1
            spent += 1000.0

    timer = SimpleNamespace(
        monotonic=lambda: real.monotonic() + slept, thread_time=lambda: real.thread_time() + spent
    )
    monkeypatch.setattr(page_changes, "time", timer)
    monkeypatch.setattr(page_changes.PageStampCache, "refresh", slow)
    rpc: Rpc = request.getfixturevalue("rpc")
    rpc.event()
    fast_looks(2)
    rpc.received()
    read = slow_reads

    now = clock().timestamp()
    routine("Renewals", clock.now)
    with closing(connect()) as database, transaction(database):
        sessions.create_session(database, "written", source="chat", model="gpt-5.4", now=now)
        sessions.add_message(database, "written", sessions.Message("user", "Hello"), now=now)
    heard = pages_told(rpc)
    told: set[str] = set()
    assert until(lambda: "chats" in told or told.update(heard()))
    fast_looks(3)
    assert slow_reads == read
    assert "routines" not in told | heard()

    if ends == "a minute passed":
        clock.now = clock.now + timedelta(seconds=page_changes.STILL_EVERY)
    else:
        slept = 1001.0 * page_changes.RESTING
    assert until(named_since(rpc, "routines"))
