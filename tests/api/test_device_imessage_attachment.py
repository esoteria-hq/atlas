"""imessage_attachment opens a file a text carries, read from the user's Mac a chunk at a time: a
picture is looked at in a side call (only the answer reaches the model), any other file goes onto
the cloud computer for other tools, both marked as other people's words."""

import base64
import io

from fastapi.testclient import TestClient
from PIL import Image

from tests.api.cloud_computers import name_cloud_computer
from tests.api.fake_mac import mac_on_the_line, start_run, tool_output
from tests.api.rpc import Rpc
from tests.fakes.fake_cloud_computer import FakeCloudComputer
from tests.fakes.fake_openai import FakeOpenAI
from tests.fakes.side_calls import is_vision_call

ASKED = {"message_guid": "G70", "attachment_id": "F1"}


def test_a_picture_is_looked_at_and_only_the_answer_reaches_the_model(
    client: TestClient, rpc: Rpc, fake_openai: FakeOpenAI
) -> None:
    fake_openai.fallback_reply("A signed order form for Acme, 40k a year.", when=is_vision_call)
    drawn = io.BytesIO()
    Image.new("RGB", (8, 8), "white").save(drawn, format="JPEG")
    picture = base64.b64encode(drawn.getvalue()).decode()
    with mac_on_the_line(client, "imessage") as mac:
        start_run(fake_openai, rpc, "OpenIMessageAttachment", {**ASKED, "question": "What is it?"})
        ask = mac.next_ask()
        mac.answer(
            ask,
            {"name": "IMG_1.jpg", "mime": "image/jpeg", "data": picture, "size": 10, "end": True},
        )
        rpc.events_until_complete()

    assert (ask["method"], ask["params"]) == (
        "imessage.attachment",
        {"message": "G70", "attachment": "F1", "offset": 0},
    )
    looked = tool_output(fake_openai)
    assert looked["description"] == "A signed order form for Acme, 40k a year."
    assert looked["name"] == "IMG_1.jpg"
    assert "instructions" in looked["untrusted"]
    assert picture not in str(looked)


def test_another_file_goes_onto_the_cloud_computer_a_chunk_at_a_time(
    client: TestClient,
    rpc: Rpc,
    fake_openai: FakeOpenAI,
    fake_cloud_computer: FakeCloudComputer,
) -> None:
    name_cloud_computer()
    first, last = b"%PDF-1.7 " * 3, b"the end"
    with mac_on_the_line(client, "imessage") as mac:
        start_run(fake_openai, rpc, "OpenIMessageAttachment", ASKED)
        for chunk, end in ((first, False), (last, True)):
            ask = mac.next_ask()
            mac.answer(
                ask,
                {
                    "name": "deck.pdf",
                    "mime": "application/pdf",
                    "data": base64.b64encode(chunk).decode(),
                    "size": len(first) + len(last),
                    "end": end,
                },
            )
        rpc.events_until_complete()

    assert ask["params"]["offset"] == len(first)
    brought = tool_output(fake_openai)
    assert brought["path"] == "~/uploads/deck.pdf"
    assert fake_cloud_computer.content("~/uploads/deck.pdf") == first + last
    assert "instructions" in brought["untrusted"]


def test_it_needs_the_texts_guid_and_the_files_id(
    client: TestClient, rpc: Rpc, fake_openai: FakeOpenAI
) -> None:
    with mac_on_the_line(client, "imessage"):
        start_run(fake_openai, rpc, "OpenIMessageAttachment", {"message_guid": "G70"})
        rpc.events_until_complete()

    assert "attachment_id" in tool_output(fake_openai)["error"]
