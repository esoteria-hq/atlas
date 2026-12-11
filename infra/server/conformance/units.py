"""What every unit of a profile (its API and its worker) holds to: it runs as the profile's user,
keeps its data in the profile's home, sits inside the fleet's memory ceiling, gets the key file's
keys, and pings systemd's watchdog from inside its sandbox."""

import pwd
import time
from collections.abc import Callable
from pathlib import Path
from typing import Protocol

from probes import Failed
from probes import environ as _environ
from probes import expect as _expect
from probes import main_pid as _main_pid
from probes import unit_property as _unit_property

CONFORMANCE_KEY = "ATLAS_CONFORMANCE_KEY"
PROFILE_MEMORY_MAX = 6 * 1024**3
# How long a unit may take to ping its watchdog first: its start, then its first outbound check.
FIRST_PING_WITHIN = 180
Check = tuple[str, Callable[[], None]]


class _Profile(Protocol):
    @property
    def name(self) -> str: ...

    @property
    def user(self) -> str: ...

    @property
    def home(self) -> Path: ...

    @property
    def slice(self) -> str: ...


def checks(profile: _Profile, unit: str, what: str, *, keys_planted: bool) -> list[Check]:
    name = profile.name

    def runs_as_itself() -> None:
        status = Path(f"/proc/{_main_pid(unit)}/status").read_text()
        uid = next(int(line.split()[1]) for line in status.splitlines() if line[:4] == "Uid:")
        _expect(uid, pwd.getpwnam(profile.user).pw_uid)

    def keeps_its_own_home() -> None:
        _expect(_environ(unit).get("ATLAS_HOME"), str(profile.home / ".atlas"))

    def capped() -> None:
        _expect(_unit_property(unit, "ControlGroup"), f"/atlas.slice/{profile.slice}/{unit}")
        _expect(_unit_property(profile.slice, "MemoryMax"), str(PROFILE_MEMORY_MAX))

    def gets_the_keys() -> None:
        _expect(CONFORMANCE_KEY in _environ(unit), True)

    def pings_its_watchdog() -> None:
        # systemd stamps the watchdog as the unit starts and at each ping; a later stamp is a ping
        # that came through the sandbox.
        _expect(_unit_property(unit, "WatchdogUSec"), "5min")
        deadline = time.monotonic() + FIRST_PING_WITHIN
        while _stamp(unit, "WatchdogTimestampMonotonic") <= _stamp(
            unit, "ActiveEnterTimestampMonotonic"
        ):
            if time.monotonic() > deadline:
                raise Failed(f"no ping reached systemd's watchdog in {FIRST_PING_WITHIN} s")
            time.sleep(2)

    found: list[Check] = [
        (f"{name}'s {what} runs as {profile.user}", runs_as_itself),
        (f"{name}'s {what} keeps its data in {name}'s home", keeps_its_own_home),
        (f"{name}'s {what} is capped inside the fleet ceiling", capped),
        (f"{name}'s {what} pings systemd's watchdog from its sandbox", pings_its_watchdog),
    ]
    if keys_planted:
        found.append((f"the key file's keys reach {name}'s {what}", gets_the_keys))
    return found


def _stamp(unit: str, name: str) -> int:
    return int(_unit_property(unit, name) or 0)
