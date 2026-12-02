"""Causal new-tab feedback reaches the model with the returned working page."""

from tests.api.cloud_computers import name_cloud_computer
from tests.api.rpc import Rpc
from tests.api.tool_runs import run_tool
from tests.fakes.fake_cloud_computer import FakeCloudComputer
from tests.fakes.fake_openai import FakeOpenAI


def test_click_exposes_related_tab_and_ambiguity_feedback(
    fake_openai: FakeOpenAI, rpc: Rpc, fake_cloud_computer: FakeCloudComputer
) -> None:
    name_cloud_computer()
    new_tab = {
        "tab": 2,
        "url": "https://catalog.example/report",
        "title": "Report",
        "current": True,
    }
    fake_cloud_computer.action_results["/browser/click"] = {
        "url": new_tab["url"],
        "title": "Report",
        "snapshot": "Report ready",
        "new_tabs": [new_tab],
        "tab_notice": "Followed the related report tab.",
    }
    called = run_tool(fake_openai, rpc, "ClickElement", {"ref": 7})
    assert called.result["url"] == new_tab["url"]
    assert called.result["new_tabs"] == [new_tab]
    assert "related report" in called.result["tab_notice"]
