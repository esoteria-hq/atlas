"""pages.changed, routines.changed and connections.changed (`PROFILE_EVENTS`): a loop of the
engine's own (`api.own_work`, `page_changes`) that looks at what each page shows and tells every
client when it moved since the last look, and names to each client as it connects the pages it may
follow (docs/adr/2026-11-10-the-engine-tells-the-desktop-what-changed.md). It looks while a client
is connected, and once as the engine starts. What the database alone answers is read on a thread
of the loop's own, off the event loop: on a busy profile the cards took seconds to build, and every
chat reply, socket and request waited behind each look. Such a page is read again only once the
database or the Rolodex's folder changed since its last read, or a minute passed: read every
second, a busy profile's cards kept its engine at 50-100% CPU, and its calls to Google missed
their deadlines (ESO-601). Each cadence's pages are looked at on a loop of their own, so a provider
slow to answer holds back neither the other pages nor the pass loop's work."""

import asyncio
import logging
import math
import sqlite3
from collections.abc import Awaitable, Callable, Sequence
from concurrent.futures import ThreadPoolExecutor
from contextlib import closing, suppress
from dataclasses import dataclass
from datetime import UTC, datetime, timedelta
from functools import partial
from typing import TYPE_CHECKING

from pydantic import BaseModel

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
from atlas.store import briefs, chat_list
from atlas.store import financial as financial_store
from atlas.store import rolodex_pages as rolodex_page_store
from atlas.store.db import open_database

if TYPE_CHECKING:
    from atlas.api.approval_cards import ApprovalDesk

logger = logging.getLogger(__name__)

# What changes whenever the database (its `data_version`) or the Rolodex's folder (its head) does.
type _Stamp = tuple[int, str | None]


@dataclass(frozen=True)
class _LastRead:
    """A page's last readable read: the stamp taken before it (None when it couldn't be told),
    the engine's time it began its look, and the time it rests until (`RESTING`)."""

    stamp: _Stamp | None
    at: float
    rests_until: float


# Seconds between passes, each of which looks at the pages due: a page catches up within about
# this long. The pages with a slower cadence of their own below come due on the engine's clock.
LOOK_EVERY = 1.0
# How many chats the desktop's chat list reads (session.list's default).
CHATS_LISTED = SessionListParams().limit
# Seconds between looks at the chat list: about 25 ms a look on a profile of 300 chats of 400
# messages, most of it each listed chat's first message and last reply, too much for every
# second; as often as the desktop reads the chats' marks.
CHATS_EVERY = 3.0
# Seconds between looks at What Atlas did, whose read merges every record Atlas kept (about half a
# second on a year's busy profile), too much for every second.
TRAIL_EVERY = 10.0
# Seconds between looks at the calendar, read live from Google or Microsoft: as often as the
# desktop read it before the engine followed it.
CALENDAR_EVERY = 30.0
# Seconds a provider has to answer a look before it counts as not read: a look waits on nothing
# without an end.
PROVIDER_WITHIN = 10.0
# Seconds on the engine's clock after which a page the database answers is read again though
# neither the database nor the Rolodex's folder changed: what the time of day alone changes (a
# card fading at its day's end, a new month's money) is told within it.
STILL_EVERY = 60.0
# A page whose read took a while rests this many times as long before its next read, however
# often the database changes, so each page's reads take at most a tenth of the engine's time: a
# busy profile's cards (about 0.4 s a read) are read at most every 4 s, a small profile's every
# look.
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
    """What a look reads with: a connection as a request's would be, so each page is read by the
    handler that answers it."""

    database: sqlite3.Connection
    agent: Agent
    accounts: PageAccounts


@dataclass(frozen=True)
class _Stored:
    """A page the database (and the Rolodex's folder) alone answers: `read` on the loop's own
    thread through a read-only connection of its own, so its read writes nothing. `settle` is what
    the page's own read writes first, written on the event loop with the engine's connection just
    before (Documents publishes the briefs whose runs wrote them). `every_look` is a page read at
    every look, as it also reads what the engine holds in memory (the Rolodex's first fill, which
    Mac is connected); every other is read again only once the database or the Rolodex's folder
    changed, or `STILL_EVERY` passed."""

    read: Callable[[_Looking], object]
    settle: Callable[[sqlite3.Connection], object] | None = None
    every_look: bool = False


@dataclass(frozen=True)
class _Served:
    """A page the engine's live services answer (a sign-in's problem kept in memory, the key
    file), asked on the event loop. `ready` is what its ask reads that the database alone answers
    and is kept between asks, brought up to date first on the loop's own thread (the connectors'
    whys, `connectors.app_days`)."""

    ask: Callable[[_Looking], object]
    ready: Callable[[_Looking], object] | None = None


@dataclass(frozen=True)
class _Provided:
    """A page read live from a provider, asked on the event loop within `PROVIDER_WITHIN`
    seconds, and only while a client is connected, its first look too."""

    ask: Callable[[_Looking], Awaitable[object]]


@dataclass(frozen=True)
class _Watched:
    """A page followed in pages.changed, watched exactly as its reads answer, so nothing it shows
    changes unseen and the desktop may stop asking for it; `event` is its own event, which older
    desktops read the page again on (routines.changed, connections.changed)."""

    page: ChangedPage
    shows: _Stored | _Served | _Provided
    event: BaseModel | None = None


@dataclass(frozen=True)
class _Looks:
    """Pages looked at together, one look at a time, on a loop of their own: once `every()`
    seconds have passed on the engine's clock since the last look (read as it looks, so a test may
    change it), at most once a pass."""

    pages: tuple[_Watched, ...]
    every: Callable[[], float]


def _cards(looking: _Looking) -> object:
    """The Atlas cards as execution.list answers the desktop's read (each card's newest exchange of
    its discussion, and how many earlier messages it left out); a card fading at its day's end
    changes them."""
    return executions.cards_listed(
        looking, ExecutionListParams(discussion="newest", followups="live")
    )


def _documents(looking: _Looking) -> object:
    return brief_handlers.documents_listed(looking.database, looking.accounts.clock())


def _routines(looking: _Looking) -> object:
    """The routines as routine.list answers the desktop's read (each run's words once, a finished
    run's only its start), built without the memory a read starts, so a look writes nothing."""
    return routines.routines_shown(looking, RoutineListParams(run_results=False, run_words="start"))


def _upcoming(looking: _Looking) -> object:
    """What routine.upcoming's answer rests on, its calendar's live answer aside: the meetings
    Atlas keeps for the days ahead, which the calendar's own look keeps up to date, Atlas's
    brief settings, and the routines' runs to come (`routine_upcoming.rests_on`)."""
    return routine_upcoming.rests_on(looking.database, looking.accounts.clock())


def _connections(looking: _Looking) -> object:
    database, accounts = looking.database, looking.accounts
    # An own app's return address is the socket's, the same at every read, so a look leaves it out.
    now, providers = accounts.clock().timestamp(), accounts.providers
    return (
        connector_list(database, providers, now=now, own_app_return=""),
        connection_list(database, providers, accounts.sign_ins),
    )


def _whys(looking: _Looking) -> object:
    return app_days(looking.database, now=looking.accounts.clock().timestamp())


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
    """Everything the Rolodex's page list (rolodex.pages) shows: the folder, which every change
    to a page or a deal moves to a new commit, and how far the first fill has read. The list
    itself takes a third of a second to build on a full Rolodex, too much for every second."""
    return (
        rolodex_page_store.head(),
        rolodex_pages.first_fill_shown(looking.database, looking.accounts.devices),
    )


def _model(looking: _Looking) -> object:
    """The model problem as model.health answers it: raised or cleared, never a retry, which
    changes nothing it reports."""
    return model_health.reported(looking.database, atlas_key=looking.agent.atlas_key)


def _browser(_looking: _Looking) -> object:
    """Why Atlas's Chrome can't start, as browser.health answers it: its installer and its
    service's refusals change it beside the database, so it is read at every look."""
    return browser_health.reported()


async def _calendar(looking: _Looking) -> object:
    """The calendar as calendar.list answers this month wherever the desktop is
    (`_month_anywhere`), its problem reading the provider included, which the page draws."""
    accounts = looking.accounts
    start, end = _month_anywhere(accounts.clock())
    using = Using(looking.database, accounts.providers, accounts.clock)
    return await calendar.listing(using, CalendarListParams(start=start, end=end))


def _month_anywhere(now: datetime) -> tuple[datetime, datetime]:
    """From this month's start in the zone furthest east to the next month's start in the zone
    furthest west: every window the desktop follows (this month, a day in it) lies inside, in
    whatever zone the desktop is."""
    reach = timedelta(hours=14)
    first, last = (now - reach).astimezone(UTC), (now + reach).astimezone(UTC)
    start = datetime(first.year, first.month, 1, tzinfo=UTC) - reach
    end = datetime(last.year + last.month // 12, last.month % 12 + 1, 1, tzinfo=UTC) + reach
    return start, end


def _chats(looking: _Looking) -> object:
    """The user's chat list as session.list answers the desktop's read: a chat Atlas said
    something in by itself (a Comeback, a card's wake, a job's news) moves up in it, though no
    mark the rail reads changed."""
    return chat_list.list_chat_sessions(looking.database, limit=CHATS_LISTED)


def _trail(looking: _Looking) -> object:
    """What Atlas did's newest page and every page of Home's Results, as trail.list answers each
    and as the desktop reads them (Home reads every page of the unseen Results,
    `home-results.ts`), from one merge of the Trail."""
    return trail_answers(
        looking.database,
        [TrailListParams()],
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
                _Served(_connections, ready=_whys),
                event=ConnectionsChangedPayload(),
            ),
            _Watched("money", _Stored(_money)),
            _Watched("rolodex", _Stored(_rolodex, every_look=True)),
            _Watched("model", _Stored(_model)),
            _Watched("browser", _Stored(_browser, every_look=True)),
        ),
        # Every pass.
        lambda: 0.0,
    ),
    _Looks((_Watched("calendar", _Provided(_calendar)),), lambda: CALENDAR_EVERY),
    _Looks((_Watched("trail", _Stored(_trail)),), lambda: TRAIL_EVERY),
    _Looks((_Watched("chats", _Stored(_chats)),), lambda: CHATS_EVERY),
)
_FOLLOWED: list[ChangedPage] = [watched.page for looks in _LOOKS for watched in looks.pages]
# The pages looked at as the engine starts, whether or not a client is connected.
_AT_START = {
    watched.page
    for looks in _LOOKS
    for watched in looks.pages
    if not isinstance(watched.shows, _Provided)
}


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
        # What each page showed at its last readable look; the pages whose last look couldn't
        # read them; and every page looked at so far.
        self._seen: dict[ChangedPage, object] = {}
        self._unread: set[ChangedPage] = set()
        self._looked: set[ChangedPage] = set()
        # The one thread the stored pages are read on, and, read there alone, the connection that
        # tells whether the database changed (`_stamp`) and each stored page's stamp and time at
        # its last readable read.
        self._reader = ThreadPoolExecutor(max_workers=1, thread_name_prefix="page-changes")
        self._versions: sqlite3.Connection | None = None
        self._read_at: dict[ChangedPage, _LastRead] = {}
        sessions.first_tell(self._first_word)

    async def follow(self) -> None:
        """Each cadence's looks, on loops of their own, for as long as the engine runs."""
        async with asyncio.TaskGroup() as looks:
            for each in _LOOKS:
                looks.create_task(self._keep_looking(each))

    async def close(self) -> None:
        """Ends the loop's thread once any look still reading ends."""
        await asyncio.to_thread(self._reader.shutdown)
        if self._versions is not None:
            self._versions.close()

    def _first_word(self) -> PagesChangedPayload | None:
        """Every page followed, once the pages looked at as the engine starts each had a look: a
        client reading a page before the look it starts from could miss a change between them. A
        client connected sooner hears it then (`_look`)."""
        return PagesChangedPayload(pages=_FOLLOWED) if self._looked >= _AT_START else None

    async def _keep_looking(self, looks: _Looks) -> None:
        """`looks`' pages looked at whenever their cadence came round on the engine's clock,
        checked every `LOOK_EVERY` seconds: only while a client is connected, but for a first look
        as the engine starts (a change meanwhile is told at the next look). A look that breaks is
        logged."""
        last = -math.inf
        while True:
            due = [
                watched
                for watched in looks.pages
                if self._sessions.has_clients
                or (watched.page in _AT_START and watched.page not in self._looked)
            ]
            now = self._looking.accounts.clock().timestamp()
            # A clock set back would otherwise hold the next look until it caught up.
            if due and (now - last >= looks.every() or now < last):
                last = now
                try:
                    await self._look(due)
                except Exception:
                    logger.exception("Looking at the pages failed; the next look tries again")
            passed()
            await asyncio.sleep(LOOK_EVERY)  # noqa: TID251 - a fixed-interval poll; tests count its looks

    async def _look(self, due: Sequence[_Watched]) -> None:
        """The stored pages read and compared on the loop's own thread; the others asked on the
        event loop."""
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
        readies = [s.ready for _, s in asked if isinstance(s, _Served) and s.ready is not None]
        if readies:
            await asyncio.get_running_loop().run_in_executor(self._reader, self._ready, readies)
        for page, shows in asked:
            if self._moved(page, await self._asked(page, shows)):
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
        """On the loop's own thread: the pages of `stored` that moved since their last look, read
        through a read-only connection opened for this look alone: a statement a failed read left
        unfinished would hold a kept connection to what the database was."""
        clock = self._looking.accounts.clock
        # Taken before the reads, so a change made while they read is read at the next look.
        stamp, now = self._stamp(), clock().timestamp()
        due: list[tuple[ChangedPage, _Stored]] = [
            (page, shows) for page, shows in stored if not self._waits(page, shows, stamp, now)
        ]
        if not due:
            return []
        database = _tried("open the database to look at the pages", _read_only)
        if isinstance(database, _Unread):
            for page, _ in due:
                self._read_at.pop(page, None)
                self._moved(page, _UNREAD)
            return []
        moved: list[ChangedPage] = []
        with closing(database):
            own = _Looking(database, self._looking.agent, self._looking.accounts)
            for page, shows in due:
                began = clock().timestamp()
                shown = _tried(f"look at what {page} shows", partial(shows.read, own))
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
        """Whether `page` isn't read this look: it rests after its last read (`RESTING`), or it
        can't have moved since: it reads nothing held in memory, neither the database nor the
        Rolodex's folder changed, and less than `STILL_EVERY` passed on the engine's clock. A
        clock set back reads it again."""
        last = self._read_at.get(page)
        if last is None or now < last.at:
            return False
        return now < last.rests_until or (
            not shows.every_look
            and stamp is not None
            and last.stamp == stamp
            and now - last.at < STILL_EVERY
        )

    def _stamp(self) -> _Stamp | None:
        """On the loop's own thread: what changes whenever the database or the Rolodex's folder
        does, read through a connection kept for this alone (SQLite's `data_version` moves for
        another connection's commit, in this process or another); None when it can't be read,
        and every page is read."""
        try:
            if self._versions is None:
                self._versions = _read_only()
            (version,) = self._versions.execute("PRAGMA data_version").fetchone()
            return int(version), rolodex_page_store.head()
        except Exception:
            logger.exception("Couldn't tell whether the database changed; every page is read")
            if self._versions is not None:
                with suppress(sqlite3.Error):
                    self._versions.close()
                self._versions = None
            return None

    def _ready(self, readies: list[Callable[[_Looking], object]]) -> None:
        """On the loop's own thread: what the served pages' asks keep, brought up to date through
        a read-only connection opened for this alone."""
        database = _tried("open the database to ready the pages", _read_only)
        if isinstance(database, _Unread):
            return
        with closing(database):
            own = _Looking(database, self._looking.agent, self._looking.accounts)
            for ready in readies:
                _tried("ready what a page shows", partial(ready, own))

    async def _asked(self, page: ChangedPage, shows: _Served | _Provided) -> object:
        """What `page` shows now, asked on the event loop; `_UNREAD` when asking failed or a
        provider didn't answer in time, which is logged."""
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
        """Whether `shown` is told: it differs from what `page` showed at its last readable look,
        or a look since couldn't read it. Kept as its last."""
        if isinstance(shown, _Unread):
            self._unread.add(page)
            return False
        before = self._seen.get(page, _UNREAD)
        self._seen[page] = shown
        if page in self._unread:
            self._unread.discard(page)
            return True
        return not isinstance(before, _Unread) and before != shown


class _Unread:
    """A page that couldn't be read this look: told neither way, and its next readable look
    told."""


_UNREAD = _Unread()


def _read_only() -> sqlite3.Connection:
    database = open_database()
    database.execute("PRAGMA query_only=ON")
    return database


def _tried[T](doing: str, attempt: Callable[[], T]) -> T | _Unread:
    """What `attempt` answers; `_UNREAD` when it failed, which is logged as what it was doing."""
    try:
        return attempt()
    except Exception:
        logger.exception("Couldn't %s", doing)
        return _UNREAD
