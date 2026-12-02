"""Who holds the cloud computer, as `computer.update` says it every time: a Hand back made on
another device reaches every window, and opening the Screen learns the holder from the cloud
computer itself, so "You're in control" never outlives the user's control."""

import pytest
from fastapi.testclient import TestClient

from tests.api.cloud_computers import name_cloud_computer
from tests.api.rpc import Rpc
from tests.api.test_ws_take_over import computer_updates
from tests.fakes.fake_cloud_computer import FakeCloudComputer
from tests.fakes.fake_openai import FakeOpenAI, ToolCall


@pytest.fixture(autouse=True)
def named() -> None:
    name_cloud_computer()


def test_a_hand_back_from_another_device_says_atlas_holds_the_cloud_computer(
    client: TestClient, rpc: Rpc
) -> None:
    session = rpc.call("session.create")["session_id"]
    rpc.call("screen.take_over", {"session_id": session})
    [taken] = computer_updates(rpc, 1)
    assert taken["held_by"] == "user"

    with client.websocket_connect("/ws") as other_device:
        Rpc(other_device).call("screen.hand_back", {"session_id": session})

    [handed_back] = computer_updates(rpc, 1)
    assert handed_back["held_by"] == "atlas"


def test_opening_the_screen_while_the_user_holds_it_says_the_user(
    rpc: Rpc, fake_cloud_computer: FakeCloudComputer
) -> None:
    # The user took over before this engine started, so only the cloud computer knows.
    fake_cloud_computer.controls.default = "rep"  # allow-word: rep - the cloud computer's own word
    session = rpc.call("session.create")["session_id"]

    rpc.call("screen.open", {"wake": False, "session_id": session})

    heard = computer_updates(rpc, 2)
    assert heard, "opening the Screen told the window nothing"
    assert heard[-1]["held_by"] == "user"


def test_a_recording_that_pauses_tells_the_window_the_user_holds_the_task_at_once(
    rpc: Rpc, fake_openai: FakeOpenAI, fake_cloud_computer: FakeCloudComputer
) -> None:
    # The cloud computer paused the recording and gave the task to the user itself; the window
    # hears it without opening the Screen.
    fake_cloud_computer.file("downloads/screen-demo.mp4", b"guarded-encoded-frames")
    fake_cloud_computer.recording_paused = True
    fake_openai.reply(ToolCall("RecordScreen", {"seconds": 10}, call_id="record-call"))
    session = rpc.call("session.create")["session_id"]

    events = rpc.submit(session, "Record this requested demo")

    told = [e["payload"] for e in events if e["type"] == "computer.update"]
    assert told and told[-1]["held_by"] == "user", told
    assert all(r.path != "/screen/control" for r in fake_cloud_computer.requests)


def test_a_demonstration_starting_tells_the_window_the_user_holds_the_task_at_once(
    rpc: Rpc, fake_openai: FakeOpenAI
) -> None:
    fake_openai.reply("Ready.")
    session = rpc.call("session.create")["session_id"]
    rpc.submit(session, "Prepare the cloud computer")

    rpc.call("teaching.start", {"id": "demo", "session_id": session})

    [told] = computer_updates(rpc, 1)
    assert told["held_by"] == "user"
