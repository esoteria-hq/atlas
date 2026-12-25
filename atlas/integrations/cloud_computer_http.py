"""Authenticated cloud HTTP clients and bounded requests, retrying only before known dispatch."""

import asyncio
import gzip
import json
import logging
import weakref
from collections.abc import Awaitable, Callable, Generator
from contextlib import contextmanager
from contextvars import ContextVar

import httpx
from pydantic import BaseModel, ValidationError

from atlas.credential_values import remember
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
from atlas.versions import OLDEST_SUPPORTED, older_than

logger = logging.getLogger(__name__)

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

ACCEPT_GZIP_HEADER = "x-atlas-accept-gzip"
_GZIP_REQUEST_MIN_BYTES = 2048
_GZIP_CLIENTS: weakref.WeakSet[httpx.AsyncClient] = weakref.WeakSet()
_UNSUPPORTED_FIELDS: weakref.WeakKeyDictionary[httpx.AsyncClient, set[str]] = (
    weakref.WeakKeyDictionary()
)
_STATUS_OMIT_OUTPUT: ContextVar[bool] = ContextVar(
    "cloud_computer_status_omit_output", default=False
)


@contextmanager
def status_without_output() -> Generator[None]:
    """Ask `/terminal/status` polls inside this block to omit output while the command runs."""
    token = _STATUS_OMIT_OUTPUT.set(True)
    try:
        yield
    finally:
        _STATUS_OMIT_OUTPUT.reset(token)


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
    client: httpx.AsyncClient

    async def answered(response: httpx.Response) -> None:
        if not asleep(response):
            machine_answered()
            refuse_older(response)
            if response.headers.get(ACCEPT_GZIP_HEADER) == "1":
                _GZIP_CLIENTS.add(client)
            elif response.headers.get(wire()["version_header"]) is not None:
                _GZIP_CLIENTS.discard(client)

    client = httpx.AsyncClient(
        base_url=address,
        headers={"Authorization": f"Bearer {key}"},
        timeout=timeout,
        # An idle-close race can lose input; fresh connections avoid speculative replay.
        limits=httpx.Limits(max_keepalive_connections=0),
        transport=transport,
        event_hooks={"request": [name_the_reps_zone], "response": [answered]},
    )
    return client


def refuse_older(response: httpx.Response) -> None:
    """Raise CloudComputerError for an answer from a cloud computer older than OLDEST_SUPPORTED.
    One that names no version is 0.1.10 or before, and is let in."""
    named = response.headers.get(wire()["version_header"])
    if named is not None and older_than(named, OLDEST_SUPPORTED):
        raise CloudComputerError(
            f"This cloud computer runs Atlas {named}, and Atlas works only with cloud computers"
            f" on {OLDEST_SUPPORTED} or newer. Restart the cloud computer to bring it up to date;"
            " on a Self-hosted Atlas, run the installer again."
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
    connection refusal once; never replay uncertain input. A field an older cloud computer
    doesn't know is left out (`without_unknown_fields`)."""
    if path == "/terminal/status" and _STATUS_OMIT_OUTPUT.get() and "include_output" not in body:
        body = {**body, "include_output": False}
    return await without_unknown_fields(
        client,
        body,
        lambda body: _send_once(
            client, recovery, awake, path, body, session_id, waits_for, before_dispatch
        ),
    )


async def without_unknown_fields(
    client: httpx.AsyncClient,
    body: dict[str, object],
    ask: Callable[[dict[str, object]], Awaitable[httpx.Response]],
) -> httpx.Response:
    """`ask` with `body`, and again without each field a cloud computer on an older release
    refuses as unknown, which `client`'s later requests leave out from the start."""
    if unsupported := _UNSUPPORTED_FIELDS.get(client):
        body = {key: value for key, value in body.items() if key not in unsupported}
    response = await ask(body)
    while (unknown := _unknown_field(response, body)) is not None:
        _UNSUPPORTED_FIELDS.setdefault(client, set()).add(unknown)
        body = {key: value for key, value in body.items() if key != unknown}
        response = await ask(body)
    return response


# The fields an older cloud computer may not know, which a request still works without.
_NEWER_FIELDS = ("folder", "secrets", "include_output")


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
                        response = await _post_body(client, path, body, waits_for)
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


async def _post_body(
    client: httpx.AsyncClient, path: str, body: dict[str, object], waits_for: httpx.Timeout
) -> httpx.Response:
    if client in _GZIP_CLIENTS:
        encoded = json.dumps(body, allow_nan=False, separators=(",", ":")).encode("utf-8")
        if len(encoded) >= _GZIP_REQUEST_MIN_BYTES:
            compressed = gzip.compress(encoded, compresslevel=6, mtime=0)
            if len(compressed) < len(encoded):
                return await client.post(
                    path,
                    content=compressed,
                    headers={"Content-Type": "application/json", "Content-Encoding": "gzip"},
                    timeout=waits_for,
                )
    return await client.post(path, json=body, timeout=waits_for)
