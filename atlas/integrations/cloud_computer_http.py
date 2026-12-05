"""Authenticated cloud HTTP clients and bounded requests, retrying only before known dispatch."""

import asyncio
import logging
from collections.abc import Awaitable, Callable

import httpx
from pydantic import BaseModel, ValidationError

from atlas.credential_values import remember
from atlas.desktop_version import stable_version
from atlas.integrations.cloud_computer_answers import (
    NOT_ANSWERING,
    SLOW,
    CloudComputerError,
    NoAnswer,
    Unreachable,
    asleep,
)
from atlas.integrations.cloud_computer_rep_zone import name_the_reps_zone
from atlas.integrations.cloud_computer_timings import phase
from atlas.integrations.cloud_computer_wake import MachineWake
from atlas.integrations.cloud_computer_wire import wire

logger = logging.getLogger(__name__)

# The first public release (`v0.1.10`), the oldest cloud computer this engine works with. A cloud
# computer that names no version on its answers is that release.
OLDEST_SUPPORTED_CLOUD_COMPUTER = "0.1.10"

# How long each kind of request waits for its answer. A cold task can need 30 s to start Chrome
# before the bounded 25 s browser operation.
TIMEOUT = httpx.Timeout(75.0, connect=10.0)
# A browser script runs its own 30 s (35 s at most) besides the step's 25 s and a cold start's 30 s.
RUN_CODE_TIMEOUT = httpx.Timeout(105.0, connect=10.0)
# Connecting gives up inside the 5 s bound on a call that never wakes the machine, so a stopped
# machine reads as unreachable.
UNWOKEN_TIMEOUT = httpx.Timeout(5.0, connect=3.0)
# Publishing or deleting a recording waits as long as a step for its encoder to close the file, but
# connects within the unwoken bound.
ENCODER_TIMEOUT = httpx.Timeout(75.0, connect=3.0)
# Moving the old folders in may copy a disk's worth of files from the Project disk.
MOVE_TIMEOUT = httpx.Timeout(600.0, connect=10.0)


def http_client(
    address: str,
    key: str,
    timeout: httpx.Timeout,
    transport: httpx.AsyncBaseTransport | None,
    *,
    machine_answered: Callable[[], None],
) -> httpx.AsyncClient:
    """Create the authenticated client, registering its key for diagnostic redaction.
    `machine_answered` is called whenever the machine itself answered a request, whatever the
    answer said."""
    remember(key)

    async def answered(response: httpx.Response) -> None:
        if not asleep(response):
            machine_answered()
            supported(response)

    return httpx.AsyncClient(
        base_url=address,
        headers={"Authorization": f"Bearer {key}"},
        timeout=timeout,
        # An idle-close race can lose input; fresh connections avoid speculative replay.
        limits=httpx.Limits(max_keepalive_connections=0),
        transport=transport,
        event_hooks={"request": [name_the_reps_zone], "response": [answered]},
    )


def supported(response: httpx.Response) -> None:
    """Refuse an answer from a cloud computer older than OLDEST_SUPPORTED_CLOUD_COMPUTER
    (CloudComputerError, saying to update it)."""
    named = response.headers.get(wire()["version_header"])
    if named is None:
        return
    try:
        older = stable_version(named) < stable_version(OLDEST_SUPPORTED_CLOUD_COMPUTER)
    except ValueError:
        older = True
    if older:
        raise CloudComputerError(
            f"The cloud computer runs Atlas {named}, and this Atlas works only with "
            f"{OLDEST_SUPPORTED_CLOUD_COMPUTER} or newer: the user needs to update the cloud "
            "computer before Atlas can use it."
        )


async def send_request(
    client: httpx.AsyncClient,
    recovery: MachineWake,
    awake: Callable[[str | None], Awaitable[None]],
    path: str,
    body: dict[str, object],
    *,
    session_id: str | None,
    waits_for: httpx.Timeout,
    before_dispatch: Callable[[], None] | None,
) -> httpx.Response:
    """Wake before sending, notifying the session through `awake`. Retry a pre-dispatch sleep or
    connection refusal once; never replay uncertain input. A field a cloud computer on an older
    release refuses as unknown is dropped and the request asked again."""
    response = await _send_once(
        client, recovery, awake, path, body, session_id, waits_for, before_dispatch
    )
    while (unknown := _unknown_field(response, body)) is not None:
        body = {key: value for key, value in body.items() if key != unknown}
        response = await _send_once(
            client, recovery, awake, path, body, session_id, waits_for, before_dispatch
        )
    return response


# The fields an older cloud computer may not know, which a request still works without.
_NEWER_FIELDS = ("folder", "secrets")


def _unknown_field(response: httpx.Response, body: dict[str, object]) -> str | None:
    if response.status_code != 422:
        return None
    try:
        refused = _Refused.model_validate_json(response.content)
    except ValidationError:
        return None
    for each in refused.detail:
        field = each.loc[-1] if each.loc else None
        if each.type == "extra_forbidden" and field in _NEWER_FIELDS and field in body:
            return str(field)
    return None


class _Field(BaseModel):
    type: str
    loc: list[str | int]


class _Refused(BaseModel):
    detail: list[_Field]


async def _send_once(
    client: httpx.AsyncClient,
    recovery: MachineWake,
    awake: Callable[[str | None], Awaitable[None]],
    path: str,
    body: dict[str, object],
    session_id: str | None,
    waits_for: httpx.Timeout,
    before_dispatch: Callable[[], None] | None,
) -> httpx.Response:
    try:
        for attempt in (1, 2):
            await awake(session_id)
            try:
                if before_dispatch:
                    before_dispatch()
                with phase("dispatch", session_id):
                    async with asyncio.timeout(waits_for.read):
                        response = await client.post(path, json=body, timeout=waits_for)
                if asleep(response):
                    if not recovery.enabled or attempt == 2:
                        raise CloudComputerError(
                            "The cloud computer is sleeping; this request was not dispatched. "
                            "Try again."
                        )
                    recovery.invalidate()
                    continue
                return response
            except httpx.ConnectError:
                if not recovery.enabled or attempt == 2:
                    raise
                recovery.invalidate()
        raise AssertionError("unreachable: the second attempt returns or raises")
    except (httpx.ConnectError, httpx.ConnectTimeout) as error:
        logger.warning("cloud computer unreachable: %s", error)
        raise Unreachable(NOT_ANSWERING) from None
    except (httpx.TimeoutException, TimeoutError):
        raise NoAnswer(SLOW) from None
    except httpx.TransportError as error:
        logger.warning("cloud computer stopped answering: %s", error)
        raise NoAnswer(NOT_ANSWERING) from None
