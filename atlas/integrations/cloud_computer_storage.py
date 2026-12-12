"""Reading the cloud computer's storage status and disk pressure without waking it."""

import asyncio
from collections.abc import Awaitable, Callable
from dataclasses import dataclass
from typing import Any, Literal, cast

import httpx

from atlas.integrations.cloud_computer_answers import OlderRelease, answered, response_object
from atlas.integrations.cloud_computer_http import MOVE_TIMEOUT, UNWOKEN_TIMEOUT

type DiskPressure = Literal["ok", "soft", "hard"]
type EntryKind = Literal["file", "folder"]
type Send = Callable[..., Awaitable[httpx.Response]]


@dataclass(frozen=True)
class StorageEntry:
    path: str
    bytes: int
    kind: EntryKind = "file"


@dataclass(frozen=True)
class CloudStorageStatus:
    used_bytes: int
    limit_bytes: int
    warning: bool
    free_bytes: int | None = None
    total_bytes: int | None = None
    pressure: DiskPressure = "ok"
    episode_id: str | None = None
    largest: tuple[StorageEntry, ...] = ()


class StorageClient:
    """Storage policy updates and non-waking disk-pressure reads for one cloud computer."""

    def __init__(
        self,
        http: httpx.AsyncClient,
        send: Send,
        *,
        is_asleep: Callable[[], bool],
        wakes: Callable[[], int],
        mark_asleep: Callable[[int], None],
    ) -> None:
        self._http = http
        self._send = send
        self._is_asleep = is_asleep
        self._wakes = wakes
        self._mark_asleep = mark_asleep
        self._used = False
        self._policy: tuple[int, int] | None = None
        self.has_home_folder = True

    def mark_used(self) -> None:
        self._used = True

    async def configure(
        self, project_bytes: int, free_bytes: int, *, session_id: str | None = None
    ) -> None:
        policy = (project_bytes, free_bytes)
        if self._policy == policy:
            return
        response = await self._send(
            "/storage/configure",
            {"project_bytes": project_bytes, "free_bytes": free_bytes},
            session_id=session_id,
        )
        answered(response, response_object(response))
        self._policy = policy

    async def move_in(self, moves: dict[str, list[dict[str, str]]]) -> dict[str, Any]:
        response = await self._send("/home/move-in", moves, waits_for=MOVE_TIMEOUT)
        if response.status_code == 404:
            self.has_home_folder = False
            raise OlderRelease("This cloud computer's release has no move-in yet.")
        answer = answered(response, response_object(response))
        self.has_home_folder = True
        return answer

    async def status(self) -> CloudStorageStatus | None:
        if not self._used or self._is_asleep():
            return None
        wakes = self._wakes()
        return await _read_storage_status(
            self._http, on_connect_error=lambda: self._mark_asleep(wakes)
        )


async def _read_storage_status(
    http: httpx.AsyncClient, *, on_connect_error: Callable[[], None]
) -> CloudStorageStatus | None:
    """Read GET /storage without waking a sleeping machine; None on timeout, error, or non-200."""
    try:
        response = await asyncio.wait_for(
            http.get("/storage", timeout=UNWOKEN_TIMEOUT), timeout=UNWOKEN_TIMEOUT.read
        )
    except (httpx.ConnectError, httpx.ConnectTimeout):
        on_connect_error()
        return None
    except (httpx.HTTPError, TimeoutError):
        return None
    if response.status_code != 200:
        return None
    try:
        return storage_status_from_response(response_object(response))
    except (KeyError, TypeError, ValueError):
        return None


def storage_status_from_response(answer: dict[str, Any]) -> CloudStorageStatus:
    """Parse GET /storage into `CloudStorageStatus`, defaulting missing pressure fields to ok."""
    raw_pressure = answer.get("pressure", "ok")
    pressure: DiskPressure = raw_pressure if raw_pressure in ("ok", "soft", "hard") else "ok"
    raw_episode = answer.get("episode_id")
    episode_id = raw_episode if isinstance(raw_episode, str) and raw_episode else None
    raw_free = answer.get("free_bytes")
    raw_total = answer.get("total_bytes")
    entries: list[StorageEntry] = []
    for item in cast(list[object], answer.get("largest") or []):
        if not isinstance(item, dict):
            continue
        row = cast(dict[str, Any], item)
        path = row.get("path")
        size = row.get("bytes")
        kind = row.get("kind", "file")
        if (
            isinstance(path, str)
            and isinstance(size, int)
            and not isinstance(size, bool)
            and kind in ("file", "folder")
        ):
            entries.append(StorageEntry(path=path, bytes=size, kind=kind))
    return CloudStorageStatus(
        used_bytes=int(answer["used_bytes"]),
        limit_bytes=int(answer["limit_bytes"]),
        warning=bool(answer["warning"]),
        free_bytes=raw_free
        if isinstance(raw_free, int) and not isinstance(raw_free, bool)
        else None,
        total_bytes=(
            raw_total if isinstance(raw_total, int) and not isinstance(raw_total, bool) else None
        ),
        pressure=pressure,
        episode_id=episode_id,
        largest=tuple(entries),
    )
