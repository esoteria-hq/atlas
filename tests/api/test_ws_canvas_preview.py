"""PreviewCanvas renders a compiled Canvas offscreen on a connected desktop app, inspects the
captured PNG visually, and optionally keeps a screenshot file to attach in chat."""

import base64

import pytest
from fastapi.testclient import TestClient

from tests.api.fake_mac import mac_on_the_line, start_run, tool_output
from tests.api.message_uploads import PIXEL
from tests.api.rpc import Json, Rpc
from tests.api.test_ws_canvases import PIPELINE
from tests.api.tool_runs import run_tool
from tests.fakes.fake_openai import FakeOpenAI, Hold, ToolCall, prompt_sent
from tests.fakes.side_calls import is_side_call

_PIXEL_B64 = base64.b64encode(PIXEL).decode()


def _is_look(body: Json) -> bool:
    return any(
        isinstance(item.get("content"), list)
        and any(part.get("type") == "input_image" for part in item["content"])
        for item in body.get("input", [])
        if isinstance(item, dict)
    )


def test_preview_canvas_renders_over_device_line_and_inspects_visually(
    client: TestClient, rpc: Rpc, fake_openai: FakeOpenAI
) -> None:
    made = run_tool(fake_openai, rpc, "WriteCanvas", {"contents": PIPELINE}).result
    canvas_id = made["canvas_id"]
    fake_openai.reply("The bars and table align cleanly with no overlap.", when=_is_look)

    with mac_on_the_line(client) as device:
        start_run(
            fake_openai,
            rpc,
            "PreviewCanvas",
            {"canvas_id": canvas_id, "viewport": "narrow", "theme": "dark"},
        )
        ask = device.next_ask()
        assert ask["method"] == "canvas.render"
        assert ask["params"]["width"] == 420
        assert ask["params"]["height"] == 800
        assert ask["params"]["theme"] == "dark"
        assert "atlas/canvas" in ask["params"]["module"]
        device.answer(
            ask,
            {
                "media_type": "image/png",
                "data": _PIXEL_B64,
                "width": 420,
                "height": 800,
                "content_height": 1150,
                "theme": "dark",
            },
        )
        rpc.events_until_complete()

    out = tool_output(fake_openai)
    assert out["canvas_id"] == canvas_id
    assert out["version"] == 1
    assert out["viewport"] == "narrow"
    assert (out["width"], out["height"], out["content_height"]) == (420, 800, 1150)
    assert out["clipped"] is True
    assert out["theme"] == "dark"
    assert "no overlap" in out["description"]
    assert "image_file_id" not in out


def test_preview_canvas_reports_runtime_render_error(
    client: TestClient, rpc: Rpc, fake_openai: FakeOpenAI
) -> None:
    made = run_tool(fake_openai, rpc, "WriteCanvas", {"contents": PIPELINE}).result
    canvas_id = made["canvas_id"]
    fake_openai.reply("Shows an error message instead of the chart.", when=_is_look)

    with mac_on_the_line(client) as device:
        start_run(fake_openai, rpc, "PreviewCanvas", {"canvas_id": canvas_id})
        ask = device.next_ask()
        device.answer(
            ask,
            {
                "media_type": "image/png",
                "data": _PIXEL_B64,
                "width": 1280,
                "height": 800,
                "content_height": 120,
                "theme": "light",
                "error": "This Canvas couldn't be drawn: Cannot read properties of undefined",
            },
        )
        rpc.events_until_complete()

    out = tool_output(fake_openai)
    assert out["runtime_error"] == (
        "This Canvas couldn't be drawn: Cannot read properties of undefined"
    )
    assert out["clipped"] is False


def test_preview_canvas_save_image_can_be_attached_in_chat_from_subagent(
    client: TestClient, rpc: Rpc, fake_openai: FakeOpenAI
) -> None:
    def is_child(body: Json) -> bool:
        return "Your assignment:" in prompt_sent(body)

    def is_parent(body: Json) -> bool:
        return not is_child(body) and not is_side_call(body) and not _is_look(body)

    fake_openai.reply("Clean dark layout with readable labels.", when=_is_look)
    made = run_tool(fake_openai, rpc, "WriteCanvas", {"contents": PIPELINE}).result
    canvas_id = made["canvas_id"]

    session = rpc.call("session.create")["session_id"]
    fake_openai.reply(
        ToolCall(
            "Task",
            {
                "subagent_type": "knowledgeWork",
                "description": "Preview Canvas screenshot",
                "prompt": f"Preview canvas {canvas_id} with save_image=true.",
            },
        ),
        when=is_parent,
    )
    fake_openai.reply(
        ToolCall("SendToUser", {"content": "Capturing it now.", "end_turn": True}), when=is_parent
    )
    fake_openai.reply(
        ToolCall("PreviewCanvas", {"canvas_id": canvas_id, "save_image": True}),
        when=is_child,
    )
    child_done = Hold()
    fake_openai.reply(child_done, "Status: done\nCaptured preview.", when=is_child)

    saved_id: list[str] = []

    def attach_preview(_: Json) -> Json:
        return {"type": "attachment", "url": saved_id[0]}

    fake_openai.reply(ToolCall("SendToUser", attach_preview), when=is_parent)
    fake_openai.reply(
        ToolCall("SendToUser", {"content": "Here is the screenshot.", "end_turn": True}),
        when=is_parent,
    )

    with mac_on_the_line(client) as device:
        rpc.submit(session, "Show me a screenshot of that Canvas")
        ask = device.next_ask()
        assert ask["method"] == "canvas.render"
        device.answer(
            ask,
            {
                "media_type": "image/png",
                "data": _PIXEL_B64,
                "width": 1280,
                "height": 800,
                "content_height": 760,
                "theme": "dark",
            },
        )
        child_done.wait_reached()
        child_out = tool_output(fake_openai, "PreviewCanvas")
        saved_id.append(child_out["image_file_id"])
        child_done.release()
        rpc.events_until_complete(session_id=session)

    files = rpc.call("artifact.list", {"session_id": session})["files"]
    assert [f["id"] for f in files] == [saved_id[0]]
    assert files[0]["kind"] == "image"
    assert files[0]["name"].endswith(".png")


def test_preview_canvas_without_connected_desktop_says_why(
    rpc: Rpc, fake_openai: FakeOpenAI
) -> None:
    made = run_tool(fake_openai, rpc, "WriteCanvas", {"contents": PIPELINE}).result
    out = run_tool(fake_openai, rpc, "PreviewCanvas", {"canvas_id": made["canvas_id"]}).result
    assert "No Atlas desktop app is connected" in out["error"]
