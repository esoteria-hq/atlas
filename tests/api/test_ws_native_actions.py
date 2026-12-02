"""Native file opening opens only a file that exists; requested private input runs with no card."""

from tests.api.cloud_computers import name_cloud_computer
from tests.api.rpc import Rpc
from tests.api.test_ws_browser_vision import JPEG
from tests.api.tool_runs import browse, run_tool, subagent_steps, tool_output
from tests.fakes.fake_cloud_computer import FakeCloudComputer
from tests.fakes.fake_openai import FakeOpenAI, ToolCall
from tests.fakes.side_calls import is_vision_call


def test_native_file_open_opens_the_file_it_names_in_the_work_folder(
    fake_openai: FakeOpenAI, rpc: Rpc, fake_cloud_computer: FakeCloudComputer
) -> None:
    name_cloud_computer()
    content = b"Sales checklist\n"
    fake_cloud_computer.file("work/checklist.txt", content)

    called = run_tool(
        fake_openai, rpc, "OpenCloudComputerApp", {"app": "editor", "path": "/work/checklist.txt"}
    )

    assert called.step["ok"] is True
    [opened] = [r for r in fake_cloud_computer.requests if r.path == "/computer/open"]
    assert opened.body["path"] == "work/checklist.txt"


def test_a_missing_native_file_is_reported_without_launching_an_app(
    fake_openai: FakeOpenAI, rpc: Rpc, fake_cloud_computer: FakeCloudComputer
) -> None:
    name_cloud_computer()

    called = run_tool(
        fake_openai, rpc, "OpenCloudComputerApp", {"app": "editor", "path": "work/missing.txt"}
    )

    assert called.step["ok"] is False
    assert "no file" in called.result["error"].lower()
    assert not any(r.path == "/computer/open" for r in fake_cloud_computer.requests)


def test_requested_private_editor_input_runs_without_approval(
    fake_openai: FakeOpenAI, rpc: Rpc, fake_cloud_computer: FakeCloudComputer
) -> None:
    name_cloud_computer()
    fake_cloud_computer.file("work/call-notes.txt", b"")
    fake_cloud_computer.picture = JPEG
    fake_openai.reply(
        "The private notes editor is focused and ready for text.", when=is_vision_call
    )
    session = browse(
        fake_openai,
        rpc,
        "Open my private call notes and enter: Priya prefers calls.",
        ToolCall(
            "OpenCloudComputerApp", {"app": "editor", "path": "work/call-notes.txt"}, call_id="a"
        ),
        ToolCall(
            "Computer",
            {"action": "screenshot", "question": "Inspect the private notes editor"},
            call_id="b",
        ),
        ToolCall(
            "Computer",
            {
                "observation_id": "native-observation-1",
                "intent": "Enter the requested notes in the private editor",
                "action": "type",
                "text": "Priya prefers calls.",
            },
            call_id="c",
        ),
        report="Status: done\nEntered the requested private notes.",
    )

    assert len(subagent_steps(rpc)) == 3
    for call_id in "abc":
        assert "error" not in tool_output(fake_openai, call_id), call_id
    assert rpc.call("approval.list")["cards"] == []
    [parent] = rpc.call("task.list", {"session_id": session})["tasks"]
    [child] = [task for task in rpc.call("task.list")["tasks"] if task["parent_id"]]
    [applied] = [r for r in fake_cloud_computer.requests if r.path == "/computer/action"]
    assert applied.body["observation_id"] == "native-observation-1"
    assert applied.body["text"] == "Priya prefers calls."
    # The Subagent works on the Screen of the chat's task that started it.
    assert child["parent_id"] == parent["id"]
    assert applied.body["session_id"] == session
    assert applied.body["task_id"] == parent["id"] and applied.body["epoch"] == 1


def test_chrome_native_refusal_exposes_browser_recovery_without_another_native_action(
    fake_openai: FakeOpenAI, rpc: Rpc, fake_cloud_computer: FakeCloudComputer
) -> None:
    name_cloud_computer()
    fake_cloud_computer.refuse_next(
        "/computer/observe",
        400,
        "Use browser DOM and vision tools for web pages.",
        surface="browser",
    )
    called = run_tool(
        fake_openai, rpc, "Computer", {"action": "screenshot", "question": "Read the page"}
    )
    assert called.result["surface"] == "browser"
    assert called.result["next_tools"] == [
        "ReadPageElements",
        "LocatePageTarget",
        "DragPoint",
    ]
    assert called.result["retry_native"] is False
    assert (
        len(
            [
                request
                for request in fake_cloud_computer.requests
                if request.path.startswith("/computer/")
            ]
        )
        == 1
    )


def test_computer_looks_then_clicks_on_the_cloud_computers_desktop(
    fake_openai: FakeOpenAI, rpc: Rpc, fake_cloud_computer: FakeCloudComputer
) -> None:
    name_cloud_computer()
    fake_cloud_computer.picture = JPEG
    fake_openai.reply("The Save button is at 640, 400.", when=is_vision_call)
    browse(
        fake_openai,
        rpc,
        "Save the open spreadsheet.",
        ToolCall("Computer", {"action": "screenshot", "question": "Where is Save?"}, call_id="a"),
        ToolCall(
            "Computer",
            {
                "action": "click",
                "observation_id": "native-observation-1",
                "intent": "Save the requested spreadsheet",
                "x": 640,
                "y": 400,
            },
            call_id="b",
        ),
        report="Status: done\nSaved.",
    )

    looked = tool_output(fake_openai, "a")
    assert looked["observation_id"] == "native-observation-1"
    assert looked["description"] == "The Save button is at 640, 400."
    assert "error" not in tool_output(fake_openai, "b")
    [applied] = [r for r in fake_cloud_computer.requests if r.path == "/computer/action"]
    assert (applied.body["action"], applied.body["x"], applied.body["y"]) == ("click", 640, 400)
    assert "question" not in applied.body and "intent" not in applied.body


def test_computers_old_names_still_look_and_apply_an_input(
    fake_openai: FakeOpenAI, rpc: Rpc, fake_cloud_computer: FakeCloudComputer
) -> None:
    name_cloud_computer()
    fake_cloud_computer.picture = JPEG
    fake_openai.reply("The editor is focused.", when=is_vision_call)
    browse(
        fake_openai,
        rpc,
        "Type the requested heading in the open editor.",
        ToolCall("computer_observe", {"question": "Is the editor focused?"}, call_id="a"),
        ToolCall(
            "computer_action",
            {
                "observation_id": "native-observation-1",
                "intent": "Type the requested heading",
                "action": "type",
                "text": "Q3 plan",
            },
            call_id="b",
        ),
        report="Status: done\nTyped.",
    )

    assert tool_output(fake_openai, "a")["observation_id"] == "native-observation-1"
    assert "error" not in tool_output(fake_openai, "b")
    [applied] = [r for r in fake_cloud_computer.requests if r.path == "/computer/action"]
    assert applied.body["text"] == "Q3 plan"
    assert [step["name"] for step in subagent_steps(rpc)] == ["Computer", "Computer"]
