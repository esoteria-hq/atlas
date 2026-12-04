"""What the model and the user call the computer whose files Files reads: "Mac" where the Atlas app
on a Mac answers for them, and where the engine's own Device does (a Self-hosted Atlas off a Mac,
docs/adr/2026-12-03-the-engine-reads-files-itself-where-no-mac-app-does.md), that computer by its
platform as the desktop names it: a PC on Windows, a computer on Linux. `atlas serve` says which
as it attaches that Device (`api.engine_device`); every other process keeps "Mac"."""

from collections.abc import Mapping

# What a computer is called, by its platform as the device line names it (`DevicePlatform`).
WORDS: Mapping[str, str] = {"macos": "Mac", "windows": "PC", "linux": "computer"}

# The platform of the computer whose files the engine's own Device reads; None where a Mac app
# answers for them.
_engine_reads_on: str | None = None


def engine_reads_on(platform: str | None) -> None:
    """The engine's own Device answers for the files of a computer on `platform` (as the device
    line names it); None where the Atlas app on a Mac does."""
    global _engine_reads_on
    _engine_reads_on = platform


def on_a_mac() -> bool:
    """Whether the files Files reads are a Mac's, which its Atlas app answers for."""
    return _engine_reads_on is None


def word() -> str:
    """The computer whose files Files reads, as "your …" names it: "Mac", "PC" or "computer"."""
    return "Mac" if _engine_reads_on is None else of(_engine_reads_on)


def of(platform: str) -> str:
    """What a computer on `platform` (as the device line names it) is called."""
    return WORDS.get(platform, "computer")
