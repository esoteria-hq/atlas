"""The rep's clock: the time zone the rep's profile names on its requests (`Atlas-Rep-Timezone`),
which every command and app the cloud computer starts for a task keeps (`TZ`); a Chrome keeps
the clock of where its browsing comes out (`browsing_place.py`). Only the name of a zone
this machine has is taken, else it is ignored and the last good one stays: `TZ` reaches every
program started, so a path or a stray line must never get there."""

import re
from pathlib import Path

HEADER = "Atlas-Rep-Timezone"
_ZONES = Path("/usr/share/zoneinfo")
# A zone's name: up to three letter-led parts of letters, digits, _, + and - ("Etc/GMT+5",
# "America/Argentina/Buenos_Aires"); never a dot, so never a path out of the zone folder.
_NAME = re.compile(r"[A-Za-z][A-Za-z0-9_+-]*(?:/[A-Za-z][A-Za-z0-9_+-]*){0,2}")
# The first bytes of a compiled zone file; the folder holds tables and notes besides.
_ZONE_FILE = b"TZif"


def zone_name(said: object) -> str | None:
    """`said` when it names a time zone this machine has; None otherwise."""
    if not isinstance(said, str) or not _NAME.fullmatch(said):
        return None
    try:
        with (_ZONES / said).open("rb") as zone:
            return said if zone.read(len(_ZONE_FILE)) == _ZONE_FILE else None
    except OSError:
        return None


class RepClock:
    """The zone the profile named last; None (the machine's own, UTC) until it names one."""

    def __init__(self) -> None:
        self.zone: str | None = None

    def heard(self, said: object) -> None:
        if (zone := zone_name(said)) is not None:
            self.zone = zone

    def environment(self) -> dict[str, str]:
        """What a process started now adds to its environment to keep the rep's clock."""
        return {"TZ": self.zone} if self.zone else {}
