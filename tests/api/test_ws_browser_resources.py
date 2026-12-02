"""Browser-context retrieval uses exact requested scope and reconciles lost outcomes."""

import time

import pytest

from tests.api.cloud_computers import name_cloud_computer
from tests.api.rpc import Json, Rpc
from tests.api.tool_runs import browse, in_computer_use, run_tool, tool_output
from tests.fakes.fake_cloud_computer import FakeCloudComputer
from tests.fakes.fake_openai import FakeOpenAI, ToolCall
from tests.fakes.side_calls import is_side_call
from tests.waits import HANG_GUARD


@pytest.fixture(autouse=True)
def resource(fake_cloud_computer: FakeCloudComputer) -> None:
    name_cloud_computer()
    fake_cloud_computer.action_results["/browser/resource-evidence"] = {
        "digest": "test-resource",
        "context": {
            "operation": "fetch_observed_file",
            "resource": "https://crm.test/export",
            "name": "leads.csv",
            "ref": 7,
            "max_bytes": 50000000,
        },
    }
    fake_cloud_computer.action_results["/browser/fetch-file"] = {
        "download_updates": [{"path": "downloads/leads.csv", "name": "leads.csv", "size": 11}]
    }


def test_requested_resource_retrieval_preserves_file_evidence_and_exact_scope(
    fake_openai: FakeOpenAI, rpc: Rpc, fake_cloud_computer: FakeCloudComputer
) -> None:
    called = run_tool(
        fake_openai,
        rpc,
        "FetchPageFile",
        {"ref": 7, "intent": "Download the requested lead export"},
    )
    assert "error" not in called.result
    assert called.result["download_updates"][0]["path"] == "downloads/leads.csv"
    [sent] = [row for row in fake_cloud_computer.requests if row.path == "/browser/fetch-file"]
    assert sent.body["ref"] == 7 and sent.body["expected_evidence"] == "test-resource"
    assert sent.body["task_id"] and sent.body["epoch"] is not None
    assert "url" not in sent.body and "headers" not in sent.body
    assert "download_recovery" not in called.result


def test_current_document_download_uses_checked_page_evidence_without_a_supplied_url(
    fake_openai: FakeOpenAI, rpc: Rpc, fake_cloud_computer: FakeCloudComputer
) -> None:
    fake_cloud_computer.action_results["/browser/resource-evidence"]["context"] |= {
        "ref": None,
        "tag": "DOCUMENT",
    }
    called = run_tool(
        fake_openai, rpc, "FetchPageFile", {"intent": "Download the open raw lead export"}
    )
    assert "error" not in called.result
    assert called.result["download_updates"][0]["path"] == "downloads/leads.csv"
    [sent] = [row for row in fake_cloud_computer.requests if row.path == "/browser/fetch-file"]
    assert sent.body["ref"] is None
    assert sent.body["expected_evidence"] == "test-resource"
    assert "url" not in sent.body and "headers" not in sent.body


def test_requested_download_name_reaches_both_scope_and_dispatch(
    fake_openai: FakeOpenAI, rpc: Rpc, fake_cloud_computer: FakeCloudComputer
) -> None:
    called = run_tool(
        fake_openai,
        rpc,
        "FetchPageFile",
        {"intent": "Download this raw file under my requested name", "name": "requested.md"},
    )
    assert "error" not in called.result
    requests = [
        r
        for r in fake_cloud_computer.requests
        if r.path in {"/browser/resource-evidence", "/browser/fetch-file"}
    ]
    assert {r.path for r in requests} == {"/browser/resource-evidence", "/browser/fetch-file"}
    assert all(r.body.get("name") == "requested.md" for r in requests)


@pytest.mark.parametrize("failure", ["timeout", "server"])
def test_resource_outcome_loss_requires_inspection_without_another_fetch(
    fake_openai: FakeOpenAI, rpc: Rpc, fake_cloud_computer: FakeCloudComputer, failure: str
) -> None:
    if failure == "timeout":
        fake_cloud_computer.times_out_next("/browser/fetch-file")
    else:
        fake_cloud_computer.refuse_next("/browser/fetch-file", 504, "Transfer interrupted")
    task = _fetched_in_the_background(fake_openai, rpc, "Download this requested lead export once")

    assert task["wait_reason"] == "reconciliation"
    assert task["steps"][-1]["status"] == "uncertain"
    assert rpc.call("task.continue", {"task_id": task["id"]})["accepted"] is False
    assert (
        len([row for row in fake_cloud_computer.requests if row.path == "/browser/fetch-file"]) == 1
    )


def _fetched_in_the_background(fake_openai: FakeOpenAI, rpc: Rpc, asked: str) -> Json:
    """The chat hands the requested export to a computerUse Subagent it doesn't wait for, which
    fetches it once: that Subagent's task once it stops running."""

    def chat(body: Json) -> bool:
        return not in_computer_use(body) and not is_side_call(body)

    start = {"subagent_type": "computerUse", "description": "The export", "prompt": asked}
    fake_openai.reply(ToolCall("Task", start), when=chat)
    fake_openai.reply("Fetching the export.", when=chat)
    fake_openai.fallback_reply("The transfer needs inspection.", when=chat)
    fake_openai.reply(
        ToolCall("FetchPageFile", {"ref": 7, "intent": "Download the requested lead export"}),
        when=in_computer_use,
    )
    fake_openai.reply("Status: blocked\nThe transfer needs inspection.", when=in_computer_use)
    rpc.submit(rpc.call("session.create")["session_id"], asked)
    deadline = time.monotonic() + HANG_GUARD
    while True:
        [child] = [task for task in rpc.call("task.list")["tasks"] if task["parent_id"]]
        if child["status"] not in {"ready", "running"}:
            return child
        assert time.monotonic() < deadline, child["status"]
        time.sleep(0.05)


def test_resource_discovery_exposes_only_observed_ref_and_bounded_size(
    fake_openai: FakeOpenAI, rpc: Rpc
) -> None:
    # Only the computerUse Subagent drives the browser, so it is the one that discovers this.
    browse(
        fake_openai,
        rpc,
        "Find how to fetch a file from a page",
        ToolCall(
            "GetDynamicTools",
            {"namespace": "cloud-computer", "toolName": "FetchPageFile"},
            call_id="describe",
        ),
    )
    schema = tool_output(fake_openai, "describe")
    properties = schema["parameters"]["properties"]
    assert {"ref", "intent", "max_bytes", "name"} == set(properties)
    assert properties["max_bytes"]["maximum"] == 50000000


def test_failed_resource_transfer_directs_inspection_of_the_actual_download_control(
    fake_openai: FakeOpenAI, rpc: Rpc, fake_cloud_computer: FakeCloudComputer
) -> None:
    fake_cloud_computer.action_results["/browser/fetch-file"] = {
        "download_status": [
            {
                "id": "requested-export",
                "name": "leads.csv",
                "state": "failed",
                "received": 0,
                "total": 0,
                "file": None,
                "detail": "Transfer failed, exceeded its limit or was incomplete.",
            }
        ]
    }
    called = run_tool(
        fake_openai, rpc, "FetchPageFile", {"ref": 7, "intent": "Download the lead export"}
    )
    assert called.result["download_status"][0]["state"] == "failed"
    assert called.result["download_recovery"]["action"] == "inspect_download_control"
    assert "download_updates" not in called.result
    assert len([r for r in fake_cloud_computer.requests if r.path == "/browser/fetch-file"]) == 1


@pytest.mark.parametrize("state", ["progressing", "unknown", "completed"])
def test_other_transfer_outcomes_do_not_invite_another_download(
    fake_openai: FakeOpenAI,
    rpc: Rpc,
    fake_cloud_computer: FakeCloudComputer,
    state: str,
) -> None:
    fake_cloud_computer.action_results["/browser/fetch-file"] = {
        "download_status": [
            {
                "id": "earlier-failure",
                "name": "leads.csv",
                "state": "failed",
                "received": 0,
                "total": 0,
                "file": None,
                "detail": "Earlier transfer failed.",
            },
            {
                "id": "current-transfer",
                "name": "leads.csv",
                "state": state,
                "received": 11 if state == "completed" else 5,
                "total": 11,
                "file": (
                    {"path": "downloads/leads.csv", "name": "leads.csv", "size": 11}
                    if state == "completed"
                    else None
                ),
                "detail": "",
            },
        ]
    }
    called = run_tool(
        fake_openai, rpc, "FetchPageFile", {"ref": 7, "intent": "Download the lead export"}
    )
    assert called.result["download_status"][1]["state"] == state
    assert "download_recovery" not in called.result
    assert len([r for r in fake_cloud_computer.requests if r.path == "/browser/fetch-file"]) == 1


def test_a_completed_file_update_prevents_recovery_guidance_from_earlier_failures(
    fake_openai: FakeOpenAI, rpc: Rpc, fake_cloud_computer: FakeCloudComputer
) -> None:
    fake_cloud_computer.action_results["/browser/fetch-file"] = {
        "download_status": [
            {
                "id": "earlier-failure",
                "name": "leads.csv",
                "state": "failed",
                "received": 0,
                "total": 0,
                "file": None,
                "detail": "Earlier transfer failed.",
            }
        ],
        "download_updates": [{"path": "downloads/leads.csv", "name": "leads.csv", "size": 11}],
    }
    called = run_tool(
        fake_openai, rpc, "FetchPageFile", {"ref": 7, "intent": "Download the lead export"}
    )
    assert called.result["download_updates"][0]["path"] == "downloads/leads.csv"
    assert "download_recovery" not in called.result
