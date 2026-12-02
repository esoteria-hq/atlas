"""Who holds the cloud computer, as each `computer.update` says it: the cloud computer keeps one
holder per task, so the user's Take over of one task never says they hold another, a refusal
because the user holds the task says so, and opening the Screen hands its ticket back without
waiting to learn the holder (.scratch/state-machines/issues/08-who-holds-the-screen.md)."""

import asyncio

import httpx
import pytest

from atlas.api.computer_updates import computer_update
from atlas.integrations.cloud_computer import CloudComputer, CloudComputerError
from atlas.integrations.cloud_computer_types import Asker, ComputerUpdate
from tests.waits import HANG_GUARD

pytestmark = pytest.mark.anyio

OPEN_EDITOR = {"app": "editor", "path": "work/check.txt"}
# The cloud computer's own word for the user, in its control state and refusals.
USER_HOLDS = "rep"  # allow-word: rep - the cloud computer's word


def listening(respond: httpx.MockTransport) -> tuple[CloudComputer, list[ComputerUpdate]]:
    heard: list[ComputerUpdate] = []
    computer = CloudComputer("http://cloud.test", "test-key", transport=respond)
    computer.listen(lambda session, update: heard.append(update))
    return computer, heard


async def test_the_users_take_over_of_one_task_never_says_they_hold_the_next() -> None:
    def respond(request: httpx.Request) -> httpx.Response:
        if request.url.path == "/screen/take-over":
            return httpx.Response(200, json={"holder": USER_HOLDS, "epoch": 1})
        return httpx.Response(200, json={"status": "running"})

    computer, heard = listening(httpx.MockTransport(respond))
    try:
        await computer.computer("open", OPEN_EDITOR, Asker("chat", "chat", "task-a", 0))
        await computer.take_over("chat", "task-a")
        assert computer_update(heard[-1]).held_by == "user"

        await computer.computer("open", OPEN_EDITOR, Asker("chat", "chat", "task-b", 0))
    finally:
        await computer.aclose()

    told = computer_update(heard[-1])
    assert (told.task_id, told.held_by) == ("task-b", "atlas")


async def test_a_refusal_because_the_user_holds_the_task_says_the_user_holds_it() -> None:
    def respond(request: httpx.Request) -> httpx.Response:
        if request.url.path == "/screen/control":
            return httpx.Response(200, json={"holder": USER_HOLDS, "epoch": 3})
        return httpx.Response(
            409,
            json={
                "error": "The user has control of the cloud computer: wait until they hand it back."
            },
        )

    computer, heard = listening(httpx.MockTransport(respond))
    try:
        with pytest.raises(CloudComputerError):
            await computer.navigate("https://example.com", Asker("chat", "chat", "task-a"))
    finally:
        await computer.aclose()

    told = computer_update(heard[-1])
    assert (told.task_id, told.held_by) == ("task-a", "user")


async def test_opening_the_screen_answers_at_once_and_the_holder_follows() -> None:
    answer_control = asyncio.Event()

    async def respond(request: httpx.Request) -> httpx.Response:
        if request.url.path == "/screen/control":
            await answer_control.wait()
            return httpx.Response(200, json={"holder": USER_HOLDS, "epoch": 2})
        return httpx.Response(200, json={"ticket": "ticket-1"})

    computer, heard = listening(httpx.MockTransport(respond))
    told = asyncio.Event()
    computer.listen(lambda session, update: told.set())
    try:
        # The holder's read waits on `answer_control`, so a ticket that waited for it would hang.
        ticket = await asyncio.wait_for(
            computer.screen_ticket(wake=False, task_id="task-a", session_id="chat"), HANG_GUARD
        )
        assert ticket == "ticket-1"

        answer_control.set()
        await asyncio.wait_for(told.wait(), HANG_GUARD)
    finally:
        await computer.aclose()

    assert [computer_update(update).held_by for update in heard] == ["user"]


def on_task(computer: CloudComputer, session: str, task: str) -> None:
    """`session` is on `task`, as an update naming it says."""
    computer.updates.tell(session, ComputerUpdate("ready", task_id=task))


def last_heard(heard: list[tuple[str, ComputerUpdate]], session: str) -> ComputerUpdate:
    return [update for told, update in heard if told == session][-1]


def following(
    respond: httpx.MockTransport,
) -> tuple[CloudComputer, list[tuple[str, ComputerUpdate]]]:
    heard: list[tuple[str, ComputerUpdate]] = []
    computer = CloudComputer("http://cloud.test", "test-key", transport=respond)
    computer.listen(lambda session, update: heard.append((session, update)))
    return computer, heard


async def test_a_recording_that_pauses_tells_every_session_on_its_task_the_user_holds_it() -> None:
    # A frame the cloud computer couldn't take safely pauses the recording and gives the task to
    # the user; its answer says so (`CaptureResult.control`).
    def respond(request: httpx.Request) -> httpx.Response:
        assert request.url.path == "/computer/record/status"
        return httpx.Response(
            200, json={"status": "paused", "control": {"holder": USER_HOLDS, "epoch": 4}}
        )

    computer, heard = following(httpx.MockTransport(respond))
    on_task(computer, "chat", "task-a")
    on_task(computer, "helper", "task-a")
    on_task(computer, "other-chat", "task-b")
    try:
        await computer.recordings.retained("task-a", 1, "recording-1", session_id="chat")
    finally:
        await computer.aclose()

    assert computer_update(last_heard(heard, "chat")).held_by == "user"
    assert computer_update(last_heard(heard, "helper")).held_by == "user"
    assert computer_update(last_heard(heard, "other-chat")).held_by == "atlas"


async def test_a_demonstration_starting_tells_its_chat_the_user_holds_the_task() -> None:
    def respond(request: httpx.Request) -> httpx.Response:
        return httpx.Response(
            200,
            json={
                "status": "recording",
                "partial": False,
                "detail": None,
                "control": {"holder": USER_HOLDS, "epoch": 2},
            },
        )

    computer, heard = following(httpx.MockTransport(respond))
    try:
        await computer.recordings.teaching("start", "task-a", 1, {"id": "demo"}, session_id="chat")
    finally:
        await computer.aclose()

    told = computer_update(last_heard(heard, "chat"))
    assert (told.held_by, told.state) == ("user", "rep_has_control")


async def test_a_deleted_task_is_no_longer_held_by_the_user() -> None:
    # Deleting a task on the cloud computer removes what it kept of it, its holder among it.
    def respond(request: httpx.Request) -> httpx.Response:
        if request.url.path == "/screen/take-over":
            return httpx.Response(200, json={"holder": USER_HOLDS, "epoch": 3})
        return httpx.Response(200, json={})

    computer, heard = following(httpx.MockTransport(respond))
    try:
        await computer.take_over("chat", "task-a")
        await computer.delete_task(Asker("chat", "chat", "task-a", 1))
    finally:
        await computer.aclose()

    assert computer_update(last_heard(heard, "chat")).held_by == "atlas"
    assert computer.updates.holder("task-a") == "atlas"


async def test_a_take_over_reaches_every_session_on_the_task_and_no_other() -> None:
    def respond(request: httpx.Request) -> httpx.Response:
        return httpx.Response(200, json={"holder": USER_HOLDS, "epoch": 1})

    computer, heard = following(httpx.MockTransport(respond))
    on_task(computer, "chat", "task-a")
    on_task(computer, "helper", "task-a")
    on_task(computer, "other-chat", "task-b")
    try:
        await computer.take_over("chat", "task-a")
    finally:
        await computer.aclose()

    assert computer_update(last_heard(heard, "helper")).held_by == "user"
    assert computer_update(last_heard(heard, "other-chat")).held_by == "atlas"
