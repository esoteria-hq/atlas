"""The server's machine broker as a profile reaches it: wake this profile's cloud computer, and
follow it, hearing each sleep the broker decides itself as it decides it.

The broker (`atlas.machines`, a root service) listens on a Unix socket and knows the calling
profile from the kernel, so a request names only what to do: one JSON line in, one JSON line
out. Waking answers at once: ready, starting (ask again shortly), or why the cloud computer can't
wake. Each profile reaches only its own cloud computer
(docs/adr/2026-10-10-each-rep-has-a-cloud-computer-that-holds-no-tokens.md).
"""

import asyncio
import json
import logging
import math
from dataclasses import dataclass
from pathlib import Path
from typing import Any, Literal, Protocol, cast

from atlas.computer_lifecycle import ComputerLifecycle, stage_of

logger = logging.getLogger(__name__)

# Starting a machine is asked of AWS before the broker answers.
_ANSWER_WITHIN = 30.0
_NO_BROKER = "Atlas's cloud computer can't be woken right now. Try again in a few minutes."


@dataclass(frozen=True)
class Waking:
    """What the machine broker says of the cloud computer it was asked to wake: ready, starting
    (ask again shortly), or why it can't wake, in words for the rep."""

    state: ComputerLifecycle
    reason: str = ""
    recovery_id: str = ""


@dataclass(frozen=True)
class Decided:
    """A stage the machine broker decided itself (`MachineBroker.follow`), and its stamp, which
    the next follow names so one decided between two asks is answered at once."""

    waking: Waking
    stamp: str


@dataclass(frozen=True)
class ComputerUsage:
    machine_id: str
    seconds: float
    hour_usd: float
    pricing_configured: bool
    uncertain: bool = False
    storage_month_usd: float = 0
    server_month_usd: float = 0
    out_of_hours: bool = False


@dataclass(frozen=True)
class UsageUnavailable:
    """Safe failure classification; never includes broker payloads or transport details."""

    reason: Literal["unavailable", "incompatible", "timed out"]

    @property
    def message(self) -> str:
        return (
            f"Cloud computer usage is {self.reason}, so Atlas can't count its hours. This "
            "action was not dispatched; try again in a few minutes."
        )


def _usage(answer: dict[str, Any]) -> ComputerUsage:
    if not isinstance(answer.get("machine_id"), str) or not answer["machine_id"].strip():
        raise ValueError("invalid machine identity")
    for name in ("seconds", "hour_usd", "storage_month_usd", "server_month_usd"):
        value = answer.get(name, 0)
        if (
            isinstance(value, bool)
            or not isinstance(value, (int, float))
            or not math.isfinite(value)
            or value < 0
        ):
            raise ValueError("invalid usage number")
    for name in ("pricing_configured", "uncertain", "out_of_hours"):
        if not isinstance(answer.get(name, False), bool):
            raise ValueError("invalid usage state")
    return ComputerUsage(**answer)


class Waker(Protocol):
    """Wakes the profile's cloud computer."""

    async def wake(self, reason: str = "") -> Waking: ...

    async def usage(self) -> ComputerUsage | UsageUnavailable | None: ...
    async def status(self) -> Waking: ...
    async def follow(self, seen: str) -> Decided: ...


class MachineBroker:
    """The machine broker listening on `socket`."""

    def __init__(self, socket: Path) -> None:
        self._socket = socket

    async def wake(self, reason: str = "") -> Waking:
        """Wake this profile's cloud computer; never raises. `reason`, a fixed label never the
        user's words, is why a run woke it ahead of a step (`atlas.harness.early_wake`), for the
        broker's log; empty for a step's own wake."""
        return await self._lifecycle("wake", {"reason": reason} if reason else {})

    async def status(self) -> Waking:
        """Read readiness without starting EC2 or releasing any admission hold."""
        return await self._lifecycle("status")

    async def follow(self, seen: str) -> Decided:
        """The next stage the broker decides itself, no profile asking (its idle sleep, or a stop
        at the month's hours), answered once its stop went through, however long that is; at
        once when one was decided since `seen`, the last stamp heard ("" for none). OSError or
        ValueError when the line to the broker breaks (it restarted) or it can't say."""
        answer = await self._ask({"op": "follow", "seen": seen})
        state = stage_of(answer.get("state"))
        if state is None:
            raise ValueError(str(answer.get("error") or "the machine broker named no stage"))
        return Decided(Waking(state, str(answer.get("reason", ""))), str(answer.get("stamp", "")))

    async def _lifecycle(self, operation: str, more: dict[str, str] | None = None) -> Waking:
        try:
            answer = await asyncio.wait_for(
                self._ask({"op": operation, **(more or {})}), _ANSWER_WITHIN
            )
        except (OSError, TimeoutError, ValueError) as error:
            logger.warning("the machine broker didn't answer: %s", error)
            return Waking("unavailable", _NO_BROKER)
        state = stage_of(answer.get("state"))
        if state is None:
            return Waking("unavailable", str(answer.get("error") or _NO_BROKER))
        return Waking(state, str(answer.get("reason", "")), str(answer.get("recovery_id", "")))

    async def usage(self) -> ComputerUsage | UsageUnavailable:
        """Read validated accounting, or a classified failure without private response text."""
        try:
            answer = await asyncio.wait_for(self._ask({"op": "usage"}), 5)
            if "error" in answer:
                return UsageUnavailable("unavailable")
            return _usage(answer)
        except TimeoutError:
            return UsageUnavailable("timed out")
        except OSError:
            return UsageUnavailable("unavailable")
        except (ValueError, TypeError, OverflowError):
            return UsageUnavailable("incompatible")

    async def _ask(self, request: dict[str, Any]) -> dict[str, Any]:
        reader, writer = await asyncio.open_unix_connection(self._socket)
        try:
            writer.write(json.dumps(request).encode() + b"\n")
            await writer.drain()
            answer: object = json.loads(await reader.readline())
        finally:
            writer.close()
        if not isinstance(answer, dict):
            raise ValueError("the machine broker's answer isn't an object")
        return cast(dict[str, Any], answer)
