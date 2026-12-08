"""When an idle task browser is closed to its page note: after 30 idle minutes, or after 5 while
the machine runs low on memory, at most 5 a check. It is the rule for idle screens
(`docs/specs/2026-10-29-park-idle-browsers.md`).

On the user's own computer Atlas's Chrome closes sooner and drops its caches
(docs/adr/2026-12-01-atlas-chrome-gives-its-memory-back-when-its-work-ends.md)."""

import asyncio
import ctypes
import re
import subprocess
import sys
from collections.abc import Awaitable, Callable
from dataclasses import dataclass, field
from pathlib import Path

MEMINFO = Path("/proc/meminfo")
PRESSURE = Path("/proc/pressure/memory")
_AVAILABLE_UNDER = 0.15
_STALLED_OVER = 10.0


def memory_is_low(meminfo: Path = MEMINFO, pressure: Path = PRESSURE) -> bool:
    """Whether memory runs low: available RAM under 15% of total (Linux /proc/meminfo, macOS
    vm_stat/sysctl, or Windows GlobalMemoryStatusEx), or Linux kernel memory pressure
    (`some avg10`) over 10%. Unreadable platforms read as not low."""
    if meminfo == MEMINFO and pressure == PRESSURE:
        if sys.platform == "darwin":
            return _darwin_available_share() < _AVAILABLE_UNDER
        if sys.platform == "win32":
            return _windows_available_share() < _AVAILABLE_UNDER
    return _available_share(meminfo) < _AVAILABLE_UNDER or _stalled(pressure) > _STALLED_OVER


def parse_darwin_memory(memsize_bytes: int, vm_stat_text: str) -> float:
    """Share of RAM available on macOS from `hw.memsize` and `vm_stat` output."""
    if memsize_bytes <= 0:
        return 1.0
    page_match = re.search(r"page size of (\d+) bytes", vm_stat_text)
    page_size = int(page_match.group(1)) if page_match else 4096
    counts: dict[str, int] = {}
    for line in vm_stat_text.splitlines():
        if ":" not in line:
            continue
        key, raw = line.split(":", 1)
        digits = raw.strip().rstrip(".")
        if digits.isdigit():
            counts[key.strip()] = int(digits)
    available_pages = (
        counts.get("Pages free", 0)
        + counts.get("Pages inactive", 0)
        + counts.get("Pages speculative", 0)
        + counts.get("Pages purgeable", 0)
    )
    if available_pages <= 0 and not counts:
        return 1.0
    return min(1.0, (available_pages * page_size) / memsize_bytes)


def _darwin_available_share() -> float:
    try:
        total_out = subprocess.run(
            ["sysctl", "-n", "hw.memsize"],
            check=True,
            capture_output=True,
            text=True,
            timeout=2.0,
        ).stdout.strip()
        vm_out = subprocess.run(
            ["vm_stat"],
            check=True,
            capture_output=True,
            text=True,
            timeout=2.0,
        ).stdout
        return parse_darwin_memory(int(total_out), vm_out)
    except (OSError, ValueError, subprocess.SubprocessError):
        return 1.0


def _windows_available_share() -> float:
    class _MemoryStatusEx(ctypes.Structure):
        _fields_ = [
            ("dwLength", ctypes.c_uint32),
            ("dwMemoryLoad", ctypes.c_uint32),
            ("ullTotalPhys", ctypes.c_uint64),
            ("ullAvailPhys", ctypes.c_uint64),
            ("ullTotalPageFile", ctypes.c_uint64),
            ("ullAvailPageFile", ctypes.c_uint64),
            ("ullTotalVirtual", ctypes.c_uint64),
            ("ullAvailVirtual", ctypes.c_uint64),
            ("ullAvailExtendedVirtual", ctypes.c_uint64),
        ]

    try:
        status = _MemoryStatusEx(dwLength=ctypes.sizeof(_MemoryStatusEx))
        kernel32 = getattr(ctypes, "windll", None)
        if kernel32 is None or not kernel32.kernel32.GlobalMemoryStatusEx(ctypes.byref(status)):
            return 1.0
        if status.ullTotalPhys <= 0:
            return 1.0
        return float(status.ullAvailPhys) / float(status.ullTotalPhys)
    except (OSError, AttributeError, ValueError):
        return 1.0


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
    when_its_run_ends: bool = False
    drops_caches: bool = False
    memory_low: Callable[[], bool] = field(default=memory_is_low)
    between_checks: Callable[[], Awaitable[None]] = field(default=_a_minute)


ON_THIS_COMPUTER = IdleClosing(after=10 * 60, when_its_run_ends=True, drops_caches=True)
