"""Devices: which of the rep's computers are on the device line now, and asking the right one
(docs/adr/2026-10-10-the-server-asks-the-reps-mac-over-a-line-the-mac-opens.md).

An ask goes to a Device with the connector switched on, the one the rep used last first, and
waits for its answer for a time limit, until the line closes or until the rep presses Stop; a
Device that goes quiet or away hands a read to the next one awake. An ask that may change
something is handed on only by a Device it never reached: one that took it and went quiet may
have done it; it then names the other Devices awake, and since a Device that took an ask and
never answered goes last in line until it answers one, the user uses it or it redials, the same
action asked again goes to one of them. A Device that redials keeps its place in the user's use:
only the user using it moves it up. Every Device that opened the line is remembered in the
profile, so "switched on nowhere" and "switched on but asleep" read apart, with the zone its clock
was last in: the user's time zone follows the Device whose own zone changed last; and with
whether the cloud computer's browsing goes through it, so a Mac route switched on reads apart
from one no Mac carries now.
"""

import asyncio
import itertools
import logging
import sqlite3
from collections.abc import Callable, Collection, Mapping
from dataclasses import dataclass, field
from datetime import UTC, datetime, timedelta
from typing import Any, Literal, Protocol

from atlas import config, files_computer, time_zones
from atlas.connector_tiles import mac_app_tile
from atlas.devices import local_folders
from atlas.store import devices as stored

logger = logging.getLogger(__name__)

type JsonObject = dict[str, Any]
# What a Device's line says, as those who listen to it hear it: its hello, a switch of what is on
# there (a folder of Files included), the rep using it, its line closing.
type LineSaid = Literal["hello", "connectors", "active", "gone"]

# Each app as the rep knows it; Files is the rep's files in the Mac's Desktop, Documents, Downloads
# and iCloud Drive; Commands is read-only commands in a sealed box on the Mac; Apps is apps on the
# computer driven through the Helper; Glances is the text of what the user looks at on the Mac.
CONNECTOR_NAMES: Mapping[str, str] = {
    "apple_notes": "Apple Notes",
    "imessage": "iMessage",
    "mac_files": "Files",
    "mac_commands": "Commands",
    "mac_apps": "Apps",
    "mac_contacts": "Contacts",
    "apple_mail": "Mail",
    "obsidian": "Obsidian",
    "mac_glances": "Glances",
}

# The engine's own Device: Files on the computer the engine runs on, where no Mac app answers for
# them (`api.engine_files`). A computer's files have one owner, the Atlas app on a Mac and the
# engine's own Device anywhere else, so an app on any other platform never answers for Files
# (docs/adr/2026-12-03-the-engine-reads-files-itself-where-no-mac-app-does.md).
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


class Refused(Exception):
    """The Device didn't do the ask; `message` says why in the rep's words. Raised by
    `Devices.ask`, it names the Device that refused."""

    def __init__(
        self, code: str, message: str, *, device_id: str = "", device_name: str = ""
    ) -> None:
        super().__init__(message)
        self.code = code
        self.message = message
        self.device_id = device_id
        self.device_name = device_name


class NotAnswered(Exception):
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
    # Higher is more recent: the rep used this Device after those with lower values.
    recency: int = field(default=0)
    # With Files on, the folders of it macOS lets Atlas open now; None when its Atlas doesn't say.
    files_open: frozenset[str] | None = None
    # When its open folders last changed on this line (None: not since its hello).
    files_changed_at: datetime | None = None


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
        # Each Device's place in the rep's use, kept across its lines.
        self._used: dict[str, int] = {}
        # Devices that took an ask and never answered: last in line until they answer one, the
        # user uses them or they redial.
        self._quiet: set[str] = set()

    def attach(
        self,
        device_id: str,
        *,
        name: str,
        platform: str,
        connectors: Collection[str],
        line: Line,
        files_open: Collection[str] | None = None,
    ) -> OnTheLine:
        """A Device opened the line; one already on it by the same id is replaced. A fresh line
        is no longer quiet."""
        used = self._used.setdefault(device_id, next(self._order))
        self._quiet.discard(device_id)
        owned = _owned(device_id, platform, connectors)
        device = OnTheLine(device_id, name, platform, owned, line, used, _folders(files_open))
        self._on_line = [d for d in self._on_line if d.device_id != device_id] + [device]
        self._remember(device)
        return device

    def signed_in(self, device: OnTheLine, signed_in_as: str | None) -> None:
        """The gateway Device the line came through (None: the shared key, or no gateway)."""
        stored.signed_in(self._database, device.device_id, signed_in_as)

    def switched(
        self,
        device: OnTheLine,
        connectors: Collection[str],
        files_open: Collection[str] | None = None,
    ) -> None:
        device.connectors = _owned(device.device_id, device.platform, connectors)
        folders = _folders(files_open)
        if device.files_open is not None and folders != device.files_open:
            device.files_changed_at = self._clock()
        device.files_open = folders
        self._remember(device)

    def zoned(self, device: OnTheLine, timezone: str) -> None:
        """The Device's clock is in `timezone`. The rep's time zone moves to it only when this
        Device's own zone changed, its first zone included, so a computer left at home, still
        saying home, never pulls the rep back from abroad. A name of no zone is logged and left."""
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
        """The gateway signed the Device out: it carries the Mac route no more, until its hello,
        once it signs in again, says the switch again."""
        stored.mac_route_switched(self._database, device.device_id, False)

    def mac_route_on(self) -> bool:
        """Whether the user switched the Mac route on for any of their Devices still signed in,
        on the line now or not: a Device signed out (its line ended by the gateway, or forgotten)
        doesn't count."""
        return stored.mac_route_on(self._database)

    def active(self, device: OnTheLine) -> None:
        """The user is using the Device: it is the one used last, and no longer quiet."""
        device.recency = self._used[device.device_id] = next(self._order)
        self._quiet.discard(device.device_id)
        self._remember(device)

    def detach(self, device: OnTheLine) -> None:
        """The Device's line closed; a newer line from the same Device stays."""
        self._on_line = [d for d in self._on_line if d is not device]

    def on_line(self) -> frozenset[str]:
        """The ids of the Devices on the line now."""
        return frozenset(device.device_id for device in self._on_line)

    def switched_on(self, connector: str) -> list[OnTheLine]:
        """The Devices on the line now with `connector` switched on, the one the user used last
        first, but any that took an ask and never answered it last until they answer one, the
        user uses them or they redial."""
        on = (d for d in self._on_line if connector in d.connectors)
        return sorted(on, key=lambda d: (d.device_id in self._quiet, -d.recency))

    def files_open(self) -> list[OnTheLine]:
        """The Devices on the line now with Files switched on and a folder of it open to Atlas, in
        `switched_on`'s order: a Device whose Atlas doesn't say which are open counts as open, as
        before it could say. Work Atlas starts on its own reads the Mac's documents only there."""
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
        """`error`, naming the other Devices awake with `connector`, where the ask goes next."""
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
        try:
            result = await _within(device.line.ask(method, params), within_s, stopped)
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
        """The Devices to ask in turn. Raises NotAnswered, saying why, when there are none."""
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
                # A tool names a computer by the id ListMachines gives, whatever is on there.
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
        """Why no Device has the machineId `machine`, naming those on the line and their ids."""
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
        """Raises NotAnswered, saying where to switch Files on where the engine runs, when its own
        Device is on the line with nothing to read for `connector`."""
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
    """`connectors`, less Files on a Device that doesn't own its computer's files: an app on a
    computer that isn't a Mac, whose files the engine's own Device answers for."""
    if platform == "macos" or device_id == ENGINE_DEVICE_ID:
        return frozenset(connectors)
    return frozenset(connectors) - {"mac_files"}


def _folders(files_open: Collection[str] | None) -> frozenset[str] | None:
    return None if files_open is None else frozenset(files_open)


class _Stopped(Exception):
    pass


async def _within(asking: Any, seconds: float, stopped: asyncio.Event | None) -> JsonObject:
    """The ask's answer, unless the time runs out (TimeoutError) or Stop is pressed first."""
    task: asyncio.Task[JsonObject] = asyncio.ensure_future(asking)
    waits: set[asyncio.Future[Any]] = {task}
    stop = asyncio.ensure_future(stopped.wait()) if stopped is not None else None
    if stop is not None:
        waits.add(stop)
    try:
        done, _ = await asyncio.wait(waits, timeout=seconds, return_when=asyncio.FIRST_COMPLETED)
    finally:
        if stop is not None:
            stop.cancel()
    if task in done:
        return task.result()
    task.cancel()
    if stop is not None and stop in done:
        raise _Stopped
    raise TimeoutError
