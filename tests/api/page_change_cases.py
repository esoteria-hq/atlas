"""What the tests of routines.changed, connections.changed and pages.changed share
(tests/api/test_page_changes_*.py): the engine with only its page changes running, what the
client heard since last asked, the looks made often, slow or unable to open the database, and the
Rolodex, model, calendar and What Atlas did each test changes."""

import asyncio
import sqlite3
import threading
import time
from collections import Counter
from collections.abc import Awaitable, Callable, Sequence
from contextlib import closing
from datetime import timedelta
from typing import Any

import httpx
import pytest
from fastapi.testclient import TestClient

from atlas.api import executions, page_changes
from atlas.api.contracts.page_changes import ChangedPage
from atlas.store import execution_attention, model_holds
from atlas.store.db import connect, open_database, transaction
from atlas.store.rolodex_pages import Change
from tests.api import heavy_profile as seed
from tests.api.google_accounts import connect_google
from tests.api.rpc import Rpc
from tests.fakes.clock import MovableClock
from tests.fakes.fake_google import FakeGoogle
from tests.fakes.google_calendar import Event
from tests.waits import HANG_GUARD, quiet_for, until


@pytest.fixture
def app_options() -> dict[str, Any]:
    return _page_change_options()


def _page_change_options() -> dict[str, Any]:
    return {"run_briefs": False, "own_work": {"page_changes"}}


class PageLooks:
    """Successful looks per page, including a look that could use its previous read."""

    def __init__(self, monkeypatch: pytest.MonkeyPatch) -> None:
        self._lock = threading.Lock()
        self._started: Counter[ChangedPage] = Counter()
        self._completed: Counter[ChangedPage] = Counter()
        look = page_changes.PageChanges._look  # pyright: ignore[reportPrivateUsage] - observe the actual page loop

        async def counted(
            changes: page_changes.PageChanges,
            due: Sequence[page_changes._Watched],  # pyright: ignore[reportPrivateUsage] - the page loop's actual input
        ) -> None:
            pages: list[ChangedPage] = [watched.page for watched in due]
            with self._lock:
                self._started.update(pages)
            await look(changes, due)
            with self._lock:
                self._completed.update(pages)

        monkeypatch.setattr(page_changes.PageChanges, "_look", counted)

    def wait(self, page: ChangedPage) -> None:
        """Wait for three successful looks that began after this call."""
        with self._lock:
            target = self._started[page] + 3

        def looked() -> bool:
            with self._lock:
                return self._completed[page] >= target

        until(looked)


@pytest.fixture
def page_looks(monkeypatch: pytest.MonkeyPatch) -> PageLooks:
    monkeypatch.setattr(page_changes, "LOOK_EVERY", 0.05)
    return PageLooks(monkeypatch)


@pytest.fixture(name="app_options")
def observed_app_options(page_looks: PageLooks) -> dict[str, Any]:
    return _page_change_options()


def heard_since(rpc: Rpc, kind: str) -> Callable[[], bool]:
    """Whether `kind` has reached the client since last asked; every event read is used up."""
    return lambda: any(event["type"] == kind for event in rpc.received())


def told_of(rpc: Rpc, kind: str) -> bool:
    return bool(until(heard_since(rpc, kind)))


def pages_told(rpc: Rpc) -> Callable[[], set[str]]:
    """The pages named by every pages.changed received since last asked."""
    return lambda: {
        page
        for event in rpc.received()
        if event["type"] == "pages.changed"
        for page in event["payload"]["pages"]
    }


async def turns_through_a_look(looks: list[tuple[float, float]]) -> list[float]:
    """When the event loop it runs on came back to it, from now until a look that began after now
    has ended (each look adds when it began and ended to `looks` as it ends)."""
    turns = [time.perf_counter()]
    while not any(began > turns[0] for began, _ in looks):
        assert turns[-1] < turns[0] + HANG_GUARD, "no look began and ended while it was watched"
        await asyncio.sleep(0.005)
        turns.append(time.perf_counter())
    return turns


@pytest.fixture
def slow_first_look(monkeypatch: pytest.MonkeyPatch) -> list[float]:
    """Reading the cards taking a second and a half from the engine's start, and when each read
    of them ended."""
    ended: list[float] = []
    reading = executions.cards_listed

    def slowly(*asked: Any) -> object:
        time.sleep(1.5)
        try:
            return reading(*asked)
        finally:
            ended.append(time.monotonic())

    monkeypatch.setattr(executions, "cards_listed", slowly)
    return ended


@pytest.fixture
def looks_cant_open(monkeypatch: pytest.MonkeyPatch) -> threading.Event:
    """The looks' own connections to the database refused from the engine's start until the
    event returned is set."""
    opens = threading.Event()

    def opened() -> sqlite3.Connection:
        if not opens.is_set():
            raise sqlite3.OperationalError("unable to open database file")
        return open_database()

    monkeypatch.setattr("atlas.api.page_changes.open_database", opened)
    return opens


FROM_THE_DATABASE = {"cards", "documents", "routines", "money", "rolodex", "trail"}


def all_named(rpc: Rpc, pages: set[str]) -> Callable[[], bool]:
    """Whether every one of `pages` was named since the first time asked."""
    named: set[str] = set()

    def check() -> bool:
        named.update(pages_told(rpc)())
        return named >= pages

    return check


def cards_in_every_state(database: sqlite3.Connection, now: float) -> None:
    """Result cards the user discussed, every fifth with an email draft waiting on approval; one
    whose follow-up is still going; one set aside until tomorrow and one whose morning came; and
    one that faded when its day ended."""
    seed.busy_home(database, now=now, cards=10)
    going = seed.result_card(database, 20, now=now, questions=2, steps=2)
    aside = seed.result_card(database, 21, now=now, questions=1, steps=1)
    came = seed.result_card(database, 22, now=now, questions=1, steps=1)
    faded = seed.result_card(database, 23, now=now - 3 * seed.DAY, questions=0, steps=1)
    with transaction(database):
        database.execute(
            "UPDATE tasks SET status='waiting' WHERE id="
            "(SELECT task_id FROM execution_followups WHERE execution_id=? LIMIT 1)",
            (going.id,),
        )
        database.execute(
            "UPDATE execution_cards SET discussion_session_id=NULL WHERE task_id=?", (faded.id,)
        )
    execution_attention.not_now(database, aside.id, now + seed.DAY)
    execution_attention.not_now(database, came.id, now - 60)


# The Rolodex, the calendar and What Atlas did (with Home's Results, which read the same Trail).


@pytest.fixture
def looks_often(monkeypatch: pytest.MonkeyPatch) -> None:
    """The calendar and What Atlas did, each looked at on a slower cadence of its own on the
    engine's clock, which a test holds still, looked at every pass as the rest are."""
    monkeypatch.setattr(page_changes, "CALENDAR_EVERY", 0.0)
    monkeypatch.setattr(page_changes, "TRAIL_EVERY", 0.0)


def named_since(rpc: Rpc, page: str) -> Callable[[], bool]:
    return lambda: page in pages_told(rpc)()


def settled(rpc: Rpc) -> None:
    """Reads every pages.changed until a second and a half passes with none."""
    until(lambda: quiet_for(1.5, pages_told(rpc)))


def person(name: str) -> Change:
    slug = name.lower().replace(" ", "-")
    return Change(
        f"people/{slug}.md",
        f"---\nkind: person\nname: {name}\nhandles: [{slug}@northwind.io]\nupdated: 2026-10-01\n"
        f"---\n\n# {name}\n\nMet at the pilot review.\n\nUncertainties: none.\n",
    )


# The model's health line (model.health), read again with no chat open and no refocus.

MODEL_OFF = "Atlas's AI service is out of credit. That's on our side, not something you did."


def model_noted(at: float) -> None:
    """A background run met a model nobody can call `at` (Unix seconds)."""
    with closing(connect()) as database:
        model_holds.noted(database, MODEL_OFF, cause="out of credit", now=at, raises=False)


def cant_read(*_: object) -> object:
    raise OSError("The index is locked")


ADDRESS = "dana@northwind.io"


def calendar_looked(fake_google: FakeGoogle) -> int:
    return len(fake_google.calendar_reads(ADDRESS))


def with_calendar(rpc: Rpc, browser: TestClient, fake_google: FakeGoogle) -> None:
    """The user's Google calendar connected and looked at since, every word about it read."""
    rpc.event()
    connect_google(rpc, browser, fake_google, ADDRESS)
    until(lambda: calendar_looked(fake_google))
    settled(rpc)


def meeting(clock: MovableClock, title: str) -> Event:
    start = clock.now + timedelta(hours=1)
    return Event(title.lower().replace(" ", "-"), title, start, start + timedelta(hours=1))


def offline_calendar(
    fake_google: FakeGoogle,
) -> Callable[[httpx.Request], Awaitable[httpx.Response]]:
    """Google's answers with its calendar unreachable."""
    answering = fake_google.handle_async_request

    async def offline(request: httpx.Request) -> httpx.Response:
        if "/calendar/v3/" in request.url.path:
            raise httpx.ConnectError("offline", request=request)
        return await answering(request)

    return offline


class Hanging:
    """Google's answers with its calendar slow to answer until `answers` is set, and how many
    calendar reads were asked meanwhile."""

    def __init__(self, fake_google: FakeGoogle) -> None:
        self.asked = 0
        self.answers = threading.Event()
        self._answering = fake_google.handle_async_request

    async def handle_async_request(self, request: httpx.Request) -> httpx.Response:
        if "/calendar/v3/" in request.url.path:
            self.asked += 1
            while not self.answers.is_set():  # noqa: ASYNC110 - set from the test's own thread
                await asyncio.sleep(0.05)
        return await self._answering(request)


def result_went() -> None:
    """An email that went with no card under the user's rule: a Result on Home, in What Atlas
    did. The Trail reads the wall clock, not the engine's (`trail_handlers.list_trail`)."""
    with closing(connect()) as database:
        seed.results_today(database, now=time.time() - 60, count=1)
