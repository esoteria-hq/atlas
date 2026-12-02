"""The outbound watchdog: under a systemd unit with `WatchdogSec=`, a check every so often that the
process can still reach out the way its providers do (a request through a shared provider client),
which pings systemd's watchdog while it can. Through a short failure, and through an outage a fresh
connection shares (the server's own network), it goes on pinging; once only this process has
failed past its grace, it writes every thread's and task's stack to the journal, logs an ERROR
naming how long, and has systemd restart the unit
(docs/adr/2026-11-25-an-atlas-that-cant-reach-out-restarts.md)."""

import asyncio
import contextlib
import faulthandler
import logging
import os
import random
import socket
import sys
import threading
from collections.abc import Awaitable, Callable
from dataclasses import dataclass
from datetime import datetime
from typing import Any, Protocol, TextIO, cast
from urllib.parse import urlsplit

import httpx

from atlas import paths
from atlas.config_file import load, section
from atlas.integrations.google_push_auth import CERTIFICATES
from atlas.integrations.providers import Providers

logger = logging.getLogger(__name__)

# Seconds each probe's request may take, as the Gmail notice's own fetch of this address allows.
PROBE_TIMEOUT = 10.0
# Seconds the fresh connection's probe may take in all, its lookup included, which no socket
# timeout bounds.
FRESH_WITHIN = 30.0
# Seconds past the outage ceiling a profile may wait before it gives up, each drawing its own,
# so that every profile on a server whose network stays down doesn't restart at once.
OUTAGE_SPREAD = 600.0


@dataclass(frozen=True)
class OutboundCheck:
    """config.yaml's `outbound_check:`. Every `every` seconds the check asks `address`; it gives up
    once only this process has failed for `gives_up_after` seconds, or once nothing has reached it
    from here for `outage_gives_up_after`: a restart then may yet clear what a fresh connection
    shares with the shared client (its file descriptors, its process)."""

    address: str = CERTIFICATES
    every: float = 60.0
    gives_up_after: float = 300.0
    outage_gives_up_after: float = 7200.0


def outbound_check() -> OutboundCheck:
    """config.yaml's `outbound_check:`, each field that isn't a positive number of seconds (or
    an address) left at its default."""
    given = section(load(paths.config_file()), "outbound_check")
    default = OutboundCheck()

    def seconds(name: str) -> float:
        value = given.get(name)
        if isinstance(value, int | float) and not isinstance(value, bool) and value > 0:
            return float(value)
        return cast(float, getattr(default, name))

    address = given.get("address")
    return OutboundCheck(
        address=address if isinstance(address, str) and address else default.address,
        every=seconds("every"),
        gives_up_after=seconds("gives_up_after"),
        outage_gives_up_after=seconds("outage_gives_up_after"),
    )


class Systemd(Protocol):
    def ping(self) -> None: ...

    def trigger(self) -> None: ...


class SystemdWatchdog:
    """systemd's watchdog, told over the unit's notify socket (sd_notify(3)'s datagrams)."""

    def __init__(self, where: str) -> None:
        # An abstract socket's name starts with "@", which stands for its leading NUL.
        self._where = "\0" + where[1:] if where.startswith("@") else where

    def ping(self) -> None:
        self._tell(b"WATCHDOG=1")

    def trigger(self) -> None:
        """The unit's watchdog fires now, as though the pings had stopped long enough."""
        self._tell(b"WATCHDOG=trigger")

    def _tell(self, message: bytes) -> None:
        try:
            with socket.socket(socket.AF_UNIX, socket.SOCK_DGRAM) as notify:
                notify.sendto(message, self._where)
        except OSError:
            logger.exception("systemd's notify socket refused %s", message.decode())


def systemd_watchdog() -> SystemdWatchdog | None:
    """systemd's watchdog of this process, or None when no unit with `WatchdogSec=` runs it (a
    developer's engine, a test). systemd hands its watchdog over in these variables
    (sd_watchdog_enabled(3)), the only ones beside ATLAS_HOME and secrets the engine reads."""
    where, every = os.environ.get("NOTIFY_SOCKET"), os.environ.get("WATCHDOG_USEC")
    owner = os.environ.get("WATCHDOG_PID")
    if not where or not every or (owner and owner != str(os.getpid())):
        return None
    return SystemdWatchdog(where)


@dataclass(frozen=True)
class Reaching:
    """The last check reached the address through the shared client."""


@dataclass(frozen=True)
class Failing:
    """Every check since `since` has failed through the shared client; since `alone_since`, while a
    fresh connection reached the address (None: the last one didn't either)."""

    since: float
    alone_since: float | None
    why: str


@dataclass(frozen=True)
class GaveUp:
    """The checks gave up: systemd restarts the unit."""


type Outbound = Reaching | Failing | GaveUp

# Why the shared client or a fresh connection couldn't reach the address; None, it did.
type Probe = Callable[[], Awaitable[str | None]]


def after_check(
    state: Outbound,
    why: str | None,
    fresh_why: str | None,
    now: float,
    check: OutboundCheck,
    outage_after: float,
) -> Outbound:
    """The watchdog's state after a check at `now`: `why` the shared client failed (None: it
    reached out) and `fresh_why` a fresh connection did, asked only when the shared client
    failed; an outage gives up after `outage_after` seconds."""
    if isinstance(state, GaveUp):
        return state
    if why is None:
        return Reaching()
    since = state.since if isinstance(state, Failing) else now
    held = state.alone_since if isinstance(state, Failing) else None
    alone_since = None if fresh_why is not None else (now if held is None else held)
    if (alone_since is not None and now - alone_since >= check.gives_up_after) or (
        now - since >= outage_after
    ):
        return GaveUp()
    return Failing(since, alone_since, why)


class OutboundWatchdog:
    """One check at a time (`check`), each pinging `systemd` unless it gave up. `jitter` (0 to 1)
    places its outage ceiling up to OUTAGE_SPREAD past the configured one."""

    def __init__(
        self,
        systemd: Systemd,
        clock: Callable[[], datetime],
        *,
        shared: Probe,
        fresh: Probe,
        settings: OutboundCheck,
        dump: Callable[[], None] = lambda: dump_stacks(sys.stderr),
        jitter: Callable[[], float] = random.random,
    ) -> None:
        self._systemd, self._clock = systemd, clock
        self._shared, self._fresh = shared, fresh
        self.settings = settings
        self.outage_after = settings.outage_gives_up_after + OUTAGE_SPREAD * jitter()
        self._dump = dump
        self.state: Outbound = Reaching()

    async def check(self) -> None:
        """Ask the address through the shared client, and, when that fails, through a fresh
        connection; then ping systemd, or, the first time the checks give up, dump every stack and
        have systemd restart the unit. Once given up it never pings again."""
        if isinstance(self.state, GaveUp):
            return
        why = await self._shared()
        fresh_why = await self._fresh() if why is not None else None
        now = self._clock().timestamp()
        before = self.state
        self.state = after_check(before, why, fresh_why, now, self.settings, self.outage_after)
        if isinstance(self.state, GaveUp):
            self._give_up(before, why, fresh_why, now)
            return
        _say_change(before, self.state, fresh_why, self.settings.address, now)
        self._systemd.ping()

    def _give_up(
        self, before: Outbound, why: str | None, fresh_why: str | None, now: float
    ) -> None:
        since = before.since if isinstance(before, Failing) else now
        fresh_said = (
            "a fresh connection failed too" if fresh_why else "a fresh connection gets through"
        )
        logger.error(
            "outbound requests to %s have failed for %d s (%s; %s): every thread's and task's "
            "stack follows, then systemd restarts this engine",
            _host(self.settings.address),
            round(now - since),
            why,
            fresh_said,
        )
        self._dump()
        self._systemd.trigger()


def _say_change(
    before: Outbound, after: Outbound, fresh_why: str | None, address: str, now: float
) -> None:
    if isinstance(after, Failing) and not isinstance(before, Failing):
        logger.warning(
            "the outbound check couldn't reach %s through the shared client (%s); %s",
            address,
            after.why,
            "a fresh connection couldn't either" if fresh_why else "a fresh connection could",
        )
    elif isinstance(after, Reaching) and isinstance(before, Failing):
        logger.info(
            "the outbound check reached %s again after %d s", address, round(now - before.since)
        )


def watchdog_for(
    systemd: Systemd, providers: Providers, clock: Callable[[], datetime], settings: OutboundCheck
) -> OutboundWatchdog:
    """The watchdog over the process's providers: its shared probe goes through Google's client,
    the one Google's notices, calendar looks and token refreshes share, or else the client for
    public addresses."""
    google = providers.get("google")
    http = google.http if google is not None else providers.public_http
    return OutboundWatchdog(
        systemd,
        clock,
        shared=lambda: through(http, settings.address),
        fresh=Fresh(settings.address, http),
        settings=settings,
    )


async def through(
    http: httpx.AsyncClient, address: str, *, waits: float = PROBE_TIMEOUT
) -> str | None:
    """Why a GET of `address` through `http` got no answer; None when any answer came."""
    try:
        await http.get(address, timeout=waits)
    except httpx.HTTPError as error:
        return _failed(error, address)
    return None


class Fresh:
    """A GET of `address` on a connection of its own, looked up and made in a thread of its own
    (none of the event loop's pools or its executor), with the proxy and certificates `like` uses
    (the environment's, when it trusts it): a cause every process shares, such as a proxy that
    stopped answering or a missing certificate, then fails both probes and reads as an outage.
    A request that outlives `within` goes on alone; no other starts until it ends."""

    def __init__(
        self,
        address: str,
        like: httpx.AsyncClient,
        *,
        timeout: float = PROBE_TIMEOUT,
        within: float = FRESH_WITHIN,
    ) -> None:
        self._address, self._trust_env = address, like.trust_env
        self._timeout, self._within = timeout, within
        self._asking: threading.Thread | None = None

    async def __call__(self) -> str | None:
        """Why the GET got no answer; None when any answer came."""
        if self._asking is not None and self._asking.is_alive():
            return f"the last fresh connection's request is still waiting, past {self._within:g} s"
        loop = asyncio.get_running_loop()
        answered: asyncio.Future[str | None] = loop.create_future()

        def settle(why: str | None) -> None:
            if not answered.done():
                answered.set_result(why)

        def ask() -> None:
            why = self._get()
            with contextlib.suppress(RuntimeError):  # the event loop closed while it asked
                loop.call_soon_threadsafe(settle, why)

        self._asking = threading.Thread(target=ask, name="outbound-check", daemon=True)
        self._asking.start()
        try:
            return await asyncio.wait_for(answered, self._within)
        except TimeoutError:
            return f"no answer within {self._within:g} s from {_host(self._address)}"

    def _get(self) -> str | None:
        try:
            with httpx.Client(timeout=self._timeout, trust_env=self._trust_env) as client:
                client.get(self._address)
        except httpx.HTTPError as error:
            return _failed(error, self._address)
        return None


# The step of a request each of httpx's errors failed at, most specific first.
_STEPS: tuple[tuple[type[httpx.HTTPError], str], ...] = (
    (httpx.PoolTimeout, "waiting for a free connection"),
    (httpx.ProxyError, "going through the proxy"),
    (httpx.ConnectTimeout, "connecting"),
    (httpx.ConnectError, "connecting"),
    (httpx.WriteTimeout, "sending the request"),
    (httpx.WriteError, "sending the request"),
    (httpx.ReadTimeout, "reading the answer"),
    (httpx.ReadError, "reading the answer"),
    (httpx.RemoteProtocolError, "reading the answer"),
)


def _failed(error: httpx.HTTPError, address: str) -> str:
    """Why a request failed, naming the step and host: a timeout of httpx's carries no message."""
    step = next((step for kind, step in _STEPS if isinstance(error, kind)), "asking")
    said = f": {error}" if str(error) else ""
    return f"{type(error).__name__} {step} to {_host(address)}{said}"


def _host(address: str) -> str:
    return urlsplit(address).hostname or address


def dump_stacks(out: TextIO) -> None:
    """Every thread's Python stack (faulthandler's), then what every asyncio task awaits, outermost
    first, down to where it waits, to `out`."""
    out.flush()
    faulthandler.dump_traceback(file=out, all_threads=True)
    tasks: set[asyncio.Task[Any]] = set()
    with contextlib.suppress(RuntimeError):  # no event loop runs here
        tasks = asyncio.all_tasks()
    for task in tasks:
        out.write(f"Task {task.get_name()} awaits (outermost first):\n")
        out.writelines(f"{line}\n" for line in _awaits(task))
    out.flush()


def _awaits(task: asyncio.Task[Any]) -> list[str]:
    """The task's chain of awaits: a suspended task's own stack (`Task.get_stack`) holds only its
    outermost coroutine's frame."""
    lines: list[str] = []
    awaited: Any = task.get_coro()
    while awaited is not None:
        frame = getattr(awaited, "cr_frame", None) or getattr(awaited, "gi_frame", None)
        if frame is not None:
            code = frame.f_code
            lines.append(f'  File "{code.co_filename}", line {frame.f_lineno}, in {code.co_name}')
        awaited = getattr(awaited, "cr_await", None) or getattr(awaited, "gi_yieldfrom", None)
    return lines


async def keep_watching(
    watchdog: OutboundWatchdog, wait: Callable[[float], Awaitable[None]]
) -> None:
    """A check, then `wait(every)`, for good: the worker's loop, which has no loops' supervisor."""
    while True:
        try:
            await watchdog.check()
        except Exception:
            logger.exception("the outbound check failed; the next one tries again")
        await wait(watchdog.settings.every)
