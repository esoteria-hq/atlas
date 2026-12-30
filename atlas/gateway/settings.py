"""What the gateway and the builder are set to that isn't secret, from `paths.GATEWAY_SETTINGS`:

    {"price": "price_…", "own_key_price": "price_…", "most_reps": 6,
     "downloads": "https://downloads.esoteria.ai/atlas", "stripe_publishable_key": "pk_live_…",
     "free_week_model_usd": 15}

`price` is the Stripe Price the full Plan is paid with, Atlas running on Esoteria's model key;
`own_key_price` the one the Own-key plan is paid with, Atlas running on the user's own model key,
offered only where it is set; `most_reps` how many users' Atlases this server runs at once, by
default what its memory holds (`default_most_reps`); `downloads` where the desktop app's releases
are served from; `stripe_publishable_key` Esoteria's Stripe publishable key (public by design),
which turns on Billing's card box (docs/adr/2026-10-21-the-card-box-is-stripes-own-frame.md);
`free_week_model_usd` the most an invited guest's Free week spends on Esoteria's model key, its
Model allowance, by default `FREE_WEEK_MODEL_USD`
(docs/adr/2026-11-25-the-builder-enforces-a-free-weeks-model-allowance.md). A missing file or
field is the default.
"""

import json
import time
from collections.abc import Callable
from dataclasses import dataclass
from pathlib import Path
from typing import Any, cast

from atlas import paths
from atlas.bearer import RunsOn
from atlas.units import GIB

# What the server keeps for itself, and what each user's Atlas is counted at: half its cap
# (infra/server/systemd/atlas-.slice.d/profile.conf), since users don't all peak together and
# the fleet ceiling (atlas.slice) stops them when they try.
_SERVERS_OWN = 2 * GIB
_EACH_REP = 3 * GIB
MEMINFO = Path("/proc/meminfo")


FREE_WEEK_MODEL_USD = 15.0


@dataclass(frozen=True)
class Settings:
    price: str | None
    most_reps: int
    downloads: str | None
    publishable_key: str | None = None
    free_week_model_usd: float = FREE_WEEK_MODEL_USD
    own_key_price: str | None = None

    def price_of(self, runs_on: RunsOn) -> str | None:
        """The Stripe Price of the Plan whose Atlas runs on `runs_on`; None where it isn't set."""
        return self.own_key_price if runs_on == "own-key" else self.price


# How long the gateway keeps what it read of its settings before reading the file again.
READ_AGAIN_AFTER = 30.0


def cached(
    read: Callable[[], Settings],
    clock: Callable[[], float] = time.monotonic,  # real clock: the gateway's, a test replaces it
) -> Callable[[], Settings]:
    """`read`, kept for `READ_AGAIN_AFTER` seconds: the gateway asks on every Account and Plan
    read, and the file (and the memory the room comes from) changes rarely."""
    kept: list[tuple[float, Settings]] = []

    def now() -> Settings:
        if not kept or clock() - kept[0][0] > READ_AGAIN_AFTER:
            kept[:] = [(clock(), read())]
        return kept[0][1]

    return now


def read(path: Path = paths.GATEWAY_SETTINGS, meminfo: Path = MEMINFO) -> Settings:
    try:
        document = json.loads(path.read_text())
    except FileNotFoundError:
        document = {}
    fields = cast(dict[str, Any], document) if isinstance(document, dict) else {}
    most, downloads = fields.get("most_reps"), fields.get("downloads")
    publishable_key = fields.get("stripe_publishable_key")
    allowance = fields.get("free_week_model_usd")
    return Settings(
        _price(fields.get("price")),
        most
        if isinstance(most, int) and not isinstance(most, bool) and most >= 0
        else default_most_reps(meminfo),
        downloads.rstrip("/") if isinstance(downloads, str) and downloads else None,
        publishable_key
        if isinstance(publishable_key, str) and publishable_key.startswith("pk_")
        else None,
        float(allowance)
        if isinstance(allowance, int | float) and not isinstance(allowance, bool) and allowance >= 0
        else FREE_WEEK_MODEL_USD,
        _price(fields.get("own_key_price")),
    )


def _price(found: object) -> str | None:
    return found if isinstance(found, str) and found else None


def default_most_reps(meminfo: Path = MEMINFO) -> int:
    """How many users' Atlases fit in this server's memory: all of it but the server's own share,
    one share each; 1 where memory can't be read."""
    try:
        line = next(
            line for line in meminfo.read_text().splitlines() if line.startswith("MemTotal:")
        )
    except (OSError, StopIteration):
        return 1
    total = int(line.split()[1]) * 1024
    return max(1, (total - _SERVERS_OWN) // _EACH_REP)
