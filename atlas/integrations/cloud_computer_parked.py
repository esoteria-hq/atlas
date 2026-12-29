"""Parked pages (a send waiting for the user's yes) on the cloud computer: parking one, sending,
letting go of or showing it, and the service's answers about each as the engine reads them."""

import logging
from collections.abc import Awaitable, Callable
from typing import Any, cast

import httpx

from atlas.integrations.cloud_computer_answers import (
    CloudComputerError,
    answered,
    response_object,
)
from atlas.integrations.cloud_computer_turns import Sender, in_turn
from atlas.integrations.cloud_computer_types import (
    Asker,
    Listener,
    Parked,
    ParkedField,
    SendResult,
)

logger = logging.getLogger(__name__)

# Sending a parked page waits up to 20 s for its turn, then up to 25 s for the page to settle.
SEND_TIMEOUT = httpx.Timeout(90.0, connect=10.0)

type Post = Callable[[str, Asker, dict[str, Any]], Awaitable[dict[str, Any]]]


class ParkedPages:
    """The parked pages of the cloud computer's task browsers, through its authenticated
    transport; each waits in the browser of the task that parked it."""

    def __init__(
        self,
        http: httpx.AsyncClient,
        post: Post,
        send: Sender,
        tell: Listener,
        wait: Callable[[float], Awaitable[None]],
    ) -> None:
        self._http = http
        self._post = post
        self._send = send
        self._tell = tell
        self._wait = wait

    async def park(
        self,
        ref: int | None,
        asker: Asker,
        *,
        at: tuple[int, int] | None = None,
        typed: tuple[int, str] | None = None,
    ) -> Parked:
        """Hold the page in front still with its send button, for the user's yes; the browser
        carries on in a fresh tab. The button is element `ref`; else the one a click at viewport
        point `at` presses; else the one Enter presses in field `typed[0]` once the words
        `typed[1]` are put in it; else the one Enter on the focused field presses."""
        point = {"x": at[0], "y": at[1]} if at else {}
        words: dict[str, Any] = {"field": typed[0], "text": typed[1]} if typed else {}
        body = {"ref": ref} if ref is not None else point or words
        return parked_from(await self._post("/browser/park", asker, body))

    async def send(
        self,
        parked_id: str,
        edits: dict[str, str],
        *,
        task_id: str | None = None,
        run: str | None = None,
    ) -> SendResult:
        """The user approved: put their `edits` (field label -> words) into the parked page,
        check it, and click its button; asked again while a run holds the browser. `task_id` is
        the task that parked it: the page waits in that task's own browser. `run` is the session
        of the run that decided it at once in its own step: it goes in the turn that run holds.
        Raises CloudComputerError."""
        body = {**parked_body(parked_id, task_id), "edits": edits, **({"run": run} if run else {})}
        response, answer = await in_turn(
            "/parked/send",
            body,
            send=self._send,
            tell=self._tell,
            wait=self._wait,
            waits_for=SEND_TIMEOUT,
        )
        return send_result(answered(response, answer))

    async def release(self, parked_id: str, *, task_id: str | None = None) -> None:
        """The user dismissed the card: let go of the parked page, in the browser of `task_id`,
        the task that parked it. Never raises."""
        body = parked_body(parked_id, task_id)
        try:
            await self._http.post("/parked/release", json=body, timeout=10.0)
        except httpx.HTTPError as error:
            logger.warning("couldn't let go of a parked page: %s", error)

    async def show(self, parked_id: str, *, task_id: str | None = None) -> None:
        """The user will send it themselves: bring the parked page to the front of the browser
        of `task_id`, the task that parked it, no longer held. Raises CloudComputerError (the
        page is gone, or the cloud computer didn't answer)."""
        body = parked_body(parked_id, task_id)
        try:
            response = await self._http.post("/parked/show", json=body, timeout=10.0)
        except httpx.HTTPError as error:
            raise CloudComputerError("Atlas's cloud computer didn't answer.") from error
        shown(response)


def parked_body(parked_id: str, task_id: str | None) -> dict[str, Any]:
    """A request about `parked_id`, in the browser of `task_id` (the task that parked it)."""
    return {"parked_id": parked_id, **({"task_id": task_id} if task_id else {})}


def parked_from(answer: dict[str, Any]) -> Parked:
    """The page `/browser/park` held still: its address, button, fields, picture and total."""
    fields = cast(list[dict[str, Any]], answer["fields"])
    return Parked(
        parked_id=str(answer["parked_id"]),
        url=str(answer["url"]),
        title=str(answer["title"]),
        button=str(answer["button"]),
        fields=[
            ParkedField(str(each["label"]), str(each["value"]), each.get("one_line") is True)
            for each in fields
        ],
        picture=str(answer["picture"]),
        total=str(answer.get("total") or ""),
    )


def send_result(answer: dict[str, Any]) -> SendResult:
    """How `/parked/send` ended. Raises CloudComputerError for an outcome it doesn't name."""
    outcome = answer.get("outcome")
    if outcome not in ("sent", "changed", "expired", "unknown"):
        raise CloudComputerError(f"Atlas's cloud computer answered {outcome!r}.")
    return SendResult(outcome=outcome, detail=str(answer.get("detail", "")))


def shown(response: httpx.Response) -> None:
    """Raises CloudComputerError when `/parked/show` couldn't bring the page up (it's gone)."""
    if response.status_code != 200:
        error = response_object(response).get("error") or "That page is gone."
        raise CloudComputerError(str(error))
