"""Browser field outcomes reach the model through the engine's task/tool interface."""

from tests.api.cloud_computers import name_cloud_computer
from tests.api.rpc import Rpc
from tests.api.tool_runs import run_tool
from tests.fakes.fake_cloud_computer import FakeCloudComputer
from tests.fakes.fake_openai import FakeOpenAI


def test_the_model_hears_when_the_page_reformats_typed_text(
    fake_openai: FakeOpenAI, rpc: Rpc, fake_cloud_computer: FakeCloudComputer
) -> None:
    name_cloud_computer()
    fake_cloud_computer.action_results["/browser/type"] = {
        "input": {"value": "1,234", "matches": False, "autocomplete": False, "truncated": False}
    }

    called = run_tool(fake_openai, rpc, "TypeIntoElement", {"ref": 7, "text": "1234"})

    assert called.result["input"] == {
        "value": "1,234",
        "matches": False,
        "autocomplete": False,
        "truncated": False,
    }


def test_requested_append_mode_reaches_the_cloud_browser(
    fake_openai: FakeOpenAI, rpc: Rpc, fake_cloud_computer: FakeCloudComputer
) -> None:
    name_cloud_computer()

    run_tool(fake_openai, rpc, "TypeIntoElement", {"ref": 7, "text": " world", "append": True})

    [edited] = [r for r in fake_cloud_computer.requests if r.path == "/browser/type"]
    assert edited.body["append"] is True
