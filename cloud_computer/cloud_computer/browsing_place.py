"""Where a Chrome's browsing comes out, and the clock and languages a person browsing from there
keeps: a site sees the address its pages are asked from, and a browser whose clock or languages
belong somewhere else reads as a machine
(docs/adr/2026-11-09-the-cloud-browser-keeps-the-clock-of-where-it-browses-from.md).

Through the user's Mac the browsing comes out where the user is, so it keeps the user's own zone.
From the cloud it comes out where the cloud computer is, which `CloudExit` finds once by asking
where its own address is, from Grok Bot's providers in `sand-egress-timezone.mjs` (ipinfo.io and
ipwho.is, asked at once, 5 s and 64 KiB at most); until it knows, or when nobody could say, the
user's zone stays. A Chrome keeps the place it started with until it next starts, which
`Browsers` brings about between runs when the place changed."""

import asyncio
import contextlib
import functools
import json
import logging
import time
from collections.abc import Awaitable, Callable
from dataclasses import dataclass
from pathlib import Path

import aiohttp

from cloud_computer.contracts_browser_state import BrowsingRoute
from cloud_computer.rep_clock import zone_name

_LOG = logging.getLogger(__name__)
ZONE_TABLE = Path("/usr/share/zoneinfo/zone.tab")


@dataclass(frozen=True)
class Place:
    """A time zone and the country it lies in (ISO 3166 two letters), either unknown."""

    time_zone: str | None = None
    country: str | None = None

    @property
    def languages(self) -> tuple[str, ...]:
        """English as people in `country` write it, then plain English: the user reads Atlas's
        pages in English, and Grok Bot counts a language as matching the exit when one of them
        names its country (`sand-locale-consistency.mjs`, `mismatchVerdict`). US English when the
        country is unknown, as Chrome's own default."""
        return (f"en-{self.country or 'US'}", "en")

    def environment(self) -> dict[str, str]:
        """What a Chrome started now adds to its environment to keep this place's clock."""
        return {"TZ": self.time_zone} if self.time_zone else {}


@functools.cache
def country_of(zone: str | None, table: Path = ZONE_TABLE) -> str | None:
    """The country `zone` lies in, by tzdata's own table; None when it isn't listed there."""
    if not zone:
        return None
    try:
        lines = table.read_text().splitlines()
    except OSError:
        return None
    for line in lines:
        fields = line.split("\t")
        if not line.startswith("#") and len(fields) >= 3 and fields[2] == zone:
            return fields[0]
    return None


def at(zone: str | None) -> Place:
    """The place of a zone the user's computer reports."""
    return Place(zone, country_of(zone))


Look = Callable[[], Awaitable[Place | None]]

# Grok Bot's providers and limits (`EGRESS_GEO_PROVIDERS`, `EGRESS_GEO_REQUEST_TIMEOUT_MS`,
# `EGRESS_GEO_MAX_BODY_BYTES`): each answers JSON naming the asking address's zone and country.
_PROVIDERS = (
    ("https://ipinfo.io/json", ("timezone",), ("country",)),
    ("https://ipwho.is/", ("timezone", "id"), ("country_code",)),
)
_SECONDS = 5.0
_MOST_BYTES = 64 * 1024


async def look_up_own_address() -> Place | None:
    """Where this machine's own address is: the first provider's answer that names a zone, in
    their order. Both are asked at once, so the whole lookup takes `_SECONDS` at most even when
    the first never answers."""
    async with aiohttp.ClientSession(
        timeout=aiohttp.ClientTimeout(total=_SECONDS), headers={"User-Agent": "atlas-exit/1"}
    ) as client:
        asked = [asyncio.create_task(_ask(client, *provider)) for provider in _PROVIDERS]
        try:
            for answer in asked:
                if (found := await answer) is not None:
                    return found
            return None
        finally:
            for answer in asked:
                answer.cancel()
            await asyncio.gather(*asked, return_exceptions=True)


async def _ask(
    client: aiohttp.ClientSession, url: str, zone_at: tuple[str, ...], country_at: tuple[str, ...]
) -> Place | None:
    """The place one provider names, read whole however the answer arrives; None for any
    failure, an answer over `_MOST_BYTES`, or one naming no zone."""
    with contextlib.suppress(aiohttp.ClientError, TimeoutError, ValueError):
        async with client.get(url, allow_redirects=False) as response:
            if response.status != 200:
                return None
            body = bytearray()
            async for piece in response.content.iter_chunked(16 * 1024):
                body += piece
                if len(body) > _MOST_BYTES:
                    return None
            answer = json.loads(body)
            zone = zone_name(_field(answer, zone_at))
            if zone is not None:
                return Place(zone, _country(_field(answer, country_at)) or country_of(zone))
    return None


def _field(answer: object, path: tuple[str, ...]) -> object:
    for key in path:
        answer = answer.get(key) if isinstance(answer, dict) else None  # pyright: ignore[reportUnknownMemberType, reportUnknownVariableType] - JSON from a provider
    return answer  # pyright: ignore[reportUnknownVariableType] - JSON from a provider


def _country(said: object) -> str | None:
    """`said` when it is a country's two capital letters."""
    if isinstance(said, str) and len(said) == 2 and said.isascii() and said.isupper():
        return said
    return None


class CloudExit:
    """Where the Cloud route comes out: looked up as the service starts, and again at most every
    `retry_after` seconds while nobody could say. A Chrome starting waits up to `wait` seconds for
    a lookup under way (a second past the lookup's own limit), so the first one after a start
    keeps the place too."""

    def __init__(
        self,
        look: Look = look_up_own_address,
        *,
        retry_after: float = 300.0,
        wait: float = _SECONDS + 1.0,
        clock: Callable[[], float] = time.monotonic,
    ) -> None:
        self._look = look
        self._retry_after, self._wait, self._clock = retry_after, wait, clock
        self._found: Place | None = None
        self._looking: asyncio.Task[Place | None] | None = None
        self._tried = float("-inf")

    def start(self) -> None:
        """Begin the lookup, unless one is under way or tried lately."""
        idle = self._found is None and self._looking is None
        if idle and self._clock() - self._tried >= self._retry_after:
            self._tried = self._clock()
            self._looking = asyncio.create_task(self._lookup())

    @property
    def known(self) -> Place | None:
        """Where the Cloud route comes out as far as is known now, without waiting."""
        return self._found

    async def place(self) -> Place | None:
        """Where the Cloud route comes out, waiting for a lookup under way (and starting one
        when due); None while nobody could say."""
        self.start()
        looking = self._looking
        if self._found is None and looking is not None:
            with contextlib.suppress(TimeoutError):
                await asyncio.wait_for(asyncio.shield(looking), self._wait)
        return self._found

    async def close(self) -> None:
        if self._looking is not None:
            self._looking.cancel()
            with contextlib.suppress(asyncio.CancelledError):
                await self._looking

    async def _lookup(self) -> Place | None:
        try:
            self._found = await self._look()
        except Exception:  # noqa: BLE001 - any failure means unknown, tried again later
            _LOG.warning("Looking up where the cloud computer browses from failed", exc_info=True)
        finally:
            self._looking = None
        if self._found is None:
            _LOG.warning("Nobody said where the cloud computer browses from; the user's zone stays")
        else:
            _LOG.info("The cloud computer browses from %s", self._found)
        return self._found


def where(route: BrowsingRoute, user_zone: str | None, cloud: Place | None) -> Place:
    """The place a Chrome started now browses from: the user's on the Mac route, the cloud
    computer's own (`cloud`) on the Cloud route, and the user's while that is unknown."""
    if route == "cloud" and cloud is not None:
        return cloud
    return at(user_zone)
