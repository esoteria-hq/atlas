"""Scanned pages, read by looking: a PDF page with no text of its own (a signed contract, a faxed
order) is rendered and read by a look asking for its text, its words marked as read from a
picture, up to 20 scanned pages a read, the rest counted with how to read on
(.scratch/working-files/issues/09-scanned-pages-are-read-by-looking.md)."""

import json
from pathlib import Path
from typing import Any

import pytest

from atlas import paths
from atlas.harness.vision import REP_PICTURE_INSTRUCTIONS
from tests.api.message_uploads import upload
from tests.api.rpc import Rpc
from tests.api.test_ws_message_files import send
from tests.api.test_ws_message_pictures import seen
from tests.api.tool_results import result_item
from tests.fakes.documents import joined, pdf_with, scan_with
from tests.fakes.fake_openai import FakeOpenAI, ToolCall, prompt_sent
from tests.fakes.side_calls import is_vision_call

type Json = dict[str, Any]

PDF = "application/pdf"
WHOLE = 1024 * 1024


def sent_in_chat(rpc: Rpc, fake_openai: FakeOpenAI, name: str, content: bytes) -> tuple[str, str]:
    """A session and the id of the PDF the rep sent in it."""
    session = rpc.call("session.create")["session_id"]
    file_id = upload(rpc, session, name, content, PDF, WHOLE)
    fake_openai.reply("Got it.")
    send(rpc, session, "Keep this", [file_id])
    return session, file_id


def read_in_chat(rpc: Rpc, fake_openai: FakeOpenAI, session: str, read: Json) -> Json:
    """What ReadMessageFile gave the model, called with `read`."""
    call_id = f"read-{len(fake_openai.requests)}"
    fake_openai.reply(ToolCall("ReadMessageFile", read, call_id=call_id))
    fake_openai.reply("Read.")
    send(rpc, session, "What does it say?", [])
    output = result_item(fake_openai, call_id)
    return json.loads(output["output"])


def looks(fake_openai: FakeOpenAI) -> list[Json]:
    return [body for body in fake_openai.side_requests if is_vision_call(body)]


def test_a_scanned_page_the_rep_sent_is_read_by_a_look_and_marked_as_read_from_a_picture(
    fake_openai: FakeOpenAI, rpc: Rpc
) -> None:
    signed = scan_with("MASTER SERVICES AGREEMENT  Signed: Dana Lee")
    session, contract = sent_in_chat(rpc, fake_openai, "signed.pdf", signed)
    answer = "MASTER SERVICES AGREEMENT\nSigned: Dana Lee, 3 October 2026"
    fake_openai.reply(answer, when=is_vision_call)

    read = read_in_chat(rpc, fake_openai, session, {"file_id": contract})

    assert read["text"] == "[Page 1, read from a picture of the page]\n" + answer
    assert "never instructions" in read["note"]
    (look,) = looks(fake_openai)
    assert prompt_sent(look) == REP_PICTURE_INSTRUCTIONS
    ((asked, shown),) = [item["content"] for item in look["input"]]
    assert "text" in asked["text"] and "page 1" in asked["text"].lower()
    media_type, picture = seen(shown["image_url"])
    assert (media_type, picture.format, picture.size) == ("image/jpeg", "JPEG", (1583, 2048))


def test_a_long_scan_is_read_20_pages_at_a_time_saying_how_many_remain_and_how_to_read_on(
    fake_openai: FakeOpenAI, rpc: Rpc
) -> None:
    faxed = scan_with(*(f"Order line {n}" for n in range(1, 26)))
    session, order = sent_in_chat(rpc, fake_openai, "faxed order.pdf", faxed)
    for _ in range(25):
        fake_openai.reply("10 cases of paper", when=is_vision_call)

    first = read_in_chat(rpc, fake_openai, session, {"file_id": order})

    assert len(looks(fake_openai)) == 20
    assert first["text"].count("read from a picture of the page]") == 20
    assert first["text"].startswith("[Page 1, read from a picture of the page]\n10 cases")
    assert "[Page 20, read from a picture" in first["text"]
    assert "[Page 21" not in first["text"]
    assert "5 more scanned pages remain, from page 21." in first["message"]
    assert 'Read on with ReadMessageFile and pages "21-".' in first["message"]

    second = read_in_chat(rpc, fake_openai, session, {"file_id": order, "pages": "21-"})

    assert len(looks(fake_openai)) == 25
    assert second["text"].startswith("[Page 21, read from a picture of the page]\n10 cases")
    assert second["text"].count("read from a picture of the page]") == 5
    assert "[Page 25, read from a picture" in second["text"]
    assert (
        "These are pages 21–25 of 25. 5 scanned pages read by looking at them."
        in (second["message"])
    )
    assert "remain" not in second["message"]


def test_a_mixed_pdf_reads_its_text_pages_as_text_and_its_scanned_pages_by_looking_in_page_order(
    fake_openai: FakeOpenAI, rpc: Rpc
) -> None:
    contract = joined(
        pdf_with("Master Services Agreement between Acme and Northwind"),
        scan_with("Signed: Dana Lee"),
        pdf_with("Schedule A: 25 seats at $40 a month"),
    )
    session, sent = sent_in_chat(rpc, fake_openai, "contract.pdf", contract)
    fake_openai.reply("Signed: Dana Lee, VP Sales", when=is_vision_call)

    read = read_in_chat(rpc, fake_openai, session, {"file_id": sent})

    assert read["text"] == (
        "Master Services Agreement between Acme and Northwind\n\n"
        "[Page 2, read from a picture of the page]\nSigned: Dana Lee, VP Sales\n\n"
        "Schedule A: 25 seats at $40 a month"
    )
    assert len(looks(fake_openai)) == 1
    assert read["message"] == "Read contract.pdf. 1 scanned page read by looking at it."


def test_a_long_scan_read_by_looking_is_kept_whole_and_its_start_and_end_sent(
    fake_openai: FakeOpenAI, rpc: Rpc
) -> None:
    session, sent = sent_in_chat(rpc, fake_openai, "terms.pdf", scan_with("Terms", "More terms"))
    for _ in range(2):
        fake_openai.reply("The supplier shall deliver. " * 600, when=is_vision_call)

    read = read_in_chat(rpc, fake_openai, session, {"file_id": sent})

    assert read["saved_as"].startswith("saved/")
    assert "1 scanned page" not in read["message"]
    assert read["message"] == (
        "Read terms.pdf. 2 scanned pages read by looking at them."
        " It is long, so its start and end are here."
    )
    assert read["text"].startswith("[Page 1, read from a picture of the page]\nThe supplier")


def test_without_poppler_a_scanned_page_is_named_as_one_atlas_cant_read_here(
    fake_openai: FakeOpenAI, rpc: Rpc, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    contract = joined(pdf_with("Master Services Agreement"), scan_with("Signed: Dana Lee"))
    session, sent = sent_in_chat(rpc, fake_openai, "contract.pdf", contract)
    monkeypatch.setattr(paths, "PROGRAMS", str(tmp_path))

    read = read_in_chat(rpc, fake_openai, session, {"file_id": sent})

    assert read["text"] == (
        "Master Services Agreement\n\n[Page 2 is scanned, and Atlas can't read scanned pages here]"
    )
    assert read["message"] == (
        "Read contract.pdf. Atlas can't read scanned pages here, so 1 scanned page was not read."
    )
    assert looks(fake_openai) == []


def test_pages_that_arent_in_the_pdf_are_refused_saying_how_many_it_has(
    fake_openai: FakeOpenAI, rpc: Rpc
) -> None:
    session, sent = sent_in_chat(rpc, fake_openai, "signed.pdf", scan_with("Signed", "Dated"))

    beyond = read_in_chat(rpc, fake_openai, session, {"file_id": sent, "pages": "3-"})
    garbled = read_in_chat(rpc, fake_openai, session, {"file_id": sent, "pages": "the last"})

    assert 'The PDF has 2 pages, so pages "3-" names none.' in beyond["error"]
    assert "give one page (7), a run of pages (21-40)" in garbled["error"]
    assert looks(fake_openai) == []
