"""Devices: which of the user's computers are on the device line now, and asking the right one
(docs/adr/2026-10-10-the-server-asks-the-reps-mac-over-a-line-the-mac-opens.md).
"""

import asyncio
import itertools
import logging
import sqlite3
from collections.abc import Callable, Collection, Mapping
from contextlib import suppress
from dataclasses import dataclass, field
from datetime import UTC, datetime, timedelta
from typing import Any, Literal, Protocol

from atlas import authority, config, files_computer, time_zones
from atlas.connector_tiles import mac_app_tile
from atlas.devices import local_folders
from atlas.devices.screen_leases import ScreenLeases
from atlas.store import devices as stored

logger = logging.getLogger(__name__)

type JsonObject = dict[str, Any]
# What a Device's line says: its hello, a switch of what is on there, the user using it, its end.
type LineSaid = Literal["hello", "connectors", "active", "gone"]
type DeviceKind = Literal["desktop", "node"]

# Each app as the user knows it.
CONNECTOR_NAMES: Mapping[str, str] = {
    "apple_notes": "Apple Notes",
    "imessage": "iMessage",
    "mac_files": "Files",
    "mac_commands": "Commands",
    "mac_apps": "Apps",
    "mac_screen_control": "Full-screen control",
    "mac_contacts": "Contacts",
    "apple_mail": "Mail",
    "obsidian": "Obsidian",
    "mac_glances": "Glances",
}

# docs/adr/2026-12-03-the-engine-reads-files-itself-where-no-mac-app-does.md
ENGINE_DEVICE_ID = files_computer.ENGINE_MACHINE_ID


class Line(Protocol):
    """One Device's open line, as the API holds it."""

    async def ask(self, method: str, params: JsonObject) -> JsonObject:
        """The Device's answer. Raises Refused for its refusal and LineLost if the line closes
        first."""
        ...


class LineLost(Exception):
    """The line closed before the Device answered; `reached` is False only when the line was
    closed before the ask was sent, so it can't have gone out."""

    def __init__(self, *, reached: bool = True) -> None:
        super().__init__()
        self.reached = reached


class Refused(RuntimeError):
    """The Device didn't do the ask; `message` says why in the user's words. Raised by
    `Devices.ask`, it names the Device that refused."""

    def __init__(
        self, code: str, message: str, *, device_id: str = "", device_name: str = ""
    ) -> None:
        super().__init__(message)
        self.code = code
        self.message = message
        self.device_id = device_id
        self.device_name = device_name


class NotAnswered(RuntimeError):
    """No Device answered; the message says why in plain words. `asked` is whether the ask reached
    one (it may have done it) or never left the engine; `stopped`, whether the user pressed Stop;
    `away`, whether the Device is set up for it but asleep, gone or silent, rather than not set up
    or switched off."""

    def __init__(
        self, message: str, *, asked: bool, stopped: bool = False, away: bool = False
    ) -> None:
        super().__init__(message)
        self.asked = asked
        self.stopped = stopped
        self.away = away


@dataclass(frozen=True)
class Answered:
    """What a Device answered, and which Device it was."""

    device_id: str
    device_name: str
    result: JsonObject


@dataclass
class OnTheLine:
    """A Device on the line now; the API keeps it to say what changes."""

    device_id: str
    name: str
    platform: str
    connectors: frozenset[str]
    line: Line
    # Higher is more recent: the user used this Device after those with lower values.
    recency: int = field(default=0)
    # With Files on, the folders of it macOS lets Atlas open now; None when its Atlas doesn't say.
    files_open: frozenset[str] | None = None
    # When its open folders last changed on this line (None: not since its hello).
    files_changed_at: datetime | None = None
    # Whether this is a full desktop app ("desktop") or a headless `atlas node` worker ("node").
    kind: DeviceKind = "desktop"
    signed_in_as: str | None = None


# Why a press no longer holds its Mac, as the card it left waiting says.
LINE_CHANGED = "The connection to this Mac changed. Check the app before starting a new request."
PRESS_REPLACED = "You started another request before answering this one."
PRESS_WITHDRAWN = "This Mac was locked, asleep or signed out, or Atlas restarted there, first."
PRESS_EXPIRED = "This waited too long to still be about what was on the screen. Ask again."


@dataclass(frozen=True)
class PressWindow:
    """Withdraw app access once the press no longer holds its Mac, even when it lacks a named
    window. `apps_lost` takes its task, when and why."""

    identity: tuple[int, int, str, str, str] | None
    apps_lost: Callable[[str, float, str], None]


@dataclass(frozen=True)
class _Press:
    task_id: str
    desktop: OnTheLine
    expires: datetime
    blocked_apps: tuple[str, ...]
    window: PressWindow | None


class Devices:
    def __init__(
        self,
        database: sqlite3.Connection,
        clock: Callable[[], datetime] = lambda: datetime.now(UTC),
    ) -> None:
        self._database = database
        self._clock = clock
        self._on_line: list[OnTheLine] = []
        self._order = itertools.count(1)
        self._used: dict[str, int] = {}
        self._quiet: set[str] = set()
        self.screen_leases = ScreenLeases(clock=clock)
        # The live presses by task: at most one on each desktop.
        self._presses: dict[str, _Press] = {}

    def _press_target(self, device_id: str | None, signed_in_as: str | None) -> OnTheLine | None:
        if not device_id:
            return None
        desktop = next((d for d in self.connected_desktops() if d.device_id == device_id), None)
        if desktop is None or desktop.platform != "macos" or desktop.signed_in_as != signed_in_as:
            return None
        return desktop

    def bind_press(
        self,
        task_id: str,
        *,
        device_id: str | None,
        signed_in_as: str | None,
        blocked_apps: tuple[str, ...],
        window: PressWindow | None = None,
    ) -> None:
        """Pin a readable press to its live desktop line. A later press on that desktop replaces it;
        one on another desktop, or from a client that supplies none, leaves it be."""
        previous = self._presses.pop(task_id, None)
        desktop = self._press_target(device_id, signed_in_as)
        if desktop is None or (previous is not None and previous.desktop is not desktop):
            if previous is not None:
                self._let_go([previous], PRESS_REPLACED if not device_id else LINE_CHANGED)
            return
        self._let_go([p for p in self._presses.values() if p.desktop is desktop], PRESS_REPLACED)
        self._presses[task_id] = _Press(
            task_id, desktop, self._clock() + timedelta(minutes=10), blocked_apps, window
        )

    def _let_go(self, presses: list[_Press], why: str) -> None:
        """These hold their Mac no longer, so nothing they asked waits for an answer."""
        for press in presses:
            self._presses.pop(press.task_id, None)
            if press.window:
                press.window.apps_lost(press.task_id, self._clock().timestamp(), why)

    def release_press(self, owner: PressWindow, why: str = LINE_CHANGED) -> None:
        """The capsule let go of its press, or its socket closed. A newer press may have the very
        same window and Mac."""
        self._let_go([p for p in self._presses.values() if p.window is owner], why)

    def expire_presses(self) -> None:
        now = self._clock()
        self._let_go([p for p in self._presses.values() if now >= p.expires], PRESS_EXPIRED)

    def _lost_apps(self, device: OnTheLine) -> None:
        """An older socket closing after a redial cannot revoke the replacement's press."""
        self._let_go([p for p in self._presses.values() if p.desktop is device], LINE_CHANGED)

    def compose_window(self, task_id: str) -> tuple[int, int, str, str, str] | None:
        """PID, window, bundle, name and title from a press, scoped to its still-live line."""
        press = self._presses.get(task_id)
        if (
            not press
            or not press.window
            or not press.window.identity
            or not self.compose_device(task_id)
        ):
            return None
        _, _, bundle, app, _ = press.window.identity
        if not self.compose_device(task_id, app=app) or not self.compose_device(
            task_id, app=bundle
        ):
            return None
        return press.window.identity

    def compose_device(self, task_id: str, *, app: str = "") -> OnTheLine | None:
        """A grant may resume this press, but a disconnect, redial or abort ends control."""
        press = self._presses.get(task_id)
        if (
            press is None
            or self._clock() >= press.expires
            or self.screen_leases.aborted_reason(task_id)
            or app.strip().lower().startswith(press.blocked_apps)
            or not any(d is press.desktop for d in self._on_line)
        ):
            return None
        return press.desktop

    def attach(
        self,
        device_id: str,
        *,
        name: str,
        platform: str,
        connectors: Collection[str],
        line: Line,
        files_open: Collection[str] | None = None,
        kind: DeviceKind = "desktop",
    ) -> OnTheLine:
        """A Device opened the line; one already on it by the same id is replaced. A fresh line
        is no longer quiet."""
        used = self._used.setdefault(device_id, next(self._order))
        self._quiet.discard(device_id)
        owned = _owned(device_id, platform, connectors)
        device = OnTheLine(
            device_id, name, platform, owned, line, used, _folders(files_open), kind=kind
        )
        for old in self._on_line:
            if old.device_id == device_id:
                self._lost_apps(old)
        self._on_line = [d for d in self._on_line if d.device_id != device_id] + [device]
        self._remember(device)
        return device

    def signed_in(self, device: OnTheLine, signed_in_as: str | None) -> None:
        """The gateway Device the line came through (None: the shared key, or no gateway)."""
        device.signed_in_as = signed_in_as
        stored.signed_in(self._database, device.device_id, signed_in_as)

    def switched(
        self,
        device: OnTheLine,
        connectors: Collection[str],
        files_open: Collection[str] | None = None,
    ) -> None:
        before = device.connectors
        device.connectors = _owned(device.device_id, device.platform, connectors)
        if "mac_apps" in before and "mac_apps" not in device.connectors:
            self._lost_apps(device)
        if "mac_screen_control" in before and "mac_screen_control" not in device.connectors:
            self.screen_leases.device_lost(device.device_id, reason="switched_off")
        folders = _folders(files_open)
        if device.files_open is not None and folders != device.files_open:
            device.files_changed_at = self._clock()
        device.files_open = folders
        self._remember(device)

    def zoned(self, device: OnTheLine, timezone: str) -> None:
        """The Device's clock is in `timezone`. The user's time zone moves to it only when this
        Device's own zone changed, so a computer left at home never pulls the user back from
        abroad. A name of no zone is logged and left."""
        current = time_zones.current_name(timezone)
        if current is None:
            logger.warning("%s said a time zone Atlas doesn't know: %r", device.name, timezone[:64])
            return
        if stored.zone_moved(
            self._database, device.device_id, current, now=self._clock().timestamp()
        ):
            config.save_rep_timezone(current)

    def route_switched(self, device: OnTheLine, on: bool) -> None:
        """The Device says the cloud computer's browsing goes through it (`on`), or doesn't."""
        stored.mac_route_switched(self._database, device.device_id, on)

    def signed_out(self, device: OnTheLine) -> None:
        """The Device's line closed as signed out (1008): the gateway signed it out, or on a
        self-hosted engine Sign out ended the token it came in on. It carries the Mac route no
        more, until its hello, once it signs in again, says the switch again."""
        stored.mac_route_switched(self._database, device.device_id, False)

    def mac_route_on(self) -> bool:
        """Whether the user switched the Mac route on for any of their Devices still signed in,
        on the line now or not: a Device signed out (`signed_out`, or forgotten) doesn't count."""
        return stored.mac_route_on(self._database)

    def active(self, device: OnTheLine) -> None:
        """The user is using the Device: it is the one used last, and no longer quiet."""
        device.recency = self._used[device.device_id] = next(self._order)
        self._quiet.discard(device.device_id)
        self._remember(device)

    def detach(self, device: OnTheLine) -> None:
        """The Device's line closed; a newer line from the same Device stays."""
        self._on_line = [d for d in self._on_line if d is not device]
        self._lost_apps(device)
        if not any(d.device_id == device.device_id for d in self._on_line):
            self.screen_leases.device_lost(device.device_id, reason="disconnect")

    def on_line(self) -> frozenset[str]:
        """The ids of the Devices on the line now."""
        return frozenset(device.device_id for device in self._on_line)

    def switched_on(self, connector: str) -> list[OnTheLine]:
        """The Devices on the line now with `connector` switched on, the one the user used last
        first, but any that took an ask and never answered it last until they answer one, the
        user uses them or they redial."""
        on = (d for d in self._on_line if connector in d.connectors)
        return sorted(on, key=lambda d: (d.device_id in self._quiet, -d.recency))

    def desktop_apps(self) -> list[OnTheLine]:
        """Connected desktop app Devices on the line now (never the engine's own Device or
        headless `atlas node` workers): a Mac app with `mac_files` switched on, or any
        Windows/Linux desktop app, in recency order."""
        apps = (
            d
            for d in self._on_line
            if d.device_id != ENGINE_DEVICE_ID
            and d.kind != "node"
            and (d.platform != "macos" or "mac_files" in d.connectors)
        )
        return sorted(apps, key=lambda d: (d.device_id in self._quiet, -d.recency))

    def connected_desktops(self) -> list[OnTheLine]:
        """All connected Atlas desktop app Devices on the line now (never the engine's own Device
        or headless `atlas node` workers), regardless of connector switches, in recency order."""
        apps = (d for d in self._on_line if d.device_id != ENGINE_DEVICE_ID and d.kind != "node")
        return sorted(apps, key=lambda d: (d.device_id in self._quiet, -d.recency))

    def connected_code_devices(self) -> list[OnTheLine]:
        """All connected remote Devices (desktop apps and headless `atlas node` workers) with
        `mac_commands` enabled, in recency order."""
        nodes = (
            d
            for d in self._on_line
            if d.device_id != ENGINE_DEVICE_ID and "mac_commands" in d.connectors
        )
        return sorted(nodes, key=lambda d: (d.device_id in self._quiet, -d.recency))

    async def ask_any_desktop(
        self,
        method: str,
        params: JsonObject,
        *,
        within_s: float,
        stopped: asyncio.Event | None = None,
    ) -> Answered:
        """Ask any connected Atlas desktop app a built-in read-only method (such as rendering an
        offscreen Canvas preview), trying each awake desktop in recency order."""
        candidates = self.connected_desktops()
        if not candidates:
            raise NotAnswered(
                "No Atlas desktop app is connected right now to render this Canvas.",
                asked=False,
                away=True,
            )
        first: NotAnswered | None = None
        for device in candidates:
            try:
                return await self._ask(device, method, params, within_s, stopped)
            except NotAnswered as error:
                if error.stopped:
                    raise
                first = first or error
        assert first is not None
        raise first

    def files_open(self) -> list[OnTheLine]:
        """The Devices on the line now with Files switched on and a folder of it open to Atlas, in
        `switched_on`'s order; a Device whose Atlas doesn't say which are open counts as open."""
        return [d for d in self.switched_on("mac_files") if d.files_open is None or d.files_open]

    def files_changing(self, within: timedelta) -> bool:
        """Whether the open folders of a Mac on the line with Files on changed less than `within`
        ago: the user may still be allowing them one after another, as macOS asks for each."""
        now = self._clock()
        return any(
            d.files_changed_at is not None and now - d.files_changed_at < within
            for d in self.switched_on("mac_files")
        )

    async def ask(
        self,
        connector: str,
        method: str,
        params: JsonObject,
        *,
        within_s: float,
        stopped: asyncio.Event | None = None,
        device_id: str | None = None,
        changes: bool = True,
        any_switch: bool = False,
    ) -> Answered:
        """Ask the Device with `connector` switched on that the user used last (or only the Device
        named by `device_id`, with `any_switch` whatever is switched on there: a coding job's
        Stop, which the Mac takes with Commands off), waiting `within_s` seconds. An ask
        `changes` something unless the caller says it is a read (`changes=False`), and goes on to
        the next Device only from one it never reached: one that took it and went quiet may have
        done it. A read goes on to the next awake Device when one goes quiet or away. Raises
        Refused for a refusal, NotAnswered when none answered."""
        first: NotAnswered | None = None
        for device in self._candidates(connector, device_id, any_switch=any_switch):
            try:
                return await self._ask(device, method, params, within_s, stopped)
            except NotAnswered as error:
                if error.stopped:
                    raise
                if changes and error.asked:
                    if device_id is None:
                        raise self._awake_too(error, connector) from None
                    raise
                first = first or error
        assert first is not None
        raise first

    def _awake_too(self, error: NotAnswered, connector: str) -> NotAnswered:
        awake = [d.name for d in self.switched_on(connector) if d.device_id not in self._quiet]
        if not awake:
            return error
        names = " and ".join(dict.fromkeys(awake))
        verb = "is" if len(set(awake)) == 1 else "are"
        return NotAnswered(
            f"{error} {names} {verb} awake too: asked again, it goes there.",
            asked=True,
            away=error.away,
        )

    async def _ask(
        self,
        device: OnTheLine,
        method: str,
        params: JsonObject,
        within_s: float,
        stopped: asyncio.Event | None,
    ) -> Answered:
        async def dispatch() -> JsonObject:
            # Stop can run between scheduling this task and its first turn on the loop.
            if stopped is not None and stopped.is_set():
                raise NotAnswered(
                    f"Stopped before asking {device.name}.", asked=False, stopped=True
                )
            # The scheduled task inherits the tool's dispatch guards. Revalidate here
            # so a revoked grant cannot survive the yield between approval and this ask.
            if method.startswith("apps."):
                authority.check_research()
            return await device.line.ask(method, params)

        try:
            result = await _within(dispatch(), within_s, stopped)
        except LineLost as lost:
            if not lost.reached:
                raise NotAnswered(
                    f"{device.name} went away before it was asked: it may have gone to sleep.",
                    asked=False,
                    away=True,
                ) from None
            self._quiet.add(device.device_id)
            raise NotAnswered(
                f"{device.name} went away before it answered: it may have gone to sleep.",
                asked=True,
                away=True,
            ) from None
        except TimeoutError:
            self._quiet.add(device.device_id)
            raise NotAnswered(
                f"{device.name} didn't answer within {within_s:g} seconds.", asked=True, away=True
            ) from None
        except _Stopped:
            raise NotAnswered(
                f"Stopped waiting on {device.name}.", asked=True, stopped=True
            ) from None
        except Refused as refused:
            self._quiet.discard(device.device_id)
            raise Refused(
                refused.code, refused.message, device_id=device.device_id, device_name=device.name
            ) from None
        self._quiet.discard(device.device_id)
        return Answered(device.device_id, device.name, result)

    @property
    def database(self) -> sqlite3.Connection:
        """The profile's database, where every Device that opened the line is remembered."""
        return self._database

    def now(self) -> float:
        """The engine's clock, as Unix seconds."""
        return self._clock().timestamp()

    def unreachable(self, connector: str, device_id: str | None = None) -> str:
        """Why no Device with `connector` switched on (only the one `device_id` names, when
        given) can be asked now, in plain words: asleep or Atlas closed there, switched off, or
        never set up; empty when one can."""
        try:
            self._candidates(connector, device_id)
        except NotAnswered as error:
            return str(error)
        return ""

    def _candidates(
        self, connector: str, device_id: str | None, *, any_switch: bool = False
    ) -> list[OnTheLine]:
        app = CONNECTOR_NAMES.get(connector, connector)
        if device_id is not None:
            called = self.called(device_id, connector)
            named = [called] if called is not None else []
            if named and named[0].device_id == ENGINE_DEVICE_ID:
                self._nothing_to_read_here(connector)
            if not named:
                name = stored.name_of(self._database, device_id)
                if name is None and not files_computer.on_a_mac():
                    raise NotAnswered(self._no_such_machine(device_id), asked=False)
                name = name or "The user's Mac"
                raise NotAnswered(
                    f"{name} isn't reachable right now: it may be asleep, or Atlas isn't running"
                    " on it.",
                    asked=False,
                    away=True,
                )
            if connector not in named[0].connectors and not any_switch:
                raise NotAnswered(
                    f"{app} isn't switched on for {named[0].name}. They can switch it on in Atlas"
                    f" on that computer: {mac_app_tile(app)}.",
                    asked=False,
                )
            return named
        on = self.switched_on(connector)
        if on:
            return on
        self._nothing_to_read_here(connector)
        remembered = stored.with_connector(self._database, connector)
        if not remembered:
            if connector == "obsidian":
                raise NotAnswered(
                    "Connect Obsidian on the user's computer under Connectors and choose a vault.",
                    asked=False,
                )
            raise NotAnswered(
                f"{app} isn't switched on for any of the user's computers. They can switch it on"
                f" in Atlas on their computer: {mac_app_tile(app)}.",
                asked=False,
            )
        names = " or ".join(dict.fromkeys(device.name for device in remembered))
        raise NotAnswered(
            f"{app} is switched on for {names}, which isn't reachable right now: it may be"
            " asleep, or Atlas isn't running on it.",
            asked=False,
            away=True,
        )

    def called(self, named: str, connector: str) -> OnTheLine | None:
        """The Device on the line `named` names: by its id, else by its name, as ListMachines
        labels it (a model passes the label for the id): the one Device so named, or the one of
        them with `connector` switched on. A computer's app and the engine's own Device on it
        share its host name."""
        by_id = next((d for d in self._on_line if d.device_id == named), None)
        if by_id is not None:
            return by_id
        so_named = [d for d in self._on_line if d.name.casefold() == named.strip().casefold()]
        if len(so_named) > 1:
            so_named = [d for d in so_named if connector in d.connectors]
        return so_named[0] if len(so_named) == 1 else None

    def _no_such_machine(self, machine: str) -> str:
        ids = "; ".join(f"{d.name}'s is {d.device_id}" for d in self._on_line)
        if not ids:
            return (
                f"{machine} is no machineId of the user's computers, and none of them is on the"
                " line now: Atlas may not be running there."
            )
        return (
            f"{machine} is no machineId of the user's computers. {ids}: pass that as machineId,"
            " or leave machineId out."
        )

    def _nothing_to_read_here(self, connector: str) -> None:
        own = next((d for d in self._on_line if d.device_id == ENGINE_DEVICE_ID), None)
        if connector == "mac_files" and own is not None and connector not in own.connectors:
            raise NotAnswered(local_folders.nothing_to_read(own.name, own.platform), asked=False)

    def _remember(self, device: OnTheLine) -> None:
        stored.seen(
            self._database,
            device.device_id,
            name=device.name,
            platform=device.platform,
            connectors=device.connectors,
            now=self._clock().timestamp(),
        )


def _owned(device_id: str, platform: str, connectors: Collection[str]) -> frozenset[str]:
    if platform == "macos" or device_id == ENGINE_DEVICE_ID:
        return frozenset(connectors)
    return frozenset(connectors) - {"mac_files"}


def _folders(files_open: Collection[str] | None) -> frozenset[str] | None:
    return None if files_open is None else frozenset(files_open)


class _Stopped(Exception):
    pass


async def _cancel_and_wait(task: asyncio.Task[Any]) -> None:
    if task.done():
        with suppress(asyncio.CancelledError, Exception):
            task.result()
        return
    current = asyncio.current_task()
    cancels = current.cancelling() if current is not None else 0
    task.cancel()
    with suppress(Exception):
        try:
            await task
        except asyncio.CancelledError:
            if current is not None and current.cancelling() > cancels:
                raise


async def _within(asking: Any, seconds: float, stopped: asyncio.Event | None) -> JsonObject:
    task: asyncio.Task[JsonObject] = asyncio.ensure_future(asking)
    waits: set[asyncio.Future[Any]] = {task}
    stop = asyncio.ensure_future(stopped.wait()) if stopped is not None else None
    if stop is not None:
        waits.add(stop)
    done: set[asyncio.Future[Any]] = set()
    try:
        done, _ = await asyncio.wait(waits, timeout=seconds, return_when=asyncio.FIRST_COMPLETED)
    finally:
        if stop is not None:
            stop.cancel()
        if task not in done:
            await _cancel_and_wait(task)
    if task in done:
        return task.result()
    if stop is not None and stop in done:
        raise _Stopped
    raise TimeoutError
