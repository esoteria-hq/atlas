"""pages.changed, routines.changed and connections.changed: the engine says what pages moved.

See docs/adr/2026-11-10-the-engine-tells-the-desktop-what-changed.md."""

import asyncio
import logging
import math
import sqlite3
from collections.abc import Awaitable, Callable, Sequence
from concurrent.futures import ThreadPoolExecutor
from contextlib import suppress
from dataclasses import dataclass
from datetime import UTC, datetime, timedelta
from functools import partial
from typing import TYPE_CHECKING

from pydantic import BaseModel

from atlas import paths
from atlas.api import (
    brief_handlers,
    browser_health,
    calendar,
    executions,
    financial,
    model_health,
    rolodex_pages,
    routine_upcoming,
    routines,
)
from atlas.api.background_loops import passed
from atlas.api.connections import connection_list
from atlas.api.connectors import app_days, connector_list
from atlas.api.contracts.connections import ConnectionsChangedPayload
from atlas.api.contracts.executions import ExecutionListParams
from atlas.api.contracts.meetings import CalendarListParams
from atlas.api.contracts.page_changes import ChangedPage, PagesChangedPayload
from atlas.api.contracts.routines import RoutineListParams, RoutinesChangedPayload
from atlas.api.contracts.stored_sessions import SessionListParams
from atlas.api.contracts.trail import TrailListParams
from atlas.api.live_sessions import LiveSessions
from atlas.api.month_worth import tally_of, this_month
from atlas.api.sign_ins import SignIns
from atlas.api.trail_handlers import trail_answers
from atlas.connections.reach import Using
from atlas.devices.devices import Devices
from atlas.harness.agent import Agent, Clock
from atlas.integrations.cloud_computer import CloudComputer
from atlas.integrations.providers import Providers
from atlas.store import briefs, chat_list, glances
from atlas.store import financial as financial_store
from atlas.store import rolodex_pages as rolodex_page_store
from atlas.store.db import open_database

if TYPE_CHECKING:
    from atlas.api.approval_cards import ApprovalDesk

logger = logging.getLogger(__name__)

type _DbVersion = tuple[int, int]
type _Stamp = tuple[_DbVersion, str | None, tuple[bool, bool] | None]


@dataclass(frozen=True)
class _LastRead:
    stamp: object
    at: float
    rests_until: float


# Seconds between passes, each of which looks at the pages due.
LOOK_EVERY = 1.0
# How many chats the desktop's chat list reads (session.list's default).
CHATS_LISTED = SessionListParams().limit
# Seconds between looks at the chat list.
CHATS_EVERY = 3.0
# Seconds between looks at What Atlas did.
TRAIL_EVERY = 10.0
# Seconds between looks at the calendar, read live from Google or Microsoft.
CALENDAR_EVERY = 30.0
# Seconds a provider has to answer a look before it counts as not read: a look waits on nothing
# without an end.
PROVIDER_WITHIN = 10.0
# Seconds on the engine's clock after which a page the database answers is read again though
# neither the database nor the Rolodex's folder changed: what the time of day alone changes (a
# card fading at its day's end, a new month's money) is told within it.
STILL_EVERY = 60.0
# A page whose read took a while rests this many times as long before its next read.
RESTING = 9.0


@dataclass(frozen=True)
class PageAccounts:
    """The engine's services the pages' reads take, as a request's accounts hold them."""

    clock: Clock
    cloud_computer: CloudComputer | None
    desk: "ApprovalDesk"
    providers: Providers
    sign_ins: SignIns
    devices: Devices | None = None


@dataclass(frozen=True)
class _Looking:
    database: sqlite3.Connection
    agent: Agent
    accounts: PageAccounts


@dataclass(frozen=True)
class _Stored:
    read: Callable[[_Looking], object]
    settle: Callable[[sqlite3.Connection], object] | None = None
    every_look: bool = False


@dataclass(frozen=True)
class _Served:
    ask: Callable[[_Looking], object]
    ready: Callable[[_Looking], object] | None = None
    stamp: Callable[[PageAccounts, _DbVersion | None], object] | None = None


@dataclass(frozen=True)
class _Provided:
    ask: Callable[[_Looking], Awaitable[object]]


@dataclass(frozen=True)
class _Watched:
    page: ChangedPage
    shows: _Stored | _Served | _Provided
    event: BaseModel | None = None


@dataclass(frozen=True)
class _Looks:
    pages: tuple[_Watched, ...]
    every: Callable[[], float]


def _cards(looking: _Looking) -> object:
    return executions.cards_listed(
        looking, ExecutionListParams(discussion="newest", followups="live")
    )


def _documents(looking: _Looking) -> object:
    return brief_handlers.documents_listed(looking.database, looking.accounts.clock())


def _routines(looking: _Looking) -> object:
    return routines.routines_shown(looking, RoutineListParams(run_results=False, run_words="start"))


def _upcoming(looking: _Looking) -> object:
    """What routine.upcoming's answer rests on, its calendar's live answer aside: the meetings
    Atlas keeps for the days ahead, which the calendar's own look keeps up to date, Atlas's
    brief settings, and the routines' runs to come (`routine_upcoming.rests_on`)."""
    return routine_upcoming.rests_on(looking.database, looking.accounts.clock())


def _connections(looking: _Looking) -> object:
    database, accounts = looking.database, looking.accounts
    now, providers = accounts.clock().timestamp(), accounts.providers
    return (
        connector_list(database, providers, now=now, own_app_return=""),
        connection_list(database, providers, accounts.sign_ins),
    )


def _whys(looking: _Looking) -> object:
    return app_days(looking.database, now=looking.accounts.clock().timestamp())


def _config_bytes() -> bytes | None:
    try:
        return paths.config_file().read_bytes()
    except OSError:
        return None


def _connections_stamp(accounts: PageAccounts, data_version: _DbVersion | None) -> object:
    if data_version is None:
        return None
    return (
        data_version,
        accounts.providers.revision,
        accounts.sign_ins.problem,
        glances.deletes(),
        _config_bytes(),
    )


def _money(looking: _Looking) -> object:
    """This month's figures, as Home's money line and the month's tally read them, and the area
    each benefit is placed in, which with them gives each area page's: Atlas placing a chat moves
    an area's money and not the month's. Each area's own figures would take six times as long."""
    month = this_month(None, looking.accounts.clock().timestamp())
    database = looking.database
    return (
        financial.summary_of(database, month),
        tally_of(database, month),
        financial_store.placed(database),
    )


def _rolodex(looking: _Looking) -> object:
    return (
        rolodex_page_store.head(),
        rolodex_pages.first_fill_shown(looking.database, looking.accounts.devices),
    )


def _model(looking: _Looking) -> object:
    return model_health.reported(
        looking.database,
        atlas_key=looking.agent.atlas_key,
        now=looking.accounts.clock().timestamp(),
    )


def _browser(_looking: _Looking) -> object:
    return browser_health.reported()


async def _calendar(looking: _Looking) -> object:
    accounts = looking.accounts
    start, end = _month_anywhere(accounts.clock())
    using = Using(looking.database, accounts.providers, accounts.clock)
    return await calendar.listing(using, CalendarListParams(start=start, end=end))


def _month_anywhere(now: datetime) -> tuple[datetime, datetime]:
    reach = timedelta(hours=14)
    first, last = (now - reach).astimezone(UTC), (now + reach).astimezone(UTC)
    start = datetime(first.year, first.month, 1, tzinfo=UTC) - reach
    end = datetime(last.year + last.month // 12, last.month % 12 + 1, 1, tzinfo=UTC) + reach
    return start, end


def _chats(looking: _Looking) -> object:
    return chat_list.list_chat_sessions(looking.database, limit=CHATS_LISTED)


def _trail(looking: _Looking) -> object:
    return trail_answers(
        looking.database,
        [TrailListParams()],
        now=looking.accounts.clock().timestamp(),
        every_page_of=[TrailListParams(unseen_results=True)],
    )


_LOOKS = (
    _Looks(
        (
            _Watched("cards", _Stored(_cards)),
            _Watched("documents", _Stored(_documents, settle=briefs.publish)),
            _Watched("routines", _Stored(_routines), event=RoutinesChangedPayload()),
            _Watched("upcoming", _Stored(_upcoming)),
            _Watched(
                "connections",
                _Served(_connections, ready=_whys, stamp=_connections_stamp),
                event=ConnectionsChangedPayload(),
            ),
            _Watched("money", _Stored(_money)),
            _Watched("rolodex", _Stored(_rolodex)),
            _Watched("model", _Stored(_model)),
            _Watched("browser", _Stored(_browser, every_look=True)),
        ),
        lambda: 0.0,
    ),
    _Looks((_Watched("calendar", _Provided(_calendar)),), lambda: CALENDAR_EVERY),
    _Looks((_Watched("trail", _Stored(_trail)),), lambda: TRAIL_EVERY),
    _Looks((_Watched("chats", _Stored(_chats)),), lambda: CHATS_EVERY),
)
_FOLLOWED: list[ChangedPage] = [watched.page for looks in _LOOKS for watched in looks.pages]
_AT_START = {
    watched.page
    for looks in _LOOKS
    for watched in looks.pages
    if not isinstance(watched.shows, _Provided)
}


class _Unread: ...


_UNREAD = _Unread()


class PageChanges:
    """Tells every client of `sessions` when a watched page changed, and each client connecting
    every page watched, first, once the engine has looked at them. A page's first readable look is
    where it starts: nothing is told for it. A look that can't read a page keeps what it showed
    before, and its next readable look is told, since a client may have read it failing
    meanwhile."""

    def __init__(
        self,
        database: sqlite3.Connection,
        sessions: LiveSessions,
        *,
        agent: Agent,
        accounts: PageAccounts,
        connection_changed: Callable[[], None] = lambda: None,
    ) -> None:
        self._connection_changed = connection_changed
        self._looking = _Looking(database, agent, accounts)
        self._sessions = sessions
        self._seen: dict[ChangedPage, object] = {}
        self._unread: set[ChangedPage] = set()
        self._looked: set[ChangedPage] = set()
        self._reader = ThreadPoolExecutor(max_workers=1, thread_name_prefix="page-changes")
        self._reader_db: sqlite3.Connection | None = None
        self._reader_epoch = 0
        self._last_data_version: _DbVersion | None = None
        self._read_at: dict[ChangedPage, _LastRead] = {}
        self._served_at: dict[ChangedPage, _LastRead] = {}
        sessions.first_tell(self._first_word)

    async def follow(self) -> None:
        """Each cadence's looks, on loops of their own, for as long as the engine runs."""
        async with asyncio.TaskGroup() as looks:
            for each in _LOOKS:
                looks.create_task(self._keep_looking(each))

    async def close(self) -> None:
        """Ends the loop's thread once any look still reading ends."""
        await asyncio.to_thread(self._reader.shutdown)
        if self._reader_db is not None:
            self._reader_db.close()

    def _first_word(self) -> PagesChangedPayload | None:
        return PagesChangedPayload(pages=_FOLLOWED) if self._looked >= _AT_START else None

    async def _keep_looking(self, looks: _Looks) -> None:
        last = -math.inf
        while True:
            due = [
                watched
                for watched in looks.pages
                if self._sessions.has_clients
                or (watched.page in _AT_START and watched.page not in self._looked)
            ]
            now = self._looking.accounts.clock().timestamp()
            if due and (now - last >= looks.every() or now < last):
                last = now
                try:
                    await self._look(due)
                except Exception:
                    logger.exception("Looking at the pages failed; the next look tries again")
            passed()
            await asyncio.sleep(LOOK_EVERY)  # noqa: TID251 - a fixed-interval poll; tests count its looks

    async def _look(self, due: Sequence[_Watched]) -> None:
        stored: list[tuple[ChangedPage, _Stored]] = []
        asked: list[tuple[ChangedPage, _Served | _Provided]] = []
        for watched in due:
            shows = watched.shows
            if isinstance(shows, _Stored):
                stored.append((watched.page, shows))
            else:
                asked.append((watched.page, shows))
        for page, shows in stored:
            if (settle := shows.settle) is not None:
                _tried(f"settle what {page} shows", partial(settle, self._looking.database))
        moved = (
            set(await asyncio.get_running_loop().run_in_executor(self._reader, self._read, stored))
            if stored
            else set[ChangedPage]()
        )
        served_due: list[tuple[ChangedPage, _Served | _Provided, object, float]] = []
        clock = self._looking.accounts.clock
        for page, shows in asked:
            if isinstance(shows, _Served) and shows.stamp is not None:
                now = clock().timestamp()
                served_stamp = shows.stamp(self._looking.accounts, self._last_data_version)
                if self._served_waits(page, served_stamp, now):
                    continue
                served_due.append((page, shows, served_stamp, now))
            else:
                served_due.append((page, shows, None, clock().timestamp()))
        readies = [s.ready for _, s, _, _ in served_due if isinstance(s, _Served) and s.ready]
        if readies:
            await asyncio.get_running_loop().run_in_executor(self._reader, self._ready, readies)
        for page, shows, served_stamp, now in served_due:
            began = clock().timestamp()
            shown = await self._asked(page, shows)
            ended = clock().timestamp()
            if isinstance(shows, _Served) and shows.stamp is not None:
                if isinstance(shown, _Unread):
                    self._served_at.pop(page, None)
                else:
                    rest = max(0.0, ended - began) * RESTING
                    self._served_at[page] = _LastRead(served_stamp, now, ended + rest)
            if self._moved(page, shown):
                moved.add(page)
        starting = not self._looked.issuperset(_AT_START)
        self._looked.update(watched.page for watched in due)
        if starting and (first := self._first_word()) is not None:
            self._sessions.tell_every_client(first)
        changed = [watched for looks in _LOOKS for watched in looks.pages if watched.page in moved]
        for watched in changed:
            if watched.page == "connections":
                self._connection_changed()
            if watched.event is not None:
                self._sessions.tell_every_client(watched.event)
        if changed:
            self._sessions.tell_every_client(
                PagesChangedPayload(pages=[watched.page for watched in changed])
            )

    def _read(self, stored: list[tuple[ChangedPage, _Stored]]) -> list[ChangedPage]:
        clock = self._looking.accounts.clock
        stamp, now = self._stamp(), clock().timestamp()
        due: list[tuple[ChangedPage, _Stored]] = [
            (page, shows) for page, shows in stored if not self._waits(page, shows, stamp, now)
        ]
        if not due:
            return []
        moved: list[ChangedPage] = []
        for page, shows in due:
            database = _tried("open the database to look at the pages", self._reader_database)
            if isinstance(database, _Unread):
                self._read_at.pop(page, None)
                self._moved(page, _UNREAD)
                continue
            own = _Looking(database, self._looking.agent, self._looking.accounts)
            began = clock().timestamp()
            shown = self._tried_read(f"look at what {page} shows", partial(shows.read, own))
            ended = clock().timestamp()
            if isinstance(shown, _Unread):
                self._read_at.pop(page, None)
            else:
                rest = max(0.0, ended - began) * RESTING
                self._read_at[page] = _LastRead(stamp, now, ended + rest)
            if self._moved(page, shown):
                moved.append(page)
        return moved

    def _waits(self, page: ChangedPage, shows: _Stored, stamp: _Stamp | None, now: float) -> bool:
        last = self._read_at.get(page)
        if last is None or now < last.at:
            return False
        return now < last.rests_until or (
            not shows.every_look
            and stamp is not None
            and last.stamp == stamp
            and now - last.at < STILL_EVERY
        )

    def _served_waits(self, page: ChangedPage, stamp: object, now: float) -> bool:
        last = self._served_at.get(page)
        if last is None or now < last.at:
            return False
        return now < last.rests_until or (
            stamp is not None and last.stamp == stamp and now - last.at < STILL_EVERY
        )

    def _reader_database(self) -> sqlite3.Connection:
        if self._reader_db is None:
            self._reader_db = _read_only()
        return self._reader_db

    def _drop_reader_database(self) -> None:
        if self._reader_db is not None:
            with suppress(sqlite3.Error):
                self._reader_db.close()
            self._reader_db = None
        self._reader_epoch += 1
        self._read_at.clear()
        self._served_at.clear()
        self._last_data_version = None

    def _tried_read[T](self, doing: str, attempt: Callable[[], T]) -> T | _Unread:
        try:
            return attempt()
        except sqlite3.Error:
            logger.exception("Couldn't %s", doing)
            self._drop_reader_database()
            return _UNREAD
        except Exception:
            logger.exception("Couldn't %s", doing)
            return _UNREAD

    def _stamp(self) -> _Stamp | None:
        try:
            (version,) = self._reader_database().execute("PRAGMA data_version").fetchone()
            data_version = (self._reader_epoch, int(version))
            self._last_data_version = data_version
        except Exception:
            logger.exception("Couldn't tell whether the database changed; every page is read")
            self._drop_reader_database()
            return None
        try:
            head = rolodex_page_store.head()
        except Exception:
            logger.exception("Couldn't tell whether the Rolodex changed; every page is read")
            return None
        devices = self._looking.accounts.devices
        mac_sources = (
            (bool(devices.switched_on("imessage")), bool(devices.files_open()))
            if devices is not None
            else None
        )
        return data_version, head, mac_sources

    def _ready(self, readies: list[Callable[[_Looking], object]]) -> None:
        for ready in readies:
            database = _tried("open the database to ready the pages", self._reader_database)
            if isinstance(database, _Unread):
                continue
            own = _Looking(database, self._looking.agent, self._looking.accounts)
            self._tried_read("ready what a page shows", partial(ready, own))

    async def _asked(self, page: ChangedPage, shows: _Served | _Provided) -> object:
        if isinstance(shows, _Served):
            return _tried(f"look at what {page} shows", partial(shows.ask, self._looking))
        try:
            return await asyncio.wait_for(shows.ask(self._looking), PROVIDER_WITHIN)
        except TimeoutError:
            logger.warning("%s didn't answer a look within %s s", page, PROVIDER_WITHIN)
        except Exception:
            logger.exception("Couldn't look at what %s shows", page)
        return _UNREAD

    def _moved(self, page: ChangedPage, shown: object) -> bool:
        if isinstance(shown, _Unread):
            self._unread.add(page)
            return False
        before = self._seen.get(page, _UNREAD)
        self._seen[page] = shown
        if page in self._unread:
            self._unread.discard(page)
            return True
        return not isinstance(before, _Unread) and before != shown


def _read_only() -> sqlite3.Connection:
    database = open_database()
    database.execute("PRAGMA query_only=ON")
    return database


def _tried[T](doing: str, attempt: Callable[[], T]) -> T | _Unread:
    try:
        return attempt()
    except Exception:
        logger.exception("Couldn't %s", doing)
        return _UNREAD
