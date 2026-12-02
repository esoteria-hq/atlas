"""The productivity fixture's cloud computer (`.claude/skills/verify-atlas/fixture_computer.py`):
the real machine broker on its socket puts the machine to sleep on root's word and its profile's
follow hears it, a wake goes through starting to ready, the pretend cloud computer doesn't answer
while asleep, and each browsing chat's computerUse Subagent opens its own page through the engine
(features/cloud-computer.md, Sleep, wake and per-task control)."""

import asyncio
import importlib
import sys
from pathlib import Path
from types import ModuleType

import httpx
import pytest

from atlas.integrations.machine_broker import MachineBroker
from atlas.machines import socket as broker_socket
from tests.api.cloud_computers import name_cloud_computer
from tests.api.rpc import Rpc
from tests.fakes.fake_cloud_computer import KEY, FakeCloudComputer
from tests.fakes.fake_openai import FakeOpenAI
from tests.waits import HANG_GUARD, until

SKILL = Path(__file__).resolve().parents[2] / ".claude/skills/verify-atlas"


@pytest.fixture
def fixture_computer(monkeypatch: pytest.MonkeyPatch) -> ModuleType:
    monkeypatch.setattr(sys, "path", [str(SKILL), *sys.path])
    # The fixture's broker takes every caller on its socket for the run's profile; put the kernel's
    # word back after the test.
    monkeypatch.setattr(broker_socket, "caller_named", broker_socket.caller_named)
    return importlib.import_module("fixture_computer")


@pytest.mark.anyio
async def test_roots_sleep_is_heard_by_the_follow_and_a_wake_goes_through_starting(
    fixture_computer: ModuleType,
) -> None:
    cloud = fixture_computer.CloudFixture(starting_for=0.3)
    try:
        broker = MachineBroker(cloud.broker.socket)
        awake = await broker.wake()
        following = asyncio.ensure_future(broker.follow(""))

        slept = cloud.control("sleep")
        decided = await asyncio.wait_for(following, HANG_GUARD)
        with pytest.raises(httpx.ConnectError):
            await cloud.computer.handle_async_request(
                httpx.Request("GET", "http://cloud-computer.test:8790/screen/control")
            )
        stages = [(await broker.wake()).state]
        deadline = asyncio.get_running_loop().time() + HANG_GUARD
        while stages[-1] != "ready" and asyncio.get_running_loop().time() < deadline:
            await asyncio.sleep(0.05)
            stages.append((await broker.wake()).state)
        starts = cloud.state()["machine"]["starts"]
    finally:
        await cloud.aclose()

    assert awake.state == "ready"
    assert slept["asleep"] is True and slept["machine"]["state"] == "stopped"
    assert decided.waking.state == "sleeping"
    assert stages[0] == "starting" and stages[-1] == "ready"
    assert starts == 1
    # Closed, nothing of it is left: no socket folder, no broker thread.
    assert not cloud.broker.folder.exists()
    assert not cloud.broker.running()


@pytest.mark.anyio
async def test_a_held_stop_is_answered_only_once_released(fixture_computer: ModuleType) -> None:
    """`fixture computer hold-stops` (features/routines.md, Pause and Resume pressed close
    together): a run's Stop waits on the pretend computer until `release-stops`."""
    cloud = fixture_computer.CloudFixture(starting_for=0.3)
    try:
        await MachineBroker(cloud.broker.socket).wake()
        cloud.control("hold-stops")
        stop = httpx.Request(
            "POST",
            "http://cloud-computer.test:8790/tasks/stop",
            json={"session_id": "s", "trigger": "job", "task_id": "t", "epoch": 1},
            headers={"authorization": f"Bearer {KEY}"},
        )
        answering = asyncio.ensure_future(cloud.computer.handle_async_request(stop))
        deadline = asyncio.get_running_loop().time() + HANG_GUARD
        while cloud.computer.stops_waiting != 1:
            assert asyncio.get_running_loop().time() < deadline
            await asyncio.sleep(0.05)
        assert not answering.done()

        released = cloud.control("release-stops")
        answer = await asyncio.wait_for(answering, HANG_GUARD)
    finally:
        await cloud.aclose()

    assert released["were_waiting"] == 1
    assert answer.status_code == 200


def test_each_browsing_chat_opens_its_own_page_on_the_cloud_computer(
    fixture_computer: ModuleType,
    rpc: Rpc,
    fake_openai: FakeOpenAI,
    fake_cloud_computer: FakeCloudComputer,
) -> None:
    name_cloud_computer()
    fixture_computer.browsing_chats(fake_openai, fake_cloud_computer)
    pages: dict[str, list[str | None]] = {}

    for words, (url, heading, _title) in fixture_computer.BROWSING.items():
        events = rpc.submit(rpc.call("session.create")["session_id"], words)
        said = [e["payload"]["content"] for e in events if e["type"] == "message.sent"]
        assert said[-1:] == [f"Its heading is “{heading}”."], events
        pages[url] = [
            e["payload"].get("page_url") for e in events if e["type"] == "computer.update"
        ]

    opened = [r.body["url"] for r in fake_cloud_computer.requests if r.path == "/browser/navigate"]
    assert opened == [url for url, *_ in fixture_computer.BROWSING.values()]
    # Each chat's window heard its own page: the chat used the cloud computer.
    assert all(url in pages[url] for url in opened), pages
    # Each has its own title, so the rail tells them apart.
    titles = {title for *_, title in fixture_computer.BROWSING.values()}
    assert until(lambda: titles <= {each["title"] for each in rpc.call("session.list")["sessions"]})


@pytest.mark.anyio
async def test_a_held_tasks_removal_waits_until_released_and_others_go(
    fixture_computer: ModuleType,
) -> None:
    """`fixture hold-cleanup` holds the cloud computer's removal of one task, as a chat's deletion
    meets it after its Stop (features/comebacks.md, Deleted mid-way); `release-cleanup` lets it
    go, and another task's removal never waits."""
    computer = fixture_computer.SleepingComputer(lambda: True)

    def removal(task_id: str) -> httpx.Request:
        return httpx.Request(
            "POST",
            "http://cloud-computer.test:8790/tasks/delete",
            json={"session_id": "chat", "trigger": "chat", "task_id": task_id, "epoch": 1},
            headers={"authorization": f"Bearer {KEY}"},
        )

    computer.hold_cleanup("comeback")
    other = await asyncio.wait_for(computer.handle_async_request(removal("opening")), HANG_GUARD)
    held = asyncio.ensure_future(computer.handle_async_request(removal("comeback")))
    deadline = asyncio.get_running_loop().time() + HANG_GUARD
    while computer.cleanup_reached != ["comeback"]:
        assert asyncio.get_running_loop().time() < deadline, "the removal never reached the hold"
        await asyncio.sleep(0.02)
    assert not held.done()

    assert computer.release_cleanup()["reached"] == ["comeback"]
    released = await asyncio.wait_for(held, HANG_GUARD)
    assert (other.status_code, released.status_code) == (200, 200)
