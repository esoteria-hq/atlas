"""What the Screen records of a task on the cloud computer: a requested recording's retained status
and its stop, and a demonstration the user teaches; each answer says who holds the task
(`control`)."""

from collections.abc import Awaitable, Callable
from typing import Any, cast

import httpx

from atlas.integrations.cloud_computer_answers import CloudComputerError, answered, response_object
from atlas.integrations.cloud_computer_http import ENCODER_TIMEOUT, UNWOKEN_TIMEOUT
from atlas.integrations.cloud_computer_screen import holder_of, screen_holder
from atlas.integrations.cloud_computer_updates import SessionUpdates

# A request that wakes the cloud computer first and waits for its turn, telling no session.
type Send = Callable[[str, dict[str, Any]], Awaitable[httpx.Response]]
# A request that never wakes the cloud computer and waits for its wake untried once it found it
# asleep (`CloudComputer._post_unwoken`): its path, body, words while it can't arrive, timeout.
type PostUnwoken = Callable[[str, dict[str, Any], str, httpx.Timeout], Awaitable[httpx.Response]]

UNCONFIRMED = (
    "The cloud computer did not confirm the teaching request. Retry the same demonstration."
)


class Recordings:
    def __init__(
        self,
        http: httpx.AsyncClient,
        send: Send,
        post_unwoken: PostUnwoken,
        updates: SessionUpdates,
    ) -> None:
        self._http, self._send, self._updates = http, send, updates
        self._post_unwoken = post_unwoken

    def holder_answered(
        self, session_id: str | None, task_id: str | None, answer: dict[str, Any]
    ) -> dict[str, Any]:
        """`answer`, once the holder it names for `task_id` (its `control`, when it has one)
        reached every session on the task, `session_id` among them."""
        control: object = answer.get("control")
        held = holder_of(cast(dict[str, Any], control)) if isinstance(control, dict) else None
        if task_id is not None and held is not None:
            self._updates.holder_learnt(session_id, task_id, held)
        return answer

    async def teaching(
        self,
        action: str,
        task_id: str,
        epoch: int,
        body: dict[str, Any],
        *,
        session_id: str | None = None,
    ) -> dict[str, Any]:
        """A start gives the task to the user: `session_id`, the chat teaching it, hears that. A
        delete asked to `give_back` (a restart's) gives back one still recording, unless the
        user took it over since; its answer names no holder, so every session on the task
        hears the one `/screen/control` says after it. The user's Discard, retained status and
        cleanup never release the user's hold. Only a start wakes the machine: following,
        publishing and deleting a recording wait for its wake, untried once it was found asleep
        (`CloudComputer._post_unwoken`), publishing and deleting as long as its encoder needs to
        close the file."""
        named = {**body, "task_id": task_id, "epoch": epoch}
        path = f"/screen/teaching/{action}"
        if action == "start":
            try:
                response = await self._send(path, named)
            except httpx.HTTPError as error:
                raise CloudComputerError(UNCONFIRMED) from error
        else:
            timeout = ENCODER_TIMEOUT if action in ("finish", "delete") else UNWOKEN_TIMEOUT
            response = await self._post_unwoken(path, named, UNCONFIRMED, timeout)
        answer = self.holder_answered(
            session_id, task_id, answered(response, response_object(response))
        )
        if (
            action == "delete"
            and body.get("give_back")
            and (held := await screen_holder(self._http, task_id)) is not None
        ):
            self._updates.holder_learnt(session_id, task_id, held)
        return answer

    async def retained(
        self, task_id: str, epoch: int, recording_id: str, *, session_id: str, stop: bool = False
    ) -> dict[str, Any]:
        # Artifact-only status/finalization: neither claims fresh execution nor wakes EC2.
        response = await self._http.post(
            "/computer/record/stop" if stop else "/computer/record/status",
            json={
                "session_id": session_id,
                "trigger": "chat",
                "task_id": task_id,
                "epoch": epoch,
                "recording_id": recording_id,
            },
            timeout=15,
        )
        return self.holder_answered(
            session_id, task_id, answered(response, response_object(response))
        )

    async def recover(
        self, task_id: str, recording_id: str, *, session_id: str, stop: bool = True
    ) -> dict[str, Any]:
        response = await self._send(
            "/computer/record/stop" if stop else "/computer/record/status",
            {
                "session_id": session_id,
                "trigger": "chat",
                "task_id": task_id,
                "recording_id": recording_id,
            },
        )
        return self.holder_answered(
            session_id, task_id, answered(response, response_object(response))
        )

    async def audio_retained(
        self, task_id: str, epoch: int, recording_id: str, *, session_id: str, stop: bool = False
    ) -> dict[str, Any]:
        """Status or clean SIGINT stop for a bounded `/computer/audio` capture."""
        response = await self._http.post(
            "/computer/audio/stop" if stop else "/computer/audio/status",
            json={
                "session_id": session_id,
                "trigger": "chat",
                "task_id": task_id,
                "epoch": epoch,
                "recording_id": recording_id,
            },
            timeout=15,
        )
        return self.holder_answered(
            session_id, task_id, answered(response, response_object(response))
        )
