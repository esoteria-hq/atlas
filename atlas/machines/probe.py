"""Authenticated cloud activity and the broker's idle-sleep admission handshake."""

import asyncio
import weakref
from dataclasses import dataclass
from typing import Protocol, cast

import httpx

# The service's port on every machine.
SERVICE_PORT = 8790

_POOL_LIMITS = httpx.Limits(max_connections=64, max_keepalive_connections=32, keepalive_expiry=30.0)
_CLIENTS: weakref.WeakKeyDictionary[asyncio.AbstractEventLoop, httpx.AsyncClient] = (
    weakref.WeakKeyDictionary()
)


def _pooled_client() -> httpx.AsyncClient:
    loop = asyncio.get_running_loop()
    client = _CLIENTS.get(loop)
    if client is None or client.is_closed:
        client = httpx.AsyncClient(limits=_POOL_LIMITS)
        _CLIENTS[loop] = client
    return client


async def close_probe_client() -> None:
    """Close the pooled HTTP client for the current event loop, if one was created."""
    loop = asyncio.get_running_loop()
    client = _CLIENTS.pop(loop, None)
    if client is not None and not client.is_closed:
        await client.aclose()


@dataclass(frozen=True)
class Activity:
    idle_for: float
    sleeping: bool = False


async def probe(address: str, key: str) -> Activity | None:
    """What the service at `address` says; None when it doesn't answer (it is still starting)."""
    try:
        response = await _pooled_client().get(
            f"http://{address}:{SERVICE_PORT}/activity",
            headers={"Authorization": f"Bearer {key}"},
            timeout=3.0,
        )
        answer: object = response.json() if response.is_success else None
    except (httpx.HTTPError, ValueError):
        return None
    if not isinstance(answer, dict):
        return None
    idle_for = cast(dict[str, object], answer).get("idle_for")
    if not isinstance(idle_for, int | float):
        return None
    sleeping = cast(dict[str, object], answer).get("sleeping", False)
    if not isinstance(sleeping, bool):
        return None
    return Activity(idle_for=float(idle_for), sleeping=sleeping)


async def quiesce(address: str, key: str) -> bool:
    """Fence new work, drain commands and persist browsers before an hour-ceiling stop."""
    try:
        response = await _pooled_client().post(
            f"http://{address}:{SERVICE_PORT}/machine/quiesce",
            headers={"Authorization": f"Bearer {key}"},
            timeout=20.0,
        )
    except httpx.HTTPError:
        return False
    else:
        return response.is_success


class IdleControl(Protocol):
    async def prepare(self, address: str, key: str, idle_for: float) -> bool: ...
    async def resume(self, address: str, key: str) -> bool: ...
    async def prepare_hibernation(
        self, address: str, key: str, idle_for: float, identity: str
    ) -> bool: ...
    async def recover(self, address: str, key: str) -> dict[str, object] | None: ...


class HttpIdleControl:
    def __init__(self, *, client: httpx.AsyncClient | None = None) -> None:
        self._client = client

    def _http(self) -> httpx.AsyncClient:
        return self._client if self._client is not None else _pooled_client()

    async def aclose(self) -> None:
        """Close the client this controller uses."""
        if self._client is not None:
            if not self._client.is_closed:
                await self._client.aclose()
            return
        await close_probe_client()

    async def prepare_hibernation(
        self, address: str, key: str, idle_for: float, identity: str
    ) -> bool:
        answer = await self._post(
            address,
            key,
            "prepare-sleep",
            {
                "idle_for": idle_for,
                "mode": "hibernate",
                "operation_id": identity,
            },
        )
        return (
            answer is not None
            and answer.get("prepared") is True
            and answer.get("mode") == "hibernate"
            and answer.get("operation_id") == identity
        )

    async def recover(self, address: str, key: str) -> dict[str, object] | None:
        return await self._post(address, key, "resume", {})

    async def _post(
        self, address: str, key: str, path: str, body: dict[str, object] | None = None
    ) -> dict[str, object] | None:
        try:
            response = await self._http().post(
                f"http://{address}:{SERVICE_PORT}/machine/{path}",
                headers={"Authorization": f"Bearer {key}"},
                json=body,
                timeout=20.0,
            )
            answer: object = response.json() if response.is_success else None
            return cast(dict[str, object], answer) if isinstance(answer, dict) else None
        except (httpx.HTTPError, ValueError):
            return None

    async def prepare(self, address: str, key: str, idle_for: float) -> bool:
        """Recheck idle use, close admission and save browsers; failures never authorize stop."""
        answer = await self._post(address, key, "prepare-sleep", {"idle_for": idle_for})
        return answer is not None and answer.get("prepared") is True

    async def resume(self, address: str, key: str) -> bool:
        """Release an idle admission hold only when the broker has no pending EC2 stop."""
        answer = await self._post(address, key, "resume")
        return answer is not None and (
            answer.get("released") is True or answer.get("phase") == "awake"
        )
