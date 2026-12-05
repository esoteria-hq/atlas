"""GET /health: the running version, and whether each of the engine's background loops is going.
A loop that fails is started again after a wait, and health says so meanwhile; one that stops
finishing passes reads stalled
(docs/adr/2026-10-26-background-work-keeps-going-or-says-it-stopped.md)."""

import asyncio
import itertools
import socket
import sys
import threading
import time
from collections.abc import Callable
from pathlib import Path
from typing import Any

import pytest
from fastapi.testclient import TestClient

import atlas
from atlas.api import background_loops
from atlas.api.app import create_app
from atlas.skills import catalog
from tests.api.rep_client import rep_client
from tests.api.rpc import Rpc
from tests.waits import HANG_GUARD

type Json = dict[str, Any]


@pytest.mark.anyio
async def test_startup_checks_the_skill_library_before_accepting_work(
    isolated_home: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    package = isolated_home / "skills" / "startup-check"
    package.mkdir(parents=True)
    (package / "SKILL.md").write_text(
        "---\nname: startup-check\ndescription: Startup instructions\n---\nRead the user's notes."
    )
    reading, release = threading.Event(), threading.Event()
    read_member = catalog.read_member

    def slow_read(root: Path, member: str) -> bytes:
        if root == package and member == "SKILL.md":
            reading.set()
            release.wait(HANG_GUARD)
        return read_member(root, member)

    monkeypatch.setattr(catalog, "read_member", slow_read)
    app = create_app(run_briefs=False)
    entered, finish = asyncio.Event(), asyncio.Event()

    async def serve() -> None:
        async with app.router.lifespan_context(app):
            entered.set()
            await finish.wait()

    starting = asyncio.create_task(serve())
    try:
        assert await asyncio.to_thread(reading.wait, HANG_GUARD)
        assert not entered.is_set()
    finally:
        release.set()
        await asyncio.wait_for(entered.wait(), HANG_GUARD)
        finish.set()
        await starting


def test_health_reports_ok_the_running_version_and_the_computer_it_runs_on(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setattr(sys, "platform", "linux")
    monkeypatch.setattr(socket, "gethostname", lambda: "mac-mini.local")

    response = rep_client(create_app()).get("/health")

    assert response.status_code == 200
    assert response.json() == {
        "ok": True,
        "version": atlas.__version__,
        "build": None,
        "loops": [],
        "computer": "mac-mini",
    }


def test_health_lists_each_background_loop_running_once_the_engine_is_up(
    client: TestClient,
) -> None:
    health = client.get("/health").json()

    assert health["ok"] is True
    names = {loop["name"] for loop in health["loops"]}
    assert {"task_recovery", "cloud_upkeep", "engine_jobs", "linear_events"} <= names
    assert {loop["state"] for loop in health["loops"]} == {"running"}


class _LinearEvents:
    """The Linear events loop in place of the real one: it fails as it starts while `failing`,
    then finishes a pass each time `passes` is set."""

    def __init__(self, failing: int, error: BaseException | None = None) -> None:
        self.failing = failing
        self.error = error or RuntimeError("a bug in Atlas")
        self.passes = threading.Event()

    async def __call__(self, *_args: object) -> None:
        if self.failing > 0:
            self.failing -= 1
            raise self.error
        while True:
            if self.passes.is_set():
                self.passes.clear()
                background_loops.passed()
            await asyncio.sleep(0.01)


@pytest.fixture
def linear_events() -> _LinearEvents:
    return _LinearEvents(failing=0)


@pytest.fixture
def app_options(linear_events: _LinearEvents, monkeypatch: pytest.MonkeyPatch) -> dict[str, Any]:
    monkeypatch.setattr("atlas.api.linear_events.recover", linear_events)
    return {"run_briefs": False}


def _loop(client: TestClient, name: str) -> tuple[bool, Json]:
    health = client.get("/health")
    assert health.status_code == 200  # never a refusal: the desktop reads one as signed out
    loops = {loop["name"]: loop for loop in health.json()["loops"]}
    return health.json()["ok"], loops[name]


def _until(check: Callable[[], bool]) -> None:
    deadline = time.monotonic() + HANG_GUARD
    while not check():
        assert time.monotonic() < deadline
        time.sleep(0.02)


@pytest.mark.parametrize("linear_events", [_LinearEvents(failing=1_000_000)])
def test_a_loop_that_keeps_failing_is_started_again_and_health_is_not_ok(
    client: TestClient, linear_events: _LinearEvents
) -> None:
    _until(lambda: _loop(client, "linear_events")[1]["restarts"] >= 2)
    ok, loop = _loop(client, "linear_events")

    assert ok is False
    assert (loop["state"], loop["failure"]) == (
        "restarting",
        {"how": "raised", "error": "RuntimeError"},
    )


@pytest.mark.parametrize("linear_events", [_LinearEvents(failing=1)])
def test_a_loop_that_failed_once_runs_again_and_health_is_ok_again(
    client: TestClient, linear_events: _LinearEvents
) -> None:
    _until(lambda: _loop(client, "linear_events")[1]["state"] == "running")
    ok, loop = _loop(client, "linear_events")

    assert ok is True
    assert (loop["restarts"], loop["failure"]) == (1, {"how": "raised", "error": "RuntimeError"})


@pytest.mark.parametrize(
    "linear_events", [_LinearEvents(failing=1, error=asyncio.CancelledError())]
)
def test_a_loop_ended_by_a_cancellation_nobody_asked_for_is_started_again_not_dropped(
    client: TestClient, linear_events: _LinearEvents
) -> None:
    """A cancelled call deep inside a loop (a timeout's, a closed client's) ends it with
    CancelledError though the engine never stopped it: it is a failure like any other, and
    health keeps showing the loop."""
    _until(lambda: _loop(client, "linear_events")[1]["state"] == "running")
    ok, loop = _loop(client, "linear_events")

    assert ok is True
    assert (loop["restarts"], loop["failure"]) == (1, {"how": "cancelled", "error": None})


@pytest.fixture(autouse=True)
def quick_restarts(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(background_loops, "FIRST_RESTART_WAIT", 0.05)


def test_a_loop_that_stops_finishing_passes_reads_stalled_until_it_passes_again(
    client: TestClient, linear_events: _LinearEvents, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(background_loops, "STALLS_AFTER", 0.2)

    _until(lambda: _loop(client, "linear_events")[1]["state"] == "stalled")
    stalled_ok, _ = _loop(client, "linear_events")
    linear_events.passes.set()
    _until(lambda: _loop(client, "linear_events")[1]["state"] == "running")

    assert stalled_ok is False


_WATCHING_APPS = {"source_production", "source_admission", "stuck_connections"}


class _StuckConnections:
    """The check for stuck connections in place of the real one: it hangs, or returns at once."""

    def __init__(self, returns: bool) -> None:
        self.returns = returns

    async def __call__(self, *_args: object) -> None:
        if not self.returns:
            await asyncio.Event().wait()


@pytest.fixture
def stuck_connections(
    request: pytest.FixtureRequest, monkeypatch: pytest.MonkeyPatch
) -> _StuckConnections:
    check = _StuckConnections(returns=getattr(request, "param", False))
    monkeypatch.setattr("atlas.api.stuck_connections.watch", check)
    return check


@pytest.mark.parametrize("app_options", [{"run_briefs": False, "observe_sources": True}])
def test_each_loop_watching_the_users_apps_shows_on_health_and_one_that_hangs_reads_stalled(
    stuck_connections: _StuckConnections, client: TestClient, monkeypatch: pytest.MonkeyPatch
) -> None:
    _until(
        lambda: {loop["name"] for loop in client.get("/health").json()["loops"]} >= _WATCHING_APPS
    )
    monkeypatch.setattr(background_loops, "STALLS_AFTER", 0.2)
    _until(lambda: _loop(client, "stuck_connections")[1]["state"] == "stalled")
    ok, _ = _loop(client, "stuck_connections")

    assert ok is False


@pytest.mark.parametrize("stuck_connections", [True], indirect=True)
@pytest.mark.parametrize("app_options", [{"run_briefs": False, "observe_sources": True}])
def test_a_loop_watching_the_users_apps_that_returns_is_started_again(
    stuck_connections: _StuckConnections, client: TestClient
) -> None:
    _until(lambda: _loop_named(client, "stuck_connections")["restarts"] >= 1)

    assert _loop_named(client, "stuck_connections")["failure"] == {"how": "returned", "error": None}


def _loop_named(client: TestClient, name: str) -> Json:
    loops = {loop["name"]: loop for loop in client.get("/health").json()["loops"]}
    return loops.get(name, {"restarts": 0})


@pytest.mark.parametrize("app_options", [{"run_briefs": False, "rolodex_check_every": 0.02}])
def test_following_the_rolodex_is_a_loop_on_health_started_again_when_a_look_fails(
    rpc: Rpc, client: TestClient, monkeypatch: pytest.MonkeyPatch
) -> None:
    looks = itertools.count()
    answered = False

    def head() -> str | None:
        # The follower's first look once the list is answered: the pages' folder is being written.
        if answered and next(looks) == 0:
            raise OSError("index.lock exists")
        return None

    monkeypatch.setattr("atlas.store.rolodex_pages.head", head)
    rpc.call("rolodex.pages")
    answered = True
    _until(lambda: _loop_named(client, "rolodex_changes")["restarts"] >= 1)
    _until(lambda: _loop(client, "rolodex_changes")[1]["state"] == "running")

    assert _loop(client, "rolodex_changes")[1]["failure"] == {"how": "raised", "error": "OSError"}
