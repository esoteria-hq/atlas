"""Completed browser files reach the model through the task/tool interface."""

from tests.api.cloud_computers import name_cloud_computer
from tests.api.rpc import Rpc
from tests.api.tool_runs import run_tool
from tests.fakes.fake_cloud_computer import FakeCloudComputer
from tests.fakes.fake_openai import FakeOpenAI


def test_click_reports_the_task_file_that_can_be_inspected(
    fake_openai: FakeOpenAI, rpc: Rpc, fake_cloud_computer: FakeCloudComputer
) -> None:
    name_cloud_computer()
    fake_cloud_computer.action_results["/browser/click"] = {
        "download_updates": [
            {
                "path": "downloads/leads.csv",
                "name": "leads.csv",
                "size": 11,
                "attribution": "unconfirmed",
            }
        ]
    }
    called = run_tool(fake_openai, rpc, "ClickElement", {"ref": 7})
    assert called.result["download_updates"] == [
        {
            "path": "downloads/leads.csv",
            "name": "leads.csv",
            "size": 11,
            "attribution": "unconfirmed",
        }
    ]
