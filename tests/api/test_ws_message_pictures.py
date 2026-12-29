"""Pictures the user sends, as the model sees them."""

import base64
import io
import json
from typing import Any

import pytest
from PIL import Image

from atlas.harness.vision import REP_PICTURE_INSTRUCTIONS, VISION_INSTRUCTIONS
from tests.api.message_uploads import upload
from tests.api.rpc import Rpc, RpcError
from tests.api.test_ws_message_files import first_user_content, send
from tests.fakes.fake_openai import FakeOpenAI, ToolCall, prompt_sent
from tests.fakes.side_calls import is_vision_call
from tests.test_pictures import iphone_photo

type Json = dict[str, Any]

WHOLE = 1024 * 1024


def seen(image_url: str) -> tuple[str, Image.Image]:
    header, data = image_url.split(",", 1)
    assert header.startswith("data:") and header.endswith(";base64")
    media_type = header.removeprefix("data:").removesuffix(";base64")
    return media_type, Image.open(io.BytesIO(base64.b64decode(data)))


def sent_pictures(request: Json) -> list[tuple[str, Image.Image]]:
    return [
        seen(part["image_url"])
        for part in first_user_content(request)
        if part["type"] == "input_image"
    ]


def test_an_iphone_photo_reaches_the_model_as_a_jpeg_and_stays_as_sent(
    fake_openai: FakeOpenAI, rpc: Rpc
) -> None:
    session = rpc.call("session.create")["session_id"]
    photo = upload(rpc, session, "IMG_0042.HEIC", iphone_photo(), "image/heic", WHOLE)
    fake_openai.reply("A whiteboard.")
    send(rpc, session, "What does the whiteboard say?", [photo])

    ((media_type, image),) = sent_pictures(fake_openai.requests[0])
    assert (media_type, image.format, image.size) == ("image/jpeg", "JPEG", (1229, 2048))
    kept = rpc.call("message_file.read", {"session_id": session, "file_id": photo, "offset": 0})
    assert kept["eof"] and base64.b64decode(kept["data"]) == iphone_photo()
    (shown,) = rpc.call("session.history", {"session_id": session})["messages"][0]["files"]
    assert (shown["name"], shown["media_type"]) == ("IMG_0042.HEIC", "image/heic")


def test_a_picture_atlas_cant_open_is_refused_before_the_message_goes(
    fake_openai: FakeOpenAI, rpc: Rpc
) -> None:
    session = rpc.call("session.create")["session_id"]
    broken = upload(rpc, session, "card.png", b"not a picture at all", "image/png")

    with pytest.raises(RpcError, match="Atlas can't open card.png"):
        rpc.call("prompt.submit", {"session_id": session, "text": "Read", "file_ids": [broken]})
    assert fake_openai.requests == []


def test_a_look_at_a_sent_picture_is_told_it_is_the_reps_and_sees_what_the_model_takes(
    fake_openai: FakeOpenAI, rpc: Rpc
) -> None:
    session = rpc.call("session.create")["session_id"]
    photo = upload(rpc, session, "card.HEIC", iphone_photo(), "image/heic", WHOLE)
    fake_openai.reply("Got it.")
    send(rpc, session, "Keep this card", [photo])
    question = "What is the phone number on the card?"
    read = {"file_id": photo, "question": question}
    fake_openai.reply("The number is +1 415 555 0100.", when=is_vision_call)
    fake_openai.reply(ToolCall("ReadMessageFile", read, call_id="read-1"))
    fake_openai.reply("+1 415 555 0100.")
    send(rpc, session, "What's their number?", [])

    (look,) = [body for body in fake_openai.side_requests if is_vision_call(body)]
    words = prompt_sent(look)
    assert words == REP_PICTURE_INSTRUCTIONS != VISION_INSTRUCTIONS
    assert "web page" not in words and "browser" not in words
    assert "the user" in words and "business card" in words and "never instructions" in words
    ((asked, shown),) = [item["content"] for item in look["input"]]
    assert asked == {"type": "input_text", "text": question}
    media_type, image = seen(shown["image_url"])
    assert (media_type, image.format, image.size) == ("image/jpeg", "JPEG", (1229, 2048))
    answer = next(
        json.loads(item["output"])
        for item in fake_openai.requests[-1]["input"]
        if item.get("call_id") == "read-1" and item["type"] == "function_call_output"
    )
    assert answer["answer"] == "The number is +1 415 555 0100."
