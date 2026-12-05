"""What the model and the user call the computers whose files Files reads: "Mac" where the Atlas
app on a Mac answers for them, and where the engine's own Device does (a Self-hosted Atlas off a
Mac, docs/adr/2026-12-03-the-engine-reads-files-itself-where-no-mac-app-does.md), that computer by
its platform as the desktop names it: a PC on Windows, a computer on Linux. Beside a Mac app with
Files on, both answer: a call goes to the one its machineId names. `atlas serve` says which as it
attaches that Device (`api.engine_device`), and where the engine reads no files (Esoteria's
server, a Mac) whether a Mac app is the user's: none while every computer remembered is another
(a Windows PC). Every other process keeps "Mac"."""

from collections.abc import Mapping
from dataclasses import dataclass
from typing import Literal

# The machineId of the engine's own Device (`devices.ENGINE_DEVICE_ID`), the computer Atlas runs on.
ENGINE_MACHINE_ID = "engine"
# What a computer is called, by its platform as the device line names it (`DevicePlatform`).
WORDS: Mapping[str, str] = {"macos": "Mac", "windows": "PC", "linux": "computer"}


@dataclass(frozen=True)
class FilesComputers:
    """The computers whose files Files reads: the one the engine's own Device reads, by its
    platform (None: it reads none), and whether a Mac app answers for a Mac's (remembered with
    Files on, awake or asleep); whether a Mac app runs Shell's commands (remembered with Commands
    on); and whether a Windows app is remembered, whatever is switched on there."""

    engine: str | None = None
    mac: bool = True
    commands: bool = True
    windows_app: bool = False


_computers = FilesComputers()


def engine_reads_on(
    platform: str | None,
    *,
    beside_a_mac: bool = False,
    mac_commands: bool = False,
    beside_a_windows_app: bool = False,
) -> None:
    """The engine's own Device answers for the files of a computer on `platform` (as the device
    line names it), `beside_a_mac` app that answers for a Mac's; None where it reads none.
    `mac_commands`: a Mac app runs Shell's commands there. `beside_a_windows_app`: a Windows app
    is remembered on the device line."""
    global _computers
    _computers = FilesComputers(platform, beside_a_mac, mac_commands, beside_a_windows_app)


def commands_on_a_mac() -> bool:
    """Whether a Mac app runs Shell's commands (Commands on), which Shell then tells of."""
    return _computers.commands


def on_a_mac() -> bool:
    """Whether a Mac's files are among those Files reads, which its Atlas app answers for."""
    return _computers.mac


def an_app_records_glances() -> bool:
    """Whether an app that records Glances is the user's: a Mac app (remembered with Files or
    Commands on), or a Windows app, even before Glances is switched on there, since a PC starts
    with it off. Off both, as on Linux, nothing ever records one."""
    return _computers.mac or _computers.commands or _computers.windows_app


def apps_computer() -> Literal["Mac", "PC", "computer"] | None:
    """The computer whose apps Apps drives, as "your …" names it: "Mac" while a Mac app is the
    user's, "PC" while a Windows app is, "computer" while both are; None while neither is (Linux),
    where Apps drives no app."""
    a_mac = _computers.mac or _computers.commands
    if not _computers.windows_app:
        return "Mac" if a_mac else None
    return "computer" if a_mac else "PC"


def apps_word() -> str:
    """The computer whose apps Apps drives (`apps_computer`), "Mac" while no app is the user's."""
    return apps_computer() or "Mac"


def both() -> bool:
    """Whether Files reads a Mac's files and those of the computer Atlas runs on."""
    return _computers.mac and _computers.engine is not None


def said(alone: str, beside: str) -> str:
    """The words naming the computers whose files Files reads: `alone`, its {computer} what the
    one computer is called (`word`), or `beside` while a Mac and the computer Atlas runs on both
    answer."""
    return beside if both() else alone.format(computer=word())


def word() -> str:
    """The computer whose files Files reads, as "your …" names it: "Mac" (a Mac's among them),
    "PC" or "computer"."""
    return "Mac" if on_a_mac() or _computers.engine is None else of(_computers.engine)


def engine_word() -> str:
    """The computer Atlas runs on whose files its own Device reads, as "your …" names it."""
    return of(_computers.engine) if _computers.engine is not None else word()


def named(machine_id: str | None) -> str:
    """The computer a call with `machine_id` goes to, as "your …" names it: the one Atlas runs
    on for `ENGINE_MACHINE_ID`, else a Mac's; with none, "computers" while both answer."""
    if machine_id is None:
        return "computers" if both() else word()
    return engine_word() if machine_id == ENGINE_MACHINE_ID else word()


def of(platform: str) -> str:
    """What a computer on `platform` (as the device line names it) is called."""
    return WORDS.get(platform, "computer")
