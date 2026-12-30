"""Requested Screen outputs become ordinary retained downloadable results."""

from tests.api.cloud_computers import name_cloud_computer
from tests.api.rpc import Rpc
from tests.api.tool_runs import run_tool
from tests.fakes.fake_cloud_computer import FakeCloudComputer
from tests.fakes.fake_openai import FakeOpenAI, conversation
from tests.waits import HANG_GUARD


def test_requested_screenshot_is_published_without_model_image_history(
    fake_openai: FakeOpenAI, rpc: Rpc, fake_cloud_computer: FakeCloudComputer
) -> None:
    name_cloud_computer()
    fake_cloud_computer.file("downloads/screen-test.jpg", b"screen-output")
    result = run_tool(fake_openai, rpc, "Screenshot", {})
    assert result.result["file"]["kind"] == "image", result.result
    assert result.result["capture_type"] == "viewport_screenshot"
    files = rpc.call("artifact.list")["files"]
    assert len(files) == 1 and files[0]["name"] == "screen-test.jpg"
    assert all("jpeg_base64" not in str(conversation(request)) for request in fake_openai.requests)


def test_a_screenshot_for_further_work_stays_on_the_computer_unpublished(
    fake_openai: FakeOpenAI, rpc: Rpc, fake_cloud_computer: FakeCloudComputer
) -> None:
    name_cloud_computer()
    fake_cloud_computer.file("downloads/screen-test.jpg", b"screen-output")
    result = run_tool(fake_openai, rpc, "Screenshot", {"whole_page": True, "publish": False})
    assert result.result["path"] == "downloads/screen-test.jpg", result.result
    assert rpc.call("artifact.list")["files"] == []
    [shot] = [r for r in fake_cloud_computer.asked() if r.path == "/computer/screenshot"]
    assert shot.body["whole_page"] is True


def test_the_page_in_front_is_saved_as_a_pdf_download(
    fake_openai: FakeOpenAI, rpc: Rpc, fake_cloud_computer: FakeCloudComputer
) -> None:
    name_cloud_computer()
    fake_cloud_computer.file("downloads/page-test.pdf", b"%PDF-1.7 page")
    result = run_tool(fake_openai, rpc, "SavePageAsPdf", {"landscape": True})
    assert result.result["file"]["name"] == "page-test.pdf", result.result
    [printed] = [r for r in fake_cloud_computer.asked() if r.path == "/computer/page-pdf"]
    assert printed.body["landscape"] is True


def test_recording_stop_retains_and_recovery_does_not_duplicate_publication(
    fake_openai: FakeOpenAI,
    rpc: Rpc,
    fake_cloud_computer: FakeCloudComputer,
) -> None:
    from tests.fakes.fake_openai import ToolCall

    name_cloud_computer()
    fake_cloud_computer.file("downloads/screen-demo.mp4", b"guarded-encoded-frames")
    fake_cloud_computer.recording_active = True
    fake_openai.reply(ToolCall("RecordScreen", {"seconds": 120}, call_id="record-call"))
    session = rpc.call("session.create")["session_id"]
    rpc.call("prompt.submit", {"session_id": session, "text": "Record this requested demo"})
    assert fake_cloud_computer.capture_started.wait(HANG_GUARD)
    task = rpc.call("task.list", {"session_id": session})["tasks"][0]
    rpc.call("task.stop", {"task_id": task["id"]})
    rpc.events_until_complete()
    files = rpc.call("artifact.list")["files"]
    assert len(files) == 1 and files[0]["kind"] == "video", files
    recovered = run_tool(
        fake_openai,
        rpc,
        "PublishScreenRecording",
        {"task_id": task["id"], "call_id": "record-call"},
    )
    assert recovered.result["file"]["id"] == files[0]["id"], recovered.result
    assert len(rpc.call("artifact.list")["files"]) == 1


def test_paused_recording_waits_and_hand_back_resumes_with_fresh_task_authority(
    fake_openai: FakeOpenAI, rpc: Rpc, fake_cloud_computer: FakeCloudComputer
) -> None:
    from tests.fakes.fake_openai import ToolCall

    name_cloud_computer()
    fake_cloud_computer.file("downloads/screen-demo.mp4", b"guarded-encoded-frames")
    fake_cloud_computer.recording_paused = True
    fake_openai.reply(ToolCall("RecordScreen", {"seconds": 10}, call_id="record-call"))
    session = rpc.call("session.create")["session_id"]
    rpc.submit(session, "Record this requested demo")
    task = rpc.call("task.list", {"session_id": session})["tasks"][0]
    assert task["status"] == "waiting" and task["wait_reason"] == "sign-in", task
    assert not rpc.call("artifact.list")["files"]
    fake_openai.reply(
        ToolCall("PublishScreenRecording", {"task_id": task["id"], "call_id": "record-call"})
    )
    fake_openai.reply("Done.")
    rpc.call("screen.hand_back", {"session_id": session, "continue_session": True})
    rpc.events_until_complete()
    resumed = next(r for r in fake_cloud_computer.requests if r.path == "/computer/record/resume")
    claims = [r.body for r in fake_cloud_computer.requests if r.path == "/tasks/claim"]
    assert resumed.body["task_id"] == task["id"]
    assert resumed.body["epoch"] == claims[-1]["epoch"] > claims[0]["epoch"]
    assert len(rpc.call("artifact.list")["files"]) == 1


def test_recording_duration_boolean_uses_the_standard_default(
    fake_openai: FakeOpenAI, rpc: Rpc, fake_cloud_computer: FakeCloudComputer
) -> None:
    name_cloud_computer()
    fake_cloud_computer.file("downloads/screen-demo.mp4", b"guarded-encoded-frames")
    result = run_tool(fake_openai, rpc, "RecordScreen", {"seconds": True})
    assert result.result["file"]["kind"] == "video"
    request = next(r for r in fake_cloud_computer.requests if r.path == "/computer/record")
    assert request.body["seconds"] == 10


def test_chained_message_records_stops_and_recovers_on_its_browser_owner(
    fake_openai: FakeOpenAI, rpc: Rpc, fake_cloud_computer: FakeCloudComputer
) -> None:
    from tests.fakes.fake_openai import ToolCall

    name_cloud_computer()
    fake_cloud_computer.file("downloads/screen-demo.mp4", b"guarded-encoded-frames")
    session = rpc.call("session.create")["session_id"]
    fake_openai.reply("Ready.")
    rpc.submit(session, "First message")
    [first] = rpc.call("task.list", {"session_id": session})["tasks"]

    fake_cloud_computer.recording_active = True
    fake_openai.reply(ToolCall("RecordScreen", {"seconds": 120}, call_id="record-chained"))
    rpc.call("prompt.submit", {"session_id": session, "text": "Record the next step"})
    assert fake_cloud_computer.capture_started.wait(HANG_GUARD)
    tasks_now = rpc.call("task.list", {"session_id": session})["tasks"]
    second = next(task for task in tasks_now if task["id"] != first["id"])
    rpc.call("task.stop", {"task_id": second["id"]})
    rpc.events_until_complete(session_id=session)

    files = rpc.call("artifact.list")["files"]
    assert len(files) == 1 and files[0]["kind"] == "video", files

    fake_openai.reply(
        ToolCall(
            "PublishScreenRecording",
            {"task_id": second["id"], "call_id": "record-chained"},
        )
    )
    fake_openai.reply("Recovered.")
    rpc.submit(session, "Recover that recording")

    record_tasks = {
        r.body["task_id"]
        for r in fake_cloud_computer.requests
        if r.path in {"/computer/record", "/computer/record/status", "/computer/record/stop"}
    }
    file_tasks = {
        r.body["task_id"]
        for r in fake_cloud_computer.requests
        if r.path in {"/files/info", "/files/read"}
    }
    assert record_tasks == {first["id"]}
    assert file_tasks == {first["id"]}
    assert len(rpc.call("artifact.list")["files"]) == 1


def test_recover_without_call_id_selects_latest_recording_when_task_recorded_twice(
    fake_openai: FakeOpenAI, rpc: Rpc, fake_cloud_computer: FakeCloudComputer
) -> None:
    import hashlib

    from tests.fakes.fake_openai import ToolCall

    name_cloud_computer()
    fake_cloud_computer.file("downloads/screen-demo.mp4", b"guarded-encoded-frames")
    fake_openai.reply(ToolCall("RecordScreen", {"seconds": 10}, call_id="record-1"))
    fake_openai.reply(ToolCall("RecordScreen", {"seconds": 10}, call_id="record-2"))
    fake_openai.reply("Recorded both.")
    session = rpc.call("session.create")["session_id"]
    rpc.submit(session, "Record two clips")
    [task] = rpc.call("task.list", {"session_id": session})["tasks"]

    recovered = run_tool(fake_openai, rpc, "PublishScreenRecording", {"task_id": task["id"]})

    assert "error" not in recovered.result, recovered.result
    expected_id = hashlib.sha256(f"{task['id']}\0record-2".encode()).hexdigest()
    recover_calls = [
        r.body["recording_id"]
        for r in fake_cloud_computer.requests
        if r.path in {"/computer/record/stop", "/computer/record/status"}
    ]
    assert recover_calls[-1] == expected_id
