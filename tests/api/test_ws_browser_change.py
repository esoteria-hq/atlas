"""What an action did to the page reaches the model as one short line."""

import pytest

from tests.api.cloud_computers import name_cloud_computer
from tests.api.rpc import Rpc
from tests.api.tool_runs import run_tool
from tests.fakes.fake_cloud_computer import FakeCloudComputer
from tests.fakes.fake_openai import FakeOpenAI


@pytest.mark.parametrize(
    ("change", "line"),
    [
        ("navigated", "navigated to https://crm.example/leads/7"),
        ("changed", "page changed"),
        ("none", "no change"),
        ("loading", "a new page was still loading"),
    ],
)
def test_a_click_says_what_it_did_to_the_page(
    fake_openai: FakeOpenAI,
    rpc: Rpc,
    fake_cloud_computer: FakeCloudComputer,
    change: str,
    line: str,
) -> None:
    name_cloud_computer()
    fake_cloud_computer.action_results["/browser/click"] = {
        "url": "https://crm.example/leads/7",
        "title": "Lead",
        "snapshot": "Dana Smith",
        "change": change,
    }
    called = run_tool(fake_openai, rpc, "ClickElement", {"ref": 7})
    assert called.result["change"] == line


def test_a_read_says_nothing_about_change(
    fake_openai: FakeOpenAI, rpc: Rpc, fake_cloud_computer: FakeCloudComputer
) -> None:
    name_cloud_computer()
    fake_cloud_computer.action_results["/browser/click"] = {
        "url": "https://crm.example/leads/7",
        "title": "Lead",
        "snapshot": "Dana Smith",
    }
    called = run_tool(fake_openai, rpc, "ClickElement", {"ref": 7})
    assert "change" not in called.result
