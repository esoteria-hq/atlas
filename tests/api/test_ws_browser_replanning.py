"""A page-changing action makes preplanned browser input wait for a new model observation."""

from tests.api.cloud_computers import name_cloud_computer
from tests.api.rpc import Rpc
from tests.api.tool_runs import Json, in_computer_use
from tests.fakes.fake_cloud_computer import FakeCloudComputer
from tests.fakes.fake_openai import FakeOpenAI, ToolCall
from tests.fakes.side_calls import is_side_call


def test_click_then_preplanned_type_replans_before_typing_into_a_changed_page(
    fake_openai: FakeOpenAI, rpc: Rpc, fake_cloud_computer: FakeCloudComputer
) -> None:
    name_cloud_computer()
    fake_cloud_computer.action_results["/browser/click"] = {
        "url": "https://crm.test/new-form",
        "snapshot": "[7]<input id=unrelated />",
    }

    def chat(body: Json) -> bool:
        return not in_computer_use(body) and not is_side_call(body)

    asked = "Open the contact form and update Priya's title."
    start = {
        "subagent_type": "computerUse",
        "description": "The contact form",
        "prompt": asked,
        "run_in_background": False,
    }
    fake_openai.reply(
        ToolCall("Task", start, call_id="start"),
        when=chat,
    )
    # The computerUse Subagent plans both inputs in one step.
    fake_openai.reply(
        ToolCall("ClickElement", {"ref": 21}, call_id="open-form"),
        ToolCall(
            "TypeIntoElement", {"ref": 7, "text": "Must not land here"}, call_id="obsolete-input"
        ),
        when=in_computer_use,
    )
    fake_openai.reply("The page changed; I will inspect the new form.", when=in_computer_use)
    fake_openai.fallback_reply("Done.", when=chat)
    session = rpc.call("session.create")["session_id"]
    rpc.submit(session, asked)
    assert len([r for r in fake_cloud_computer.requests if r.path == "/browser/click"]) == 1
    assert not any(r.path == "/browser/type" for r in fake_cloud_computer.requests)
    after_the_click = [body for body in fake_openai.requests if in_computer_use(body)][1]
    latest = str(after_the_click["input"])
    assert "obsolete-input" in latest
    assert "observe" in latest.lower() or "replan" in latest.lower()
