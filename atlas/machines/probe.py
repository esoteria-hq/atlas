"""Authenticated cloud activity and the broker's idle-sleep admission handshake."""

from dataclasses import dataclass
from typing import Protocol, cast

import httpx

# The service's port on every machine.
SERVICE_PORT = 8790


@dataclass(frozen=True)
class Activity:
    idle_for: float
    sleeping: bool = False


async def probe(address: str, key: str) -> Activity | None:
    """What the service at `address` says; None when it doesn't answer (it is still starting)."""
    try:
        async with httpx.AsyncClient(timeout=3.0) as http:
            response = await http.get(
                f"http://{address}:{SERVICE_PORT}/activity",
                headers={"Authorization": f"Bearer {key}"},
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
        async with httpx.AsyncClient(timeout=20) as http:
            response = await http.post(
                f"http://{address}:{SERVICE_PORT}/machine/quiesce",
                headers={"Authorization": f"Bearer {key}"},
            )
            return response.is_success
    except httpx.HTTPError:
        return False


class IdleControl(Protocol):
    async def prepare(self, address: str, key: str, idle_for: float) -> bool: ...
    async def resume(self, address: str, key: str) -> bool: ...
    async def prepare_hibernation(
        self, address: str, key: str, idle_for: float, identity: str
    ) -> bool: ...
    async def recover(self, address: str, key: str) -> dict[str, object] | None: ...


class HttpIdleControl:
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

    @staticmethod
    async def _post(
        address: str, key: str, path: str, body: dict[str, object]
    ) -> dict[str, object] | None:
        try:
            async with httpx.AsyncClient(timeout=20) as http:
                response = await http.post(
                    f"http://{address}:{SERVICE_PORT}/machine/{path}",
                    headers={"Authorization": f"Bearer {key}"},
                    json=body,
                )
                answer: object = response.json() if response.is_success else None
                return cast(dict[str, object], answer) if isinstance(answer, dict) else None
        except (httpx.HTTPError, ValueError):
            return None

    async def prepare(self, address: str, key: str, idle_for: float) -> bool:
        """Recheck idle use, close admission and save browsers; failures never authorize stop."""
        try:
            async with httpx.AsyncClient(timeout=20) as http:
                response = await http.post(
                    f"http://{address}:{SERVICE_PORT}/machine/prepare-sleep",
                    headers={"Authorization": f"Bearer {key}"},
                    json={"idle_for": idle_for},
                )
                answer: object = response.json() if response.is_success else None
                return (
                    isinstance(answer, dict)
                    and cast(dict[str, object], answer).get("prepared") is True
                )
        except (httpx.HTTPError, ValueError):
            return False

    async def resume(self, address: str, key: str) -> bool:
        """Release an idle admission hold only when the broker has no pending EC2 stop."""
        try:
            async with httpx.AsyncClient(timeout=20) as http:
                response = await http.post(
                    f"http://{address}:{SERVICE_PORT}/machine/resume",
                    headers={"Authorization": f"Bearer {key}"},
                )
                answer: object = response.json() if response.is_success else None
                return isinstance(answer, dict) and (
                    cast(dict[str, object], answer).get("released") is True
                    or cast(dict[str, object], answer).get("phase") == "awake"
                )
        except (httpx.HTTPError, ValueError):
            return False
