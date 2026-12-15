"""The engine's looks at what each page shows."""

import sqlite3
import threading
import time
from collections.abc import Callable
from contextlib import closing
from datetime import timedelta
from typing import Any

import pytest
from fastapi.testclient import TestClient

from atlas import paths
from atlas.api import browser_health, executions, page_changes
from atlas.api.app import create_app
from atlas.integrations.providers import Providers
from atlas.store import rolodex_readings
from atlas.store.db import connect, transaction
from atlas.store.rolodex_pages import write
from tests.api import heavy_profile as seed
from tests.api.document_records import atlas_s_own_work, card_of_run, routine, run_of
from tests.api.fake_mac import mac_on_the_line
from tests.api.page_change_cases import (
    FROM_THE_DATABASE,
    all_named,
    cards_in_every_state,
    pages_told,
    person,
    turns_through_a_look,
)
from tests.api.page_change_cases import app_options as app_options
from tests.api.page_change_cases import looks_cant_open as looks_cant_open
from tests.api.page_change_cases import looks_often as looks_often
from tests.api.page_change_cases import slow_first_look as slow_first_look
from tests.api.rep_client import rep_client
from tests.api.rpc import Rpc
from tests.fakes.clock import MovableClock
from tests.fakes.fake_openai import FakeOpenAI
from tests.waits import quiet_for, until


def test_a_long_look_never_holds_the_engine(
    rpc: Rpc, client: TestClient, monkeypatch: pytest.MonkeyPatch
) -> None:
    reading = executions.cards_listed
    looks: list[tuple[float, float]] = []

    def slowly(*asked: Any) -> object:
        began = time.perf_counter()
        while time.perf_counter() < began + 1.5:
            pass
        looks.append((began, time.perf_counter()))
        return reading(*asked)

    monkeypatch.setattr(executions, "cards_listed", slowly)
    monkeypatch.setattr(page_changes, "STILL_EVERY", 0.0)
    rpc.event()

    turns = client.portal.call(turns_through_a_look, looks)  # pyright: ignore[reportOptionalMemberAccess] - the client is open

    watched = [(began, ended) for began, ended in looks if began > turns[0]]
    assert all(any(began < turn < ended for turn in turns) for began, ended in watched)


@pytest.fixture
def card_looks(monkeypatch: pytest.MonkeyPatch) -> Callable[[int], None]:
    read = page_changes.PageChanges._read  # pyright: ignore[reportPrivateUsage] - observe reused reads too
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
    return wait


def _settled(looks: Callable[[int], None], reads: list[float]) -> int | None:
    read = len(reads)
    looks(2)
    return read if len(reads) == read else None


def test_a_page_is_read_again_only_once_the_database_changed_or_a_minute_passed(
    clock: MovableClock,
    monkeypatch: pytest.MonkeyPatch,
    request: pytest.FixtureRequest,
    card_looks: Callable[[int], None],
) -> None:
    reading = executions.cards_listed
    reads: list[float] = []

    def counted(*asked: Any) -> object:
        reads.append(time.monotonic())
        return reading(*asked)

    monkeypatch.setattr(executions, "cards_listed", counted)
    rpc: Rpc = request.getfixturevalue("rpc")
    rpc.event()
    assert until(lambda: reads)
    read = len(reads)

    card_looks(3)
    assert len(reads) == read

    with closing(connect()) as database:
        seed.waiting_cards(database, now=clock().timestamp(), count=1)
    assert until(lambda: len(reads) > read)
    read = until(lambda: _settled(card_looks, reads))

    clock.now = clock.now + timedelta(seconds=page_changes.STILL_EVERY)
    assert until(lambda: len(reads) > read)


def test_a_page_slow_to_read_rests_before_its_next_read_however_often_the_database_changes(
    clock: MovableClock,
    monkeypatch: pytest.MonkeyPatch,
    request: pytest.FixtureRequest,
    card_looks: Callable[[int], None],
) -> None:
    reading = executions.cards_listed
    reads: list[float] = []

    def slow(*asked: Any) -> object:
        clock.now = clock.now + timedelta(seconds=1)
        reads.append(time.monotonic())
        return reading(*asked)

    monkeypatch.setattr(executions, "cards_listed", slow)
    rpc: Rpc = request.getfixturevalue("rpc")
    rpc.event()
    assert until(lambda: reads)
    read = len(reads)

    with closing(connect()) as database:
        seed.waiting_cards(database, now=clock().timestamp(), count=1)
    card_looks(2)
    assert len(reads) == read

    clock.now = clock.now + timedelta(seconds=page_changes.RESTING)
    assert until(lambda: len(reads) > read)


def test_a_card_shown_while_the_cards_are_read_is_told_at_the_next_look(
    clock: MovableClock,
    monkeypatch: pytest.MonkeyPatch,
    request: pytest.FixtureRequest,
    card_looks: Callable[[int], None],
) -> None:
    reading = executions.cards_listed
    add_during_read = threading.Event()
    routine_id = routine("Partner portal", clock.now)
    run = run_of(routine_id, clock.now)
    card_of_run(run, routine_id, clock.now)

    def shows_a_card_once_read(*asked: Any) -> object:
        shown = reading(*asked)
        if add_during_read.is_set():
            with closing(connect()) as database, transaction(database):
                database.execute("UPDATE execution_cards SET visible=1 WHERE task_id=?", (run.id,))
            add_during_read.clear()
        return shown

    monkeypatch.setattr(executions, "cards_listed", shows_a_card_once_read)
    rpc: Rpc = request.getfixturevalue("rpc")
    rpc.event()
    card_looks(2)
    rpc.received()

    add_during_read.set()
    clock.now = clock.now + timedelta(seconds=page_changes.STILL_EVERY)
    assert until(lambda: not add_during_read.is_set())
    card_looks(3)

    assert "cards" in pages_told(rpc)(), "the card shown during a read waited past the next look"


def test_a_client_hears_which_pages_to_follow_once_the_engine_has_looked_at_them(
    slow_first_look: list[float], rpc: Rpc
) -> None:
    first = rpc.event()
    heard = time.monotonic()

    assert first["type"] == "pages.changed"
    assert slow_first_look
    assert slow_first_look[0] <= heard


def test_an_engine_whose_looks_cant_open_the_database_starts_and_names_each_page_once_they_can(
    looks_cant_open: threading.Event, rpc: Rpc, looks_often: None
) -> None:
    assert rpc.event()["type"] == "pages.changed"
    assert quiet_for(1.5, pages_told(rpc))

    looks_cant_open.set()

    assert until(all_named(rpc, FROM_THE_DATABASE))


def test_every_page_read_from_the_database_alone_reads_on_a_busy_profile(
    rpc: Rpc, clock: MovableClock, looks_often: None, caplog: pytest.LogCaptureFixture
) -> None:
    rpc.event()
    now = clock().timestamp()
    with closing(connect()) as database:
        cards_in_every_state(database, now)
        seed.waiting_cards(database, now=now, count=5)
        seed.decided_year(database, now=now, per_day=1)
        seed.results_today(database, now=time.time() - 60, count=5)
        seed.documents_year(database, now=now)
        seed.routines_year(database, now=now, count=2)
    seed.rolodex(people=30, companies=5)

    assert until(all_named(rpc, FROM_THE_DATABASE))
    assert not [r for r in caplog.records if r.name == page_changes.__name__]


def test_idle_looks_reuse_their_database_connection_and_skip_unchanged_rolodex_and_connections(
    clock: MovableClock,
    monkeypatch: pytest.MonkeyPatch,
    request: pytest.FixtureRequest,
    card_looks: Callable[[int], None],
) -> None:
    from atlas.api import rolodex_pages as api_rolodex_pages
    from atlas.store.db import open_database

    opens: list[float] = []
    rolodex_reads: list[float] = []
    connection_reads: list[float] = []

    def counted_open() -> Any:
        opens.append(time.monotonic())
        return open_database()

    real_rolodex = api_rolodex_pages.first_fill_shown

    def counted_rolodex(*args: Any, **kwargs: Any) -> Any:
        rolodex_reads.append(time.monotonic())
        return real_rolodex(*args, **kwargs)

    real_connectors = page_changes.connector_list

    def counted_connectors(*args: Any, **kwargs: Any) -> Any:
        connection_reads.append(time.monotonic())
        return real_connectors(*args, **kwargs)

    monkeypatch.setattr(page_changes, "open_database", counted_open)
    monkeypatch.setattr(api_rolodex_pages, "first_fill_shown", counted_rolodex)
    monkeypatch.setattr(page_changes, "connector_list", counted_connectors)

    rpc: Rpc = request.getfixturevalue("rpc")
    rpc.event()
    card_looks(2)
    rpc.received()

    opens_before = len(opens)
    rolodex_before = len(rolodex_reads)
    connections_before = len(connection_reads)

    card_looks(4)

    assert len(opens) == opens_before
    assert len(rolodex_reads) == rolodex_before
    assert len(connection_reads) == connections_before

    paths.config_file().write_text("finance:\n  providers:\n    stripe: false\n")
    assert until(lambda: "connections" in pages_told(rpc)())
    assert len(connection_reads) > connections_before


def test_a_committed_write_after_a_database_error_is_still_told_on_the_next_look(
    clock: MovableClock,
    monkeypatch: pytest.MonkeyPatch,
    request: pytest.FixtureRequest,
    card_looks: Callable[[int], None],
) -> None:
    reported = browser_health.reported
    phase = 0
    dropped = threading.Event()
    wrote_and_dropped = threading.Event()
    routine_id = routine("Partner portal", clock.now)
    run = run_of(routine_id, clock.now)
    card_of_run(run, routine_id, clock.now)
    with closing(connect()) as database, transaction(database):
        database.execute("UPDATE tasks SET status='completed' WHERE id=?", (run.id,))
        database.execute(
            "UPDATE routines SET description='Partner portal' WHERE id=?", (routine_id,)
        )

    def failing_browser() -> object:
        nonlocal phase
        if phase == 1:
            phase = 0
            dropped.set()
            raise sqlite3.OperationalError("database is locked")
        if phase == 2:
            phase = 0
            with closing(connect()) as database, transaction(database):
                database.execute("UPDATE execution_cards SET visible=1 WHERE task_id=?", (run.id,))
            wrote_and_dropped.set()
            raise sqlite3.OperationalError("database is locked")
        return reported()

    monkeypatch.setattr(browser_health, "reported", failing_browser)
    rpc: Rpc = request.getfixturevalue("rpc")
    rpc.event()
    card_looks(2)

    phase = 1
    assert until(dropped.is_set)
    clock.now = clock.now + timedelta(seconds=page_changes.STILL_EVERY)
    card_looks(2)
    rpc.received()

    phase = 2
    assert until(wrote_and_dropped.is_set)
    card_looks(3)

    assert "cards" in pages_told(rpc)(), (
        "a card committed right before the reader connection dropped was hidden after reopen"
    )


def test_offering_a_built_in_app_with_an_own_app_saved_bumps_revision_and_tells_connections(
    fake_openai: FakeOpenAI,
    clock: MovableClock,
    monkeypatch: pytest.MonkeyPatch,
    card_looks: Callable[[int], None],
) -> None:
    monkeypatch.delenv("MS_DESKTOP_CLIENT_ID", raising=False)
    providers = Providers()
    app = create_app(
        openai=fake_openai.client(),
        clock=clock,
        providers=providers,
        run_briefs=False,
        restart_within=0,
        own_work={"page_changes"},
    )
    with rep_client(app) as app_client, app_client.websocket_connect("/ws") as socket:
        rpc = Rpc(socket)
        rpc.event()
        rpc.call(
            "connector.own_app.save",
            {
                "provider": "microsoft",
                "client_id": "own-ms-id",
                "client_secret": "own-ms-secret",
            },
        )
        card_looks(2)
        rpc.received()
        before = next(
            connector
            for connector in rpc.call("connector.list")["connectors"]
            if connector["id"] == "microsoft"
        )
        assert before["own_app"]["built_in"] is False
        revision_before = providers.revision

        rpc.call(
            "connector.built_in.offer",
            {"apps": [{"name": "MS_DESKTOP_CLIENT_ID", "value": "desktop-ms-id"}]},
        )

        assert providers.revision > revision_before
        card_looks(3)
        assert "connections" in pages_told(rpc)()
        after = next(
            connector
            for connector in rpc.call("connector.list")["connectors"]
            if connector["id"] == "microsoft"
        )
        assert after["own_app"]["built_in"] is True


def test_non_utf8_config_bytes_do_not_crash_page_looks(
    request: pytest.FixtureRequest,
    card_looks: Callable[[int], None],
    caplog: pytest.LogCaptureFixture,
) -> None:
    rpc: Rpc = request.getfixturevalue("rpc")
    rpc.event()
    card_looks(2)
    rpc.received()
    caplog.clear()

    paths.config_file().write_bytes(b"\xff\xfe\x00invalid")
    write([person("Dana Reyes")], by="atlas", why="reading")
    card_looks(3)

    assert "rolodex" in pages_told(rpc)()
    assert "Looking at the pages failed" not in caplog.text


def test_rolodex_invalidates_when_devices_change_imessage_or_files_open(
    clock: MovableClock,
    request: pytest.FixtureRequest,
    card_looks: Callable[[int], None],
) -> None:
    app_client: TestClient = request.getfixturevalue("client")
    rpc: Rpc = request.getfixturevalue("rpc")
    rpc.event()
    fill = atlas_s_own_work("Fill the Rolodex", clock.now)
    with closing(connect()) as database:
        rolodex_readings.record(
            database,
            "first_fill",
            fill.id,
            day=clock.now.date().isoformat(),
            now=clock.now.timestamp(),
            mac_on_line=False,
        )

    with mac_on_the_line(app_client, "imessage"):
        card_looks(2)
        rpc.received()
    assert until(lambda: "rolodex" in pages_told(rpc)())

    with mac_on_the_line(app_client, "mac_files", files_open=["documents"]):
        card_looks(2)
        rpc.received()
    assert until(lambda: "rolodex" in pages_told(rpc)())


def test_ready_reopens_the_reader_database_after_a_sqlite_error(
    monkeypatch: pytest.MonkeyPatch,
    request: pytest.FixtureRequest,
    card_looks: Callable[[int], None],
) -> None:
    captured: list[page_changes.PageChanges] = []
    read = page_changes.PageChanges._read  # pyright: ignore[reportPrivateUsage] - capture live watcher

    def capture(changes: page_changes.PageChanges, pages: Any) -> Any:
        if not captured:
            captured.append(changes)
        return read(changes, pages)

    monkeypatch.setattr(page_changes.PageChanges, "_read", capture)
    rpc: Rpc = request.getfixturevalue("rpc")
    rpc.event()
    card_looks(1)
    assert captured
    changes = captured[0]

    ran: list[int] = []

    def fail_first(_looking: Any) -> object:
        raise sqlite3.OperationalError("database is locked")

    def run_second(looking: Any) -> object:
        (value,) = looking.database.execute("SELECT 1").fetchone()
        ran.append(int(value))
        return value

    changes._reader.submit(changes._ready, [fail_first, run_second]).result()  # pyright: ignore[reportPrivateUsage] - exercise recovery inside _ready
    assert ran == [1]
