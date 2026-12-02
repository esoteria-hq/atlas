"""Cropped browser details travel only through transient vision with original coordinates."""

import json

from tests.api.cloud_computers import name_cloud_computer
from tests.api.rpc import Rpc
from tests.api.test_ws_browser_vision import JPEG
from tests.api.tool_runs import browse, tool_output
from tests.fakes.fake_cloud_computer import FakeCloudComputer
from tests.fakes.fake_openai import FakeOpenAI, ToolCall
from tests.fakes.side_calls import is_vision_call


def test_crop_vision_returns_words_and_original_viewport_mapping(
    fake_openai: FakeOpenAI, rpc: Rpc, fake_cloud_computer: FakeCloudComputer
) -> None:
    name_cloud_computer()
    fake_cloud_computer.picture = JPEG
    fake_openai.reply("Chart at (200,100).", when=is_vision_call)
    fake_openai.reply(
        "March has 42 seats; its point is at viewport (220,130).", when=is_vision_call
    )
    bounds = {"x": 200, "y": 100, "width": 120, "height": 80}
    crop = {
        "question": "Read March's value and give original viewport coordinates",
        "observation_id": "browser-observation-1",
        "crop": bounds,
    }
    session_id = browse(
        fake_openai,
        rpc,
        "Read March's seats on the chart",
        ToolCall("LocatePageTarget", {"question": "Locate the chart"}, call_id="full"),
        ToolCall("LocatePageTarget", crop, call_id="crop"),
    )
    result = tool_output(fake_openai, "crop")
    assert "error" not in result, result
    assert result["crop"] == bounds
    assert result["width"] == 1280 and result["height"] == 800
    assert "42 seats" in result["answer"]
    [sent] = [r for r in fake_cloud_computer.requests if r.path == "/browser/crop"]
    assert sent.body["crop"] == bounds
    vision = [body for body in fake_openai.side_requests if is_vision_call(body)][-1]
    words = json.dumps(vision)
    assert "200" in words and "100" in words and "120" in words and "80" in words
    assert "original viewport" in words
    assert all(JPEG not in json.dumps(body) for body in fake_openai.requests)
    assert JPEG not in json.dumps(rpc.call("session.history", {"session_id": session_id}))
