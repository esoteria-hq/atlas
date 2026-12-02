"""Dialog outcomes and responses cross the same checked task/tool boundary as other input."""

import pytest

from tests.api.cloud_computers import name_cloud_computer
from tests.api.rpc import Rpc
from tests.api.test_ws_browser_actions import FORM, browsed, opened, subagent
from tests.api.tool_runs import browse, tool_output
from tests.fakes.fake_cloud_computer import FakeCloudComputer
from tests.fakes.fake_openai import FakeOpenAI, ToolCall, prompt_sent


def test_pending_confirmation_reaches_the_model_without_claiming_a_saved_record(
    fake_openai: FakeOpenAI, rpc: Rpc, fake_cloud_computer: FakeCloudComputer
) -> None:
    name_cloud_computer()
    fake_cloud_computer.page(FORM, title="Edit record", snapshot="[21]<button />Save")
    dialog = {
        "id": "dialog-1",
        "kind": "confirm",
        "message": "Save this record?",
        "state": "pending",
    }
    fake_cloud_computer.action_results["/browser/click"] = {"dialog": dialog, "snapshot": ""}
    result = opened(fake_openai, rpc, FORM, "ClickElement", {"ref": 21})
    assert result["dialog"] == dialog
    assert not result["snapshot"]


@pytest.mark.parametrize("evidence_valid", [True, False])
def test_responding_to_a_dialog_requires_live_evidence_for_this_task(
    fake_openai: FakeOpenAI,
    rpc: Rpc,
    fake_cloud_computer: FakeCloudComputer,
    evidence_valid: bool,
) -> None:
    name_cloud_computer()
    fake_cloud_computer.action_results["/browser/dialog-evidence"] = {
        "digest": "test-dialog",
        "context": {
            "operation": "resolve_website_dialog",
            "url": FORM,
            "dialog": {
                "id": "dialog-1",
                "kind": "confirm",
                "message": "Save requested record?",
                "state": "pending",
            },
        },
    }
    if not evidence_valid:
        fake_cloud_computer.refuse_next(
            "/browser/dialog-evidence", 403, "The dialog changed; observe it again."
        )
    _, events = browsed(
        fake_openai,
        rpc,
        "Save the updated record.",
        ToolCall(
            "AnswerPageDialog", {"dialog_id": "dialog-1", "accept": True}, call_id="dialog-response"
        ),
    )
    requests = [r for r in fake_cloud_computer.requests if r.path == "/browser/dialog"]
    assert bool(requests) == evidence_valid
    [inspection] = [r for r in fake_cloud_computer.requests if r.path == "/browser/dialog-evidence"]
    assert inspection.body["dialog_id"] == "dialog-1"
    assert not any(
        str(prompt_sent(body)).startswith("You check one action")
        for body in fake_openai.side_requests
    )
    result = tool_output(fake_openai, "dialog-response")
    if evidence_valid:
        assert requests[0].body["expected_evidence"] == "test-dialog"
        assert requests[0].body["task_id"] and requests[0].body["epoch"] >= 1
        assert "error" not in result
        assert not any(event["type"] == "approval.request" for event in events)
    else:
        assert "The dialog changed" in result["error"]


def test_a_lost_dialog_response_is_uncertain_and_never_replayed(
    fake_openai: FakeOpenAI, rpc: Rpc, fake_cloud_computer: FakeCloudComputer
) -> None:
    name_cloud_computer()
    fake_cloud_computer.action_results["/browser/dialog-evidence"] = {
        "digest": "test-dialog",
        "context": {
            "operation": "resolve_website_dialog",
            "dialog": {"id": "dialog-1", "kind": "confirm", "message": "Save this record?"},
        },
    }
    fake_cloud_computer.refuse_next("/browser/dialog", 503, "Reply lost after dispatch")
    browse(
        fake_openai,
        rpc,
        "Confirm the requested record save once.",
        ToolCall(
            "AnswerPageDialog", {"dialog_id": "dialog-1", "accept": True}, call_id="dialog-response"
        ),
        report="Inspect the save outcome before continuing.",
    )
    task = subagent(rpc)
    [response] = [step for step in task["steps"] if step["call_id"] == "dialog-response"]
    assert response["status"] == "uncertain"
    assert task["wait_reason"] == "reconciliation"
    assert len([r for r in fake_cloud_computer.requests if r.path == "/browser/dialog"]) == 1
