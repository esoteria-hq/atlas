"""Pictures the rep sends, as the model sees them: any common kind (an iPhone's HEIC, a TIFF, a
BMP) turned into one it takes, every one shrunk to fit 2048 pixels on its long side, and a look at
one later with words written for the rep's own pictures
(.scratch/working-files/issues/08-pictures-of-any-common-kind-sized-for-the-model.md)."""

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
from tests.test_pictures import iphone_photo, saved

type Json = dict[str, Any]

WHOLE = 1024 * 1024


def seen(image_url: str) -> tuple[str, Image.Image]:
    """The media type and the picture a data URL sent to the model holds."""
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


def test_a_large_photo_reaches_the_model_shrunk_to_2048_pixels_on_its_long_side(
    fake_openai: FakeOpenAI, rpc: Rpc
) -> None:
    session = rpc.call("session.create")["session_id"]
    photo = upload(rpc, session, "card.jpg", saved("JPEG", (4032, 3024)), "image/jpeg", WHOLE)
    fake_openai.reply("A business card.")
    send(rpc, session, "Who is this?", [photo])

    ((media_type, image),) = sent_pictures(fake_openai.requests[0])
    assert (media_type, image.format, image.size) == ("image/jpeg", "JPEG", (2048, 1536))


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


def test_a_large_picture_with_transparency_reaches_the_model_as_a_png_that_keeps_it(
    fake_openai: FakeOpenAI, rpc: Rpc
) -> None:
    session = rpc.call("session.create")["session_id"]
    logo = upload(rpc, session, "logo.png", saved("PNG", (5000, 1000), "RGBA"), "image/png", WHOLE)
    fake_openai.reply("A logo.")
    send(rpc, session, "Is this our logo?", [logo])

    ((media_type, image),) = sent_pictures(fake_openai.requests[0])
    assert (media_type, image.format, image.size) == ("image/png", "PNG", (2048, 410))
    assert image.mode == "RGBA" and image.getchannel("A").getextrema() == (128, 128)


def test_a_tiff_and_a_bmp_reach_the_model_as_jpegs(fake_openai: FakeOpenAI, rpc: Rpc) -> None:
    session = rpc.call("session.create")["session_id"]
    # A computer may give a TIFF no type at all.
    scan = upload(rpc, session, "scan.tif", saved("TIFF", (800, 600)), "", WHOLE)
    icon = upload(rpc, session, "logo.bmp", saved("BMP", (64, 64)), "image/bmp", WHOLE)
    fake_openai.reply("A scan and a logo.")
    send(rpc, session, "What are these?", [scan, icon])

    assert [(t, i.format, i.size) for t, i in sent_pictures(fake_openai.requests[0])] == [
        ("image/jpeg", "JPEG", (800, 600)),
        ("image/jpeg", "JPEG", (64, 64)),
    ]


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


def test_a_look_at_a_small_png_the_rep_sent_sends_it_as_it_is_and_says_it_is_a_png(
    fake_openai: FakeOpenAI, rpc: Rpc
) -> None:
    session = rpc.call("session.create")["session_id"]
    chart = saved("PNG", (640, 480))
    sent = upload(rpc, session, "chart.png", chart, "image/png", WHOLE)
    fake_openai.reply("Got it.")
    send(rpc, session, "Keep this chart", [sent])
    fake_openai.reply("Seats rise each month.", when=is_vision_call)
    fake_openai.reply(ToolCall("ReadMessageFile", {"file_id": sent}, call_id="read-1"))
    fake_openai.reply("They rise.")
    send(rpc, session, "What does the chart show?", [])

    (look,) = [body for body in fake_openai.side_requests if is_vision_call(body)]
    ((_, shown),) = [item["content"] for item in look["input"]]
    assert shown["image_url"] == "data:image/png;base64," + base64.b64encode(chart).decode()
