"""The video Subagents watch a video on Gemini, as Grok Bot's do: the video at its path on the
cloud computer goes with Grok Bot's video prompt to Gemini's generateContent, and its answer is
the report. Without Gemini's key, the video types aren't offered and Atlas says it can't watch
videos yet."""

import base64
import json
import time
from typing import Any

import httpx
import pytest

from atlas.harness import gemini_transport
from tests.api.cloud_computers import name_cloud_computer
from tests.api.grok_words import grok_words
from tests.api.message_uploads import upload
from tests.api.rpc import Json, Rpc
from tests.api.test_ws_message_files import send
from tests.fakes.fake_cloud_computer import FakeCloudComputer
from tests.fakes.fake_openai import FakeOpenAI, ToolCall, conversation, prompt_sent
from tests.fakes.side_calls import is_side_call
from tests.waits import HANG_GUARD

VIDEO = b"\x00\x00\x00\x18ftypmp42 a short demo"


def _start(
    subagent_type: str, call_id: str = "start", attached: object = "work/demo.mp4"
) -> ToolCall:
    return ToolCall(
        "Task",
        {
            "subagent_type": subagent_type,
            "description": "The demo video",
            "prompt": "Describe what is happening in the attached video, in detail.",
            "file_attachments": [attached],
        },
        call_id=call_id,
    )


def _offered(body: Json) -> list[str]:
    """The Subagent types a request's Task offers."""
    [start] = [tool for tool in body["tools"] if tool.get("name") == "Task"]
    return start["parameters"]["properties"]["subagent_type"]["enum"]


def _output(fake_openai: FakeOpenAI, call_id: str) -> Json:
    *_, item = (
        item
        for body in fake_openai.requests
        for item in conversation(body)
        if item.get("call_id") == call_id and item["type"] == "function_call_output"
    )
    return json.loads(item["output"])


@pytest.fixture
def gemini(monkeypatch: pytest.MonkeyPatch) -> list[httpx.Request]:
    """A fake Gemini that answers every call with one description; the calls it got."""
    calls: list[httpx.Request] = []

    def answer(request: httpx.Request) -> httpx.Response:
        calls.append(request)
        reply: dict[str, Any] = {
            "candidates": [{"content": {"parts": [{"text": "A person waves at the camera."}]}}],
            "usageMetadata": {"promptTokenCount": 1200, "candidatesTokenCount": 9},
        }
        return httpx.Response(200, json=reply)

    transport = httpx.MockTransport(answer)
    monkeypatch.setattr(gemini_transport, "client", lambda: httpx.AsyncClient(transport=transport))
    return calls


def test_watchvideo_sends_the_video_to_gemini_and_reports_its_answer(
    fake_openai: FakeOpenAI,
    rpc: Rpc,
    fake_cloud_computer: FakeCloudComputer,
    gemini: list[httpx.Request],
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setenv("GEMINI_API_KEY", "gemini-key")
    name_cloud_computer()
    fake_cloud_computer.file("work/demo.mp4", VIDEO)
    fake_openai.reply(_start("watchVideo"), when=lambda body: not is_side_call(body))
    fake_openai.fallback_reply("It shows a person waving.", when=lambda b: not is_side_call(b))
    session = rpc.call("session.create")["session_id"]

    rpc.submit(session, "What's in the demo video I put in work/demo.mp4?")
    deadline = time.monotonic() + HANG_GUARD
    while not all(t["status"] == "completed" for t in rpc.call("task.list")["tasks"]):
        assert time.monotonic() < deadline, rpc.call("task.list")["tasks"]
        time.sleep(0.05)

    [call] = gemini
    assert call.url.path.endswith("/models/gemini-3.1-pro:generateContent")
    assert call.headers["x-goog-api-key"] == "gemini-key"
    body = json.loads(call.content)
    told = body["systemInstruction"]["parts"][0]["text"]
    assert told.startswith("You are Atlas running as the watchVideo Subagent")
    # Cursor's video specialist, word for word with the parent agent in place of the coding agent.
    assert 'Your role is to serve as the parent agent\'s "eyes"' in told
    assert "### Responding to specific questions" in told
    assert "coding agent" not in told and grok_words(told) == []
    parts = body["contents"][0]["parts"]
    assert {
        "inline_data": {"mime_type": "video/mp4", "data": base64.b64encode(VIDEO).decode()}
    } in (parts)
    [child] = [t for t in rpc.call("task.list")["tasks"] if t["parent_id"]]
    assert child["result"] == "A person waves at the camera."
    # Nothing of the video Subagent's goes to the main model.
    opening = "You are Atlas running as the watchVideo Subagent"
    assert not any(prompt_sent(b).startswith(opening) for b in fake_openai.requests)
    # The main agent is told it can't watch videos itself, and offered the types that can.
    assert "You can't watch videos." in prompt_sent(fake_openai.requests[0])
    assert {"watchVideo", "videoReview"} <= set(_offered(fake_openai.requests[0]))


def test_a_video_the_user_sent_in_chat_goes_to_watchvideo_by_its_message_file_id(
    fake_openai: FakeOpenAI,
    rpc: Rpc,
    gemini: list[httpx.Request],
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setenv("GEMINI_API_KEY", "gemini-key")
    session = rpc.call("session.create")["session_id"]
    video = upload(rpc, session, "demo.mp4", VIDEO, "video/mp4", chunk=len(VIDEO))
    start = _start("watchVideo", attached={"message_file_id": video})
    fake_openai.reply(start, when=lambda body: not is_side_call(body))
    fake_openai.fallback_reply("It shows a person waving.", when=lambda b: not is_side_call(b))

    send(rpc, session, "What happens in this demo?", [video])
    deadline = time.monotonic() + HANG_GUARD
    while not gemini or not all(t["status"] == "completed" for t in rpc.call("task.list")["tasks"]):
        assert time.monotonic() < deadline, rpc.call("task.list")["tasks"]
        time.sleep(0.05)

    [call] = gemini
    parts = json.loads(call.content)["contents"][0]["parts"]
    assert {
        "inline_data": {"mime_type": "video/mp4", "data": base64.b64encode(VIDEO).decode()}
    } in parts


def test_without_geminis_key_atlas_says_it_cant_watch_videos_yet(
    fake_openai: FakeOpenAI,
    rpc: Rpc,
    fake_cloud_computer: FakeCloudComputer,
    gemini: list[httpx.Request],
) -> None:
    name_cloud_computer()
    fake_cloud_computer.file("work/demo.mp4", VIDEO)
    fake_openai.reply(_start("watchVideo"), _start("executor", "to-executor"))
    fake_openai.reply("I can't watch it yet.")

    rpc.submit(rpc.call("session.create")["session_id"], "What's in work/demo.mp4?")

    # Not offered, and the main agent is told Atlas has no video model; a start naming one anyway
    # is refused in words.
    first = fake_openai.requests[0]
    assert not {"watchVideo", "videoReview"} & set(_offered(first))
    assert "Atlas has no video model yet" in prompt_sent(first)
    assert "watchVideo" not in prompt_sent(first)
    assert "can't watch videos" in _output(fake_openai, "start")["error"]
    assert "admin" not in _output(fake_openai, "start")["error"]
    assert (
        "Only watchVideo and videoReview take a video"
        in _output(fake_openai, "to-executor")["error"]
    )
    assert gemini == []
    assert not [t for t in rpc.call("task.list")["tasks"] if t["parent_id"]]


def test_a_teach_recording_watched_keeps_no_copy_in_the_chat(
    fake_openai: FakeOpenAI,
    rpc: Rpc,
    fake_cloud_computer: FakeCloudComputer,
    gemini: list[httpx.Request],
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """A Teach recording is deleted once Atlas has learned from it; no copy outlives it here."""
    from contextlib import closing

    from atlas.store.db import connect

    monkeypatch.setenv("GEMINI_API_KEY", "gemini-key")
    name_cloud_computer()
    recording = "teach-sessions/teach-20261102T120000Z-demo/demo.mp4"
    fake_cloud_computer.file(recording, VIDEO)
    fake_openai.reply(
        _start("watchVideo", attached=recording), when=lambda body: not is_side_call(body)
    )
    fake_openai.fallback_reply("It shows the steps.", when=lambda b: not is_side_call(b))
    session = rpc.call("session.create")["session_id"]

    rpc.submit(session, "Learn the task from the recording.")
    deadline = time.monotonic() + HANG_GUARD
    while not all(t["status"] == "completed" for t in rpc.call("task.list")["tasks"]):
        assert time.monotonic() < deadline, rpc.call("task.list")["tasks"]
        time.sleep(0.05)

    assert len(gemini) == 1
    with closing(connect()) as database:
        kept = database.execute(
            "SELECT COUNT(*) FROM message_files WHERE session_id=?", (session,)
        ).fetchone()[0]
    assert kept == 0
