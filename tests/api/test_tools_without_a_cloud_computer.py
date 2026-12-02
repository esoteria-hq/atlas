"""With no cloud computer in the profile, the engine is given none, and a tool that runs on one
stays offered and answers what to do instead, never an error about inspecting it
(.scratch/verification-2026-11-03/issues/11-tools-without-cloud-computer.md)."""

from typing import Any

import pytest

from tests.api.rpc import Rpc
from tests.api.tool_runs import run_tool
from tests.fakes.fake_openai import FakeOpenAI, ToolCall, conversation, prompt_sent


class _NoCloudComputer:
    """What the engine is given when config.yaml names no cloud computer."""

    def client(self) -> None:
        return None


@pytest.fixture
def fake_cloud_computer() -> Any:
    return _NoCloudComputer()


def test_a_command_says_there_is_no_cloud_computer_and_what_to_do_instead(
    fake_openai: FakeOpenAI, rpc: Rpc
) -> None:
    called = run_tool(fake_openai, rpc, "Shell", {"command": "ls"})

    assert "no cloud computer" in called.result["error"]
    assert "ListMachines" in called.result["error"]
    assert "inspect" not in called.result["error"]
    assert "admin" not in called.result["error"]


def test_a_screenshot_says_there_is_no_cloud_computer_and_names_no_admin(
    fake_openai: FakeOpenAI, rpc: Rpc
) -> None:
    called = run_tool(fake_openai, rpc, "Screenshot", {})

    assert "no cloud computer" in called.result["error"]
    assert "admin" not in called.result["error"]


def test_attaching_a_cloud_file_says_to_attach_a_file_atlas_made_by_its_id(
    fake_openai: FakeOpenAI, rpc: Rpc
) -> None:
    fake_openai.reply(
        ToolCall(
            "SendToUser", {"type": "attachment", "url": "file:///data/home/chats/Acme/pilot.pptx"}
        )
    )
    fake_openai.reply(ToolCall("SendToUser", {"content": "It's on its card.", "end_turn": True}))
    session = rpc.call("session.create")["session_id"]

    rpc.submit(session, "Send me the deck")

    [result] = [item for item in conversation(fake_openai.requests[1]) if "output" in item]
    assert "no cloud computer" in result["output"]
    assert "by its id" in result["output"]


def test_no_browser_subagent_is_offered_or_started(fake_openai: FakeOpenAI, rpc: Rpc) -> None:
    fake_openai.reply(
        ToolCall(
            "Task",
            {
                "subagent_type": "computerUse",
                "description": "Open HubSpot",
                "prompt": "Open app.hubspot.com and hand the user the sign-in.",
            },
        )
    )
    fake_openai.reply(ToolCall("SendToUser", {"content": "I can't.", "end_turn": True}))
    session = rpc.call("session.create")["session_id"]

    rpc.submit(session, "Connect my HubSpot and pull my open deals")

    request = fake_openai.requests[0]
    [task] = [tool for tool in request["tools"] if tool["name"] == "Task"]
    assert "- computerUse:" not in task["description"]
    assert "- computerUse:" not in str(prompt_sent(request))
    [result] = [item for item in conversation(fake_openai.requests[1]) if "output" in item]
    assert "no cloud computer" in result["output"]
    assert rpc.call("task.list", {"session_id": session})["tasks"][0]["parent_id"] is None
