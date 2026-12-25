"""The services a run hands its tools through `ToolContext`, as ports: what the tools, the registry
and the harness use of each, in types the harness may import. The real clients satisfy them where
the API builds a run. A tool that needs a client's whole surface (to hand it to `atlas.connections`,
an approval or an integration's helper) narrows the port to the client's class where it takes it.
The cloud computer's port has only `wake_soon`, for the harness: tools reach the cloud computer
through `cloud_computer_asks.computer_client`, the one place it is narrowed to its client."""

import asyncio
import sqlite3
from collections.abc import AsyncIterable, Awaitable, Mapping, Sequence
from typing import Any, Literal, Protocol, runtime_checkable

from atlas.image_models import Ratio


class ProviderAccess(Protocol):
    """The providers that reach the user's connections: which the user can connect from the
    Connectors page on this server, and the clock they wait on (a test's moves at once)."""

    def connectable(self, name: str) -> bool: ...

    def wait(self, seconds: float, /) -> Awaitable[None]: ...


class CloudComputerAccess(Protocol):
    """The user's cloud computer, which can start its wake ahead of a run's first step."""

    def wake_soon(self, reason: str, *, session_id: str) -> None: ...


class Found(Protocol):
    """One web search result."""

    @property
    def title(self) -> str: ...
    @property
    def url(self) -> str: ...
    @property
    def snippet(self) -> str: ...
    @property
    def published(self) -> str | None: ...


class FoundPicture(Protocol):
    """A picture a web search found, and the page it is on."""

    @property
    def url(self) -> str: ...
    @property
    def description(self) -> str: ...
    @property
    def page(self) -> str | None: ...


class SearchEvidence(Protocol):
    """A web search's results and pictures, with how it was observed and charged."""

    @property
    def results(self) -> Sequence[Found]: ...
    @property
    def pictures(self) -> Sequence[FoundPicture]: ...

    def metadata(self) -> dict[str, Any]: ...


class WebPage(Protocol):
    """A page read from the web: its text, or why it couldn't be read."""

    @property
    def url(self) -> str: ...
    @property
    def text(self) -> str | None: ...
    @property
    def error(self) -> str | None: ...

    def metadata(self) -> dict[str, Any]: ...


class SubscriptionSearchError(Exception):
    """A subscription-backed web search failed or returned no usable results."""


class SubscriptionWebSearch(Protocol):
    """Isolated web search backed by the user's connected Claude or ChatGPT subscription."""

    def available(self) -> bool: ...

    async def search(
        self,
        query: str,
        *,
        max_results: int = 5,
        time_range: Literal["day", "week", "month", "year"] | None = None,
    ) -> SearchEvidence: ...


class PlanPictureMaker(Protocol):
    """The user's ChatGPT plan making pictures for a profile whose chats run on it
    (docs/adr/2026-12-22-a-chatgpt-plan-makes-its-own-pictures.md)."""

    def available(self) -> bool:
        """Whether the plan may be asked for a picture; whether it makes any is known once it
        is."""
        ...

    async def make(self, description: str, ratio: Ratio, references: Sequence[bytes]) -> bytes:
        """The picture's bytes, made from `description` and the `references`. Raises
        `image_models.PlanPictureFailed` when there is none, `PlanHasNoPictures` when the plan
        never makes one."""
        ...


class WebSearch(Protocol):
    """Web search and page reads with the server's key."""

    async def search_evidence(
        self,
        query: str,
        *,
        limit: int,
        time_range: Literal["day", "week", "month", "year"] | None = None,
        news: bool = False,
        fresh: bool = False,
        pictures: bool = False,
    ) -> SearchEvidence: ...

    def found_picture(self, url: str) -> bool: ...

    async def extract(self, urls: list[str], *, fresh: bool = False) -> Sequence[WebPage]: ...


class Turn(Protocol):
    """One speaker's words, from `at_sec` seconds into a recording."""

    @property
    def at_sec(self) -> float: ...
    @property
    def speaker(self) -> str: ...
    @property
    def text(self) -> str: ...


class Transcript(Protocol):
    """Who said what on a recording, turn by turn, and how long it runs."""

    @property
    def turns(self) -> Sequence[Turn]: ...
    @property
    def seconds(self) -> float: ...
    @property
    def speakers(self) -> int: ...


class Transcriber(Protocol):
    """Hears one recording the user sent, `about` naming it in the log, never its contents."""

    async def transcribe(
        self, audio: AsyncIterable[bytes], media_type: str, *, about: str | None = None
    ) -> Transcript: ...


class Device(Protocol):
    """A Device on the device line now, as a tool reads it."""

    @property
    def device_id(self) -> str: ...
    @property
    def name(self) -> str: ...
    @property
    def platform(self) -> str: ...
    @property
    def connectors(self) -> frozenset[str]: ...
    @property
    def files_open(self) -> frozenset[str] | None: ...


class DeviceAnswer(Protocol):
    """What a Device answered, and which Device it was."""

    @property
    def device_id(self) -> str: ...
    @property
    def device_name(self) -> str: ...
    @property
    def result(self) -> dict[str, Any]: ...


class ScreenLeaseInfo(Protocol):
    """One active foreground screen-control lease, as tools read it."""

    @property
    def lease_id(self) -> str: ...
    @property
    def task_id(self) -> str: ...
    @property
    def device_id(self) -> str: ...
    @property
    def device_name(self) -> str: ...
    @property
    def platform(self) -> str: ...
    @property
    def suspended(self) -> bool: ...
    def begin_capture(self, now: float) -> int: ...
    def record_observation(
        self,
        capture: int,
        observation_id: str,
        bounds: Mapping[str, float],
        masks: Sequence[Mapping[str, float]],
    ) -> bool: ...

    def visible_point(self, x: float, y: float) -> bool: ...


class ScreenLeaseTracker(Protocol):
    """Active foreground screen-control lease lookups exposed on the device line."""

    def active_for_task(self, task_id: str) -> ScreenLeaseInfo | None: ...

    def aborted_reason(self, task_id: str) -> str | None: ...

    def is_observation_fresh(
        self,
        task_id: str,
        lease_id: str,
        observation_id: str,
        *,
        max_age_s: float = 120.0,
        consume: bool = False,
    ) -> bool: ...

    def mark_aborted(
        self, device_id: str, lease_id: str, reason: str
    ) -> ScreenLeaseInfo | None: ...


@runtime_checkable
class DeviceLine(Protocol):
    """The user's Devices on the device line the API holds: which are on it, which have a connector
    switched on, and asking one."""

    @property
    def database(self) -> sqlite3.Connection: ...

    @property
    def screen_leases(self) -> ScreenLeaseTracker: ...

    def compose_window(self, task_id: str) -> tuple[int, int, str, str, str] | None: ...

    def compose_device(self, task_id: str, *, app: str = "") -> Device | None: ...

    def on_line(self) -> frozenset[str]: ...

    def switched_on(self, connector: str) -> Sequence[Device]: ...

    def desktop_apps(self) -> Sequence[Device]: ...

    def files_open(self) -> Sequence[Device]: ...

    def called(self, named: str, connector: str) -> Device | None: ...

    def unreachable(self, connector: str, device_id: str | None = None) -> str: ...

    async def ask(
        self,
        connector: str,
        method: str,
        params: dict[str, Any],
        *,
        within_s: float,
        stopped: asyncio.Event | None = None,
        device_id: str | None = None,
        changes: bool = True,
        any_switch: bool = False,
    ) -> DeviceAnswer: ...

    async def ask_any_desktop(
        self,
        method: str,
        params: dict[str, Any],
        *,
        within_s: float,
        stopped: asyncio.Event | None = None,
    ) -> DeviceAnswer: ...
