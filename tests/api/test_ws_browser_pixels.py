"""Visual browser fallback reaches the computerUse Subagent as words while screenshots stay in
side calls."""

import json

import pytest

from tests.api.cloud_computers import name_cloud_computer
from tests.api.rpc import Rpc
from tests.api.test_ws_browser_actions import browsed, subagent
from tests.api.test_ws_browser_vision import JPEG
from tests.api.tool_runs import browse, run_tool, tool_output
from tests.fakes.fake_cloud_computer import FakeCloudComputer
from tests.fakes.fake_openai import FakeOpenAI, ToolCall
from tests.fakes.side_calls import is_vision_call


def test_observe_then_click_a_visual_browser_control(
    fake_openai: FakeOpenAI, rpc: Rpc, fake_cloud_computer: FakeCloudComputer
) -> None:
    name_cloud_computer()
    url = "https://crm.test/board"
    fake_cloud_computer.page(url, title="Lead board", snapshot="Canvas lead board")
    fake_cloud_computer.picture = JPEG
    fake_openai.reply("Save lead is at (80,70).", when=is_vision_call)
    session = browse(
        fake_openai,
        rpc,
        "Save this lead on the board",
        ToolCall("OpenUrl", {"url": url}, call_id="open"),
        ToolCall("LocatePageTarget", {"question": "Locate Save lead"}, call_id="observe"),
        ToolCall(
            "ClickPoint",
            {
                "observation_id": "browser-observation-1",
                "x": 80,
                "y": 70,
                "intent": "Save this lead",
            },
            call_id="click",
        ),
    )
    assert "error" not in tool_output(fake_openai, "click")
    observed = tool_output(fake_openai, "observe")
    assert observed["observation_id"] == "browser-observation-1"
    assert observed["width"] == 1280 and observed["height"] == 800
    assert "(80,70)" in observed["answer"]
    (vision,) = [body for body in fake_openai.side_requests if is_vision_call(body)]
    assert "1280" in json.dumps(vision) and JPEG in json.dumps(vision)
    assert all(JPEG not in json.dumps(body) for body in fake_openai.requests)
    assert JPEG not in json.dumps(rpc.call("session.history", {"session_id": session}))
    sent = next(
        request
        for request in fake_cloud_computer.requests
        if request.path == "/browser/click-pixel"
    )
    assert sent.body["x"] == 80 and sent.body["y"] == 70
    assert sent.body["expected_evidence"] == "test-pixel-target"
    assert sent.body["task_id"] and sent.body["epoch"] is not None


def test_a_visual_click_without_this_tasks_observation_is_refused(
    fake_openai: FakeOpenAI, rpc: Rpc, fake_cloud_computer: FakeCloudComputer
) -> None:
    name_cloud_computer()
    called = run_tool(
        fake_openai,
        rpc,
        "ClickPoint",
        {"observation_id": "another-task", "x": 80, "y": 70, "intent": "Save lead"},
    )
    assert "Look at the page with LocatePageTarget first" in called.result["error"]
    assert not any(
        request.path == "/browser/click-pixel" for request in fake_cloud_computer.requests
    )


@pytest.mark.parametrize(
    ("name", "arguments", "fix"),
    [
        (
            "ClickPoint",
            {"observation_id": "never-looked", "x": 80, "y": 70, "intent": "Save lead"},
            "Look at the page with LocatePageTarget first, then use the observation_id it returns",
        ),
        (
            "DragPoint",
            {"observation_id": "never-looked", "path": [[10, 10], [90, 10]], "intent": "Slide"},
            "Look at the page with LocatePageTarget first, then use the observation_id it returns",
        ),
        (
            "Computer",
            {"action": "click", "observation_id": "never-looked", "x": 9, "y": 9, "intent": "Save"},
            "Take a screenshot with Computer first, then use the observation_id it returns",
        ),
        (
            "FetchPageFile",
            {"ref": 0, "intent": "Download the export"},
            "Use a file link's number from your latest read of the page",
        ),
    ],
)
def test_an_input_before_a_look_is_told_plainly_to_look_first(
    fake_openai: FakeOpenAI,
    rpc: Rpc,
    fake_cloud_computer: FakeCloudComputer,
    name: str,
    arguments: dict[str, object],
    fix: str,
) -> None:
    """Grok Bot's browser errors name the fix ("Take a fresh browser_snapshot and use a ref from
    it", grok-re sand-browser-driver.mjs:1186-1193); a raw ValueError reached the model as "Tool
    execution failed: ValueError: Observe this task's browser before applying input."."""
    name_cloud_computer()
    called = run_tool(fake_openai, rpc, name, arguments)

    error = called.result["error"]
    assert fix in error, error
    assert "Tool execution failed" not in error and "ValueError" not in error, error
    assert not any(
        request.path.endswith(("-pixel", "/computer/action"))
        for request in fake_cloud_computer.requests
    )


@pytest.mark.parametrize("failure", ["timeout", "server error"])
@pytest.mark.parametrize("operation", ["click", "drag"])
def test_unconfirmed_visual_input_pauses_without_replaying(
    fake_openai: FakeOpenAI,
    rpc: Rpc,
    fake_cloud_computer: FakeCloudComputer,
    failure: str,
    operation: str,
) -> None:
    name_cloud_computer()
    fake_cloud_computer.picture = JPEG
    endpoint = f"/browser/{operation}-pixel"
    if failure == "timeout":
        fake_cloud_computer.times_out_next(endpoint)
    else:
        fake_cloud_computer.refuse_next(endpoint, 503, "Execution changed")
    fake_openai.reply("Save lead is at (80,70).", when=is_vision_call)
    _, events = browsed(
        fake_openai,
        rpc,
        "Save this lead once",
        ToolCall("LocatePageTarget", {"question": "Locate Save lead"}, call_id="observe"),
        ToolCall(
            f"browser_{operation}_pixel",
            {
                "observation_id": "browser-observation-1",
                "intent": "Save lead",
                **(
                    {"x": 80, "y": 70}
                    if operation == "click"
                    else {"path": [{"x": 40, "y": 40}, {"x": 100, "y": 90}]}
                ),
            },
            call_id="click",
        ),
    )
    assert not any(event["type"] == "approval.request" for event in events)
    task = subagent(rpc)
    assert task["wait_reason"] == "reconciliation"
    assert task["steps"][-1]["status"] == "uncertain"
    assert rpc.call("task.continue", {"task_id": task["id"]})["accepted"] is False
    assert sum(request.path == endpoint for request in fake_cloud_computer.requests) == 1


@pytest.mark.parametrize(
    ("mode", "modifiers", "hold_ms"),
    [
        ("hover", [], None),
        ("right", ["Shift"], None),
        ("double", ["Control"], None),
        ("hold", [], 4000),
    ],
)
def test_visual_click_variants_retain_live_scope_and_complete_pointer_arguments(
    fake_openai: FakeOpenAI,
    rpc: Rpc,
    fake_cloud_computer: FakeCloudComputer,
    mode: str,
    modifiers: list[str],
    hold_ms: int | None,
) -> None:
    name_cloud_computer()
    fake_cloud_computer.picture = JPEG
    fake_openai.reply("The board target is at (80,70).", when=is_vision_call)
    click = {
        "observation_id": "browser-observation-1",
        "x": 80,
        "y": 70,
        "intent": "Use the requested board control",
        "mode": mode,
        "modifiers": modifiers,
        **({"hold_ms": hold_ms} if hold_ms else {}),
    }
    browse(
        fake_openai,
        rpc,
        "Use the requested board control",
        ToolCall("LocatePageTarget", {"question": "Locate the board target"}, call_id="observe"),
        ToolCall("ClickPoint", click, call_id="click"),
    )
    assert "error" not in tool_output(fake_openai, "click")
    sent = next(r for r in fake_cloud_computer.requests if r.path == "/browser/click-pixel")
    inspected = next(r for r in fake_cloud_computer.requests if r.path == "/browser/pixel-evidence")
    for request in (sent, inspected):
        assert request.body["mode"] == mode
        assert request.body["modifiers"] == modifiers
        assert request.body.get("hold_ms") == hold_ms
    assert sent.body["expected_evidence"] == "test-pixel-target"


def test_a_visual_drag_checks_the_complete_path_and_returns_its_page_outcome(
    fake_openai: FakeOpenAI, rpc: Rpc, fake_cloud_computer: FakeCloudComputer
) -> None:
    name_cloud_computer()
    fake_cloud_computer.picture = JPEG
    fake_cloud_computer.action_results["/browser/drag-pixel"] = {
        "snapshot": "Verified canvas stroke"
    }
    path = [{"x": 40, "y": 40}, {"x": 100, "y": 90}, {"x": 200, "y": 60}]
    fake_openai.reply("The canvas path is (40,40), (100,90), (200,60).", when=is_vision_call)
    drag = {
        "observation_id": "browser-observation-1",
        "path": path,
        "duration": 0.3,
        "intent": "Draw the requested stroke",
    }
    browse(
        fake_openai,
        rpc,
        "Draw the requested stroke",
        ToolCall(
            "LocatePageTarget", {"question": "Locate the requested stroke"}, call_id="observe"
        ),
        ToolCall("DragPoint", drag, call_id="drag"),
    )
    dragged = tool_output(fake_openai, "drag")
    assert "error" not in dragged
    assert "Verified canvas stroke" in dragged["snapshot"]
    sent = next(r for r in fake_cloud_computer.requests if r.path == "/browser/drag-pixel")
    inspected = next(
        r for r in fake_cloud_computer.requests if r.path == "/browser/gesture-evidence"
    )
    for request in (sent, inspected):
        assert request.body["path"] == path
        assert request.body["duration"] == 0.3
    assert sent.body["expected_evidence"] == "test-gesture-target"


def test_visual_words_do_not_authorize_input_after_the_page_changes_during_vision(
    fake_openai: FakeOpenAI, rpc: Rpc, fake_cloud_computer: FakeCloudComputer
) -> None:
    import base64
    import io

    from PIL import Image

    name_cloud_computer()
    fake_cloud_computer.picture = JPEG
    changed = io.BytesIO()
    Image.new("RGB", (64, 40), (0, 0, 0)).save(changed, "JPEG")

    def page_changes(body: dict[str, object]) -> bool:
        if not is_vision_call(body):
            return False
        fake_cloud_computer.picture = base64.b64encode(changed.getvalue()).decode()
        return True

    fake_openai.reply("The target was at (80,70).", when=page_changes)
    called = run_tool(fake_openai, rpc, "LocatePageTarget", {"question": "Locate the target"})
    assert "changed" in called.result["error"]
    assert "observation_id" not in called.result
    assert "answer" not in called.result
