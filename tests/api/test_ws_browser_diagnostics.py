"""Browser diagnostics remain typed untrusted evidence through the normal task transport."""

from tests.api.cloud_computers import name_cloud_computer
from tests.api.rpc import Rpc
from tests.api.test_ws_browser_actions import described
from tests.api.tool_runs import run_tool
from tests.fakes.fake_cloud_computer import FakeCloudComputer
from tests.fakes.fake_openai import FakeOpenAI


def test_diagnostics_preserve_failure_classes_limits_and_execution_identity(
    fake_openai: FakeOpenAI, rpc: Rpc, fake_cloud_computer: FakeCloudComputer
) -> None:
    name_cloud_computer()
    fake_cloud_computer.action_results["/browser/diagnostics"] = {
        "available": True,
        "source_id": "b" * 32,
        "entries": [{"kind": "http", "resource": "Fetch", "status": 503, "count": 2}],
        "omitted": 14,
        "limitation": "Only recent current-tab classified failures; no page values.",
    }
    result = run_tool(fake_openai, rpc, "ReadPageDiagnostics", {})
    assert result.result["available"] is True
    assert result.result["entries"][0]["status"] == 503 and result.result["omitted"] == 14
    assert result.result["source_id"] == "b" * 32 and result.result["untrusted"]
    [request] = [r for r in fake_cloud_computer.requests if r.path == "/browser/diagnostics"]
    assert request.body["task_id"] and request.body["epoch"] is not None
    description = described(fake_openai, rpc, "ReadPageDiagnostics")
    assert description["ReadPageDiagnostics"]["name"] == "ReadPageDiagnostics"
