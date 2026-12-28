"""Cloud browser turn waits retain dispatch authority and report waiting once."""

import asyncio
import logging
import time
from collections.abc import Awaitable, Callable, Iterator
from typing import Any, Protocol

import httpx

from atlas.browsing_place import where_atlas_browses
from atlas.integrations.cloud_computer_answers import CloudComputerError, response_object
from atlas.integrations.cloud_computer_types import Asker, ComputerUpdate, Listener

ASK_AGAIN_AFTER = 0.5
_FIRST_LOOK_AFTER = 0.02


def waits_between_looks(clock: Callable[[], float]) -> Iterator[float]:
    """The wait before each look at a command that just started: short ones first, as most end at
    once, until `ASK_AGAIN_AFTER` has gone by on `clock`, then `ASK_AGAIN_AFTER` each."""
    steady_from, wait = clock() + ASK_AGAIN_AFTER, _FIRST_LOOK_AFTER
    while (left := steady_from - clock()) > wait:
        yield wait
        wait *= 2
    yield max(left, 0)
    while True:
        yield ASK_AGAIN_AFTER


def _browser_named() -> str:
    return "Atlas's browser" if where_atlas_browses() == "atlas_chrome" else "The cloud computer"


class Sender(Protocol):
    async def __call__(
        self,
        path: str,
        body: dict[str, Any],
        *,
        session_id: str | None,
        waits_for: httpx.Timeout,
        before_dispatch: Callable[[], None] | None,
    ) -> httpx.Response: ...


async def in_turn(
    path: str,
    body: dict[str, Any],
    *,
    send: Sender,
    tell: Listener,
    wait: Callable[[float], Awaitable[None]],
    waits_for: httpx.Timeout,
    session_id: str | None = None,
    before_dispatch: Callable[[], None] | None = None,
    # real clock: a default a test replaces, for a busy computer's time limit
    clock: Callable[[], float] = time.monotonic,
) -> tuple[httpx.Response, dict[str, Any]]:
    """Retry only explicit waiting refusals, checking dispatch authority on every request."""
    told_waiting = False
    deadline: float | None = None
    while True:
        if deadline is not None and clock() >= deadline:
            raise CloudComputerError(
                f"{_browser_named()} is still busy; this action was not dispatched. "
                "Try again later."
            )
        response = await send(
            path, body, session_id=session_id, waits_for=waits_for, before_dispatch=before_dispatch
        )
        answer = response_object(response)
        if response.status_code != 423 or answer.get("waiting") is not True:
            return response, answer
        if deadline is None:
            deadline = clock() + 120
        if not told_waiting and session_id is not None:
            tell(session_id, ComputerUpdate("waiting_for_turn"))
            told_waiting = True
        await wait(ASK_AGAIN_AFTER)


async def release_turn(client: httpx.AsyncClient, asker: Asker) -> None:
    """Best-effort release after local ownership is forgotten; never renew the execution."""
    try:
        await asyncio.wait_for(
            client.post(
                "/browser/release",
                json={
                    "session_id": asker.session_id,
                    "trigger": asker.trigger,
                    "task_id": asker.task_id,
                    "epoch": asker.epoch,
                },
            ),
            timeout=1,
        )
    except (httpx.HTTPError, TimeoutError) as error:
        logging.getLogger(__name__).warning(
            "couldn't release the cloud computer's browser: %s", error
        )
