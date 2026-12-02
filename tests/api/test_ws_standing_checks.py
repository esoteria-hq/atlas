"""The user's chat keeps their standing checks in HEARTBEAT.md: asked to keep an eye out for
something, Atlas adds one line with UpdateStandingChecks, which the chat, a Compose press and the
round are offered (.scratch/proactivity/issues/16)."""

from atlas.store import heartbeat_file
from atlas.tools.registry import assemble_tools, capability_names
from tests.api.rpc import Rpc
from tests.fakes.fake_openai import FakeOpenAI, ToolCall

CHECK = "Watch for any card charge over $100"


def test_the_chat_compose_and_the_round_can_keep_standing_checks() -> None:
    for toolset in ("chat", "compose", "round"):
        tools, catalog = assemble_tools(toolset)
        assert "UpdateStandingChecks" in capability_names(tools, catalog), toolset


def test_asked_to_keep_an_eye_out_the_chat_adds_one_standing_check(
    fake_openai: FakeOpenAI, rpc: Rpc
) -> None:
    add = {
        "namespace": "atlas",
        "toolName": "UpdateStandingChecks",
        "arguments": {"action": "add", "check": CHECK},
    }
    fake_openai.reply(ToolCall("CallDynamicTool", add, call_id="add"))
    fake_openai.reply("I'll keep an eye out for charges over $100.")
    session = rpc.call("session.create")["session_id"]
    rpc.submit(session, "Keep an eye out for any card charge over $100")

    assert heartbeat_file.checks() == [CHECK]


def test_no_routine_run_or_subagent_keeps_standing_checks() -> None:
    from atlas.tools.registry import subagent_manifest

    tools, catalog = assemble_tools("routine")
    assert "UpdateStandingChecks" not in capability_names(tools, catalog)
    for subagent_type in ("executor", "knowledgeWork", "computerUse", "userComputerUse"):
        assert "UpdateStandingChecks" not in subagent_manifest(subagent_type).gives
