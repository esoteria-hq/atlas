"""While Files is on for the user's Mac but macOS lets Atlas into none of its folders yet, work
Atlas starts on its own is offered no tool that reads them, and its Task note says why; a chat
the user started still is, so it can ask for the folders."""

from contextlib import closing
from typing import Any

import pytest
from fastapi.testclient import TestClient

from atlas.store.db import connect
from tests.api.fake_mac import mac_on_the_line
from tests.api.rpc import Rpc
from tests.api.test_instant_sources import eventually
from tests.api.test_mac_away_runs import LOOK_FOR_MAC_TOOLS, a_chat_looks, notes_sent, tools_found
from tests.fakes.fake_openai import FakeOpenAI
from tests.waits import quiet_for

type Json = dict[str, Any]

LOCKED = (
    "Files is on for Rowan's MacBook Pro, but no folder is open to Atlas yet, so work Atlas"
    " starts on its own can't read the Mac's documents until the user allows them."
)
FOLDER_TOOLS = ("SearchComputerFiles", "ListComputerFolder", "ListChangedComputerDocuments")


@pytest.fixture
def app_options() -> dict[str, Any]:
    return {"run_briefs": False, "observe_sources": True}


def _assessments(rpc: Rpc) -> list[Json]:
    return [t for t in rpc.call("task.list")["tasks"] if "device.ready" in t["instruction"]]


def _assessed(rpc: Rpc, count: int) -> list[Json]:
    return eventually(
        lambda: _assessments(rpc),
        lambda found: len(found) == count and all(t["status"] == "completed" for t in found),
    )


def _first_request_of_assessment(fake_openai: FakeOpenAI) -> Json:
    return next(body for body in fake_openai.requests if "device.ready" in str(body["input"]))


def test_an_assessment_while_no_folder_is_open_finds_no_files_tool_and_hears_why(
    client: TestClient, rpc: Rpc, fake_openai: FakeOpenAI
) -> None:
    fake_openai.reply(LOOK_FOR_MAC_TOOLS)
    fake_openai.reply("The Mac's folders aren't open yet; nothing to do.")

    with mac_on_the_line(client, "mac_files", files_open=[]):
        _assessed(rpc, 1)

    assert not any(name in tools_found(fake_openai) for name in FOLDER_TOOLS)
    assert LOCKED in notes_sent(_first_request_of_assessment(fake_openai))


def test_an_assessment_once_a_folder_is_open_finds_the_files_tools(
    client: TestClient, rpc: Rpc, fake_openai: FakeOpenAI
) -> None:
    fake_openai.reply(LOOK_FOR_MAC_TOOLS)
    fake_openai.reply("Nothing new on the Mac.")

    with mac_on_the_line(client, "mac_files", files_open=["documents"]):
        _assessed(rpc, 1)

    assert all(
        name in tools_found(fake_openai) for name in ("SearchComputerFiles", "ListComputerFolder")
    )
    assert "no folder is open" not in notes_sent(_first_request_of_assessment(fake_openai))


def test_a_chat_while_no_folder_is_open_still_finds_the_files_tools(
    client: TestClient, rpc: Rpc, fake_openai: FakeOpenAI
) -> None:
    fake_openai.reply("The Mac's folders aren't open yet; nothing to do.")
    with mac_on_the_line(client, "mac_files", files_open=[]):
        _assessed(rpc, 1)
        first = a_chat_looks(fake_openai, rpc)

    assert all(
        name in tools_found(fake_openai) for name in ("SearchComputerFiles", "ListComputerFolder")
    )
    assert "no folder is open" not in notes_sent(first)


def test_the_same_switches_said_again_start_no_new_assessment_until_a_folder_opens(
    client: TestClient, rpc: Rpc, fake_openai: FakeOpenAI
) -> None:
    fake_openai.reply("The Mac's folders aren't open yet; nothing to do.")
    with mac_on_the_line(client, "mac_files", files_open=[]) as mac:
        _assessed(rpc, 1)

        mac.switch("mac_files", files_open=[])
        mac.switch("mac_files", files_open=[])
        assert quiet_for(1.0, lambda: _observed() != 1)

        fake_openai.reply("Read what is new in Documents.")
        mac.switch("mac_files", files_open=["documents"])
        eventually(_observed, lambda count: count == 2)
        _assessed(rpc, 2)


def _observed() -> int:
    with closing(connect()) as database:
        return database.execute(
            "SELECT count(*) FROM proactive_observations WHERE source = 'device.ready'"
        ).fetchone()[0]


@pytest.mark.parametrize(
    ("connectors", "assess"),
    [
        (("mac_apps",), False),
        (("mac_screen_control",), False),
        (("mac_apps", "mac_screen_control"), False),
        (("mac_apps", "apple_notes"), True),
    ],
)
def test_control_only_device_does_not_queue_a_background_read(
    client: TestClient, connectors: tuple[str, ...], assess: bool
) -> None:
    from contextlib import closing

    from atlas.store import observations
    from atlas.store.db import connect

    with mac_on_the_line(client, *connectors, device_id="first"), closing(connect()) as db:
        assert (
            observations.recently_received(db, "device.ready", "device:first", "first", since=0)
            is assess
        )
