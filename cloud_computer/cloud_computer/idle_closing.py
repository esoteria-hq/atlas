"""When an idle task browser is closed to its page note: after 30 idle minutes, or after 5 while
the machine runs low on memory, at most 5 a check. It is the rule for idle screens
(`docs/specs/2026-10-29-park-idle-browsers.md`).

On the user's own computer (`ON_THIS_COMPUTER`) Atlas's Chrome gives back more: a task's Chrome
closes at the first check after its run lets go of the browser, any other after 10 idle minutes,
and a closed one's caches go with it; its profile, and so what sites keep there, stays
(docs/adr/2026-12-01-atlas-chrome-gives-its-memory-back-when-its-work-ends.md)."""

import asyncio
from collections.abc import Awaitable, Callable
from dataclasses import dataclass, field
from pathlib import Path

MEMINFO = Path("/proc/meminfo")
PRESSURE = Path("/proc/pressure/memory")
# Low memory: under this share of memory available, or tasks stalled waiting for memory for over
# this share of the last ten seconds.
_AVAILABLE_UNDER = 0.15
_STALLED_OVER = 10.0


def memory_is_low(meminfo: Path = MEMINFO, pressure: Path = PRESSURE) -> bool:
    """Whether memory runs low: MemAvailable under 15% of MemTotal, or the kernel's memory
    pressure (`some avg10`) over 10%. A reading that can't be made (not Linux, no pressure
    accounting) reads as not low."""
    return _available_share(meminfo) < _AVAILABLE_UNDER or _stalled(pressure) > _STALLED_OVER


def _available_share(meminfo: Path) -> float:
    try:
        fields = dict(
            line.split(":", 1) for line in meminfo.read_text().splitlines() if ":" in line
        )
        return int(fields["MemAvailable"].split()[0]) / int(fields["MemTotal"].split()[0])
    except (OSError, KeyError, ValueError, IndexError, ZeroDivisionError):
        return 1.0


def _stalled(pressure: Path) -> float:
    try:
        some = next(line for line in pressure.read_text().splitlines() if line.startswith("some"))
        return float(dict(part.split("=", 1) for part in some.split()[1:])["avg10"])
    except (OSError, StopIteration, KeyError, ValueError):
        return 0.0


async def _a_minute() -> None:
    await asyncio.sleep(60)


@dataclass(frozen=True)
class IdleClosing:
    after: float = 30 * 60
    after_when_low: float = 5 * 60
    at_most: int = 5
    # A task browser whose run let go of it closes at the next check, however recently used.
    when_its_run_ends: bool = False
    # A closed task browser's caches are deleted at once, not when its Chrome next starts.
    drops_caches: bool = False
    memory_low: Callable[[], bool] = field(default=memory_is_low)
    # Awaited before each check.
    between_checks: Callable[[], Awaitable[None]] = field(default=_a_minute)


ON_THIS_COMPUTER = IdleClosing(after=10 * 60, when_its_run_ends=True, drops_caches=True)
