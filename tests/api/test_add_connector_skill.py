"""The add-connector skill as a run follows it: its "find it" step is ask_to_connect's search, so
the run that loads the skill and searches gets the matching apps, connected or not, with no card."""

from tests.api.rpc import Rpc
from tests.api.tool_runs import tool_output
from tests.fakes.fake_openai import FakeOpenAI, ToolCall


def test_add_connectors_search_step_finds_the_app_with_no_card_and_the_run_carries_on(
    rpc: Rpc, fake_openai: FakeOpenAI
) -> None:
    fake_openai.reply(ToolCall("Skill", {"name": "add-connector"}, call_id="load"))
    fake_openai.reply(ToolCall("ask_to_connect", {"query": "notion"}, call_id="find"))
    fake_openai.reply("Notion isn't connected yet; I can ask you to connect it.")
    session = rpc.call("session.create")["session_id"]

    rpc.submit(session, "Connect Notion for me")

    step = tool_output(fake_openai, "load")["content"]
    assert "Call AskToConnect with query set to what you're after" in step
    assert "**`connected=no`**: connect it (step 3)." in step
    found = tool_output(fake_openai, "find")
    notion = found["matches"][0]
    assert (notion["id"], notion["name"], notion["connected"]) == ("notion", "Notion", "no")
    assert notion["available"] in {"yes", "no"}
    assert rpc.call("connect_card.list", {"session_id": session})["cards"] == []
    [task] = rpc.call("task.list", {"session_id": session})["tasks"]
    assert task["status"] == "completed"
