"""Who holds the cloud computer, as each `computer.update` says it: one holder per task."""

import asyncio

import httpx
import pytest

from atlas.api.computer_updates import computer_update
from atlas.integrations.cloud_computer import CloudComputer, CloudComputerError
from atlas.integrations.cloud_computer_types import Asker, ComputerUpdate
from tests.waits import HANG_GUARD

pytestmark = pytest.mark.anyio

OPEN_EDITOR = {"app": "editor", "path": "work/check.txt"}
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


class _AtlasChromeService:
    """Atlas's Chrome's control of one task: Take over gives it to the user, the user closing its
    window gives it back; each move a new epoch. Each request to a path in `held` answers once
    the next of its events is set, in the order they came; `all_held` once none is left."""

    def __init__(self) -> None:
        self.holder, self.epoch = "atlas", 0
        self.held: dict[str, list[asyncio.Event]] = {}
        self.all_held = asyncio.Event()

    def moved(self, holder: str) -> dict[str, object]:
        self.holder, self.epoch = holder, self.epoch + 1
        return {"holder": holder, "epoch": self.epoch}

    async def respond(self, request: httpx.Request) -> httpx.Response:
        path = request.url.path
        if waits := self.held.get(path):
            wait = waits.pop(0)
            if not waits:
                self.all_held.set()
            await wait.wait()
        if path == "/screen/take-over":
            return httpx.Response(200, json=self.moved(USER_HOLDS))
        if path == "/screen/hand-back":
            return httpx.Response(200, json=self.moved("atlas"))
        if path == "/screen/control":
            return httpx.Response(200, json={"holder": self.holder, "epoch": self.epoch})
        return httpx.Response(409, json={"error": "The user has control of the browser."})


async def test_a_web_step_refused_after_the_close_still_lets_the_look_see_the_window_closed() -> (
    None
):
    service = _AtlasChromeService()
    computer = CloudComputer(
        "http://chrome.test", "test-key", transport=httpx.MockTransport(service.respond)
    )
    try:
        await computer.take_over("chat", "task-a")
        service.moved("atlas")
        with pytest.raises(CloudComputerError):
            await computer.navigate("https://example.com", Asker("chat", "chat", "task-a"))

        closed = await computer.closed_by_the_user("chat", "task-a")
    finally:
        await computer.aclose()

    assert closed is not None and closed.held_by == "atlas"


async def test_after_a_restart_atlas_holding_a_handed_over_task_reads_as_its_window_closed() -> (
    None
):
    service = _AtlasChromeService()
    service.moved(USER_HOLDS)
    service.moved("atlas")
    computer = CloudComputer(
        "http://chrome.test", "test-key", transport=httpx.MockTransport(service.respond)
    )
    try:
        closed = await computer.closed_by_the_user("chat", "task-a")
    finally:
        await computer.aclose()

    assert closed is not None and closed.held_by == "atlas"


async def test_while_a_second_press_of_a_chat_is_under_way_no_close_is_seen() -> None:
    service = _AtlasChromeService()
    computer = CloudComputer(
        "http://chrome.test", "test-key", transport=httpx.MockTransport(service.respond)
    )
    try:
        await computer.take_over("chat", "task-a")
        first, second = asyncio.Event(), asyncio.Event()
        service.held["/screen/hand-back"] = [first, second]
        handing = asyncio.create_task(computer.hand_back("chat", "task-a"))
        skipping = asyncio.create_task(computer.hand_back("chat", "task-a", declined=True))
        await asyncio.wait_for(service.all_held.wait(), HANG_GUARD)
        first.set()
        await asyncio.wait_for(handing, HANG_GUARD)

        closed = await computer.closed_by_the_user("chat", "task-a")
        second.set()
        await asyncio.wait_for(skipping, HANG_GUARD)
    finally:
        await computer.aclose()

    assert closed is None, "a look took the Skip still under way for a closed window"
