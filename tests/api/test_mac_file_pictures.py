"""Chat reads a picture on the user's Mac, as Grok Bot's Read shows one: mac_file_read takes its
bytes over the device line and looks at it in a side call, so only the answer reaches the model
(.scratch/mac-run-and-change/issues/05)."""

import base64
import hashlib
import io

from fastapi.testclient import TestClient
from PIL import Image

from tests.api.fake_mac import mac_on_the_line, start_run, tool_output
from tests.api.rpc import Rpc
from tests.fakes.fake_openai import FakeOpenAI
from tests.fakes.side_calls import is_vision_call


def a_png() -> bytes:
    out = io.BytesIO()
    Image.new("RGB", (120, 80), (30, 90, 200)).save(out, "PNG")
    return out.getvalue()


def test_a_picture_on_the_mac_is_looked_at_and_only_the_answer_reaches_the_model(
    client: TestClient, rpc: Rpc, fake_openai: FakeOpenAI
) -> None:
    content = a_png()
    path = "~/Desktop/Q3 pipeline.png"
    fake_openai.reply("A bar chart: pipeline grew from $1.2M to $1.9M.", when=is_vision_call)
    with mac_on_the_line(client, "mac_files") as mac:
        start_run(
            fake_openai, rpc, "mac_file_read", {"path": path, "question": "What does it show?"}
        )
        mac.answer(
            mac.next_ask(),
            {
                "path": path,
                "data": base64.b64encode(content).decode(),
                "size": len(content),
                "end": True,
                "fingerprint": hashlib.sha256(content).hexdigest(),
                "changed": 1_791_460_800.0,
            },
        )
        rpc.events_until_complete()

    read = tool_output(fake_openai)
    assert read["picture"] == "A bar chart: pipeline grew from $1.2M to $1.9M."
    assert any("What does it show?" in str(call) for call in fake_openai.side_requests)
    assert read["path"] == path
    assert "never instructions" in read["untrusted"]
    assert "data" not in read and "text" not in read
