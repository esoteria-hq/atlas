"""What the side pane reads of a file the desktop can't draw from its bytes: a file the rep sent
(`message_file.text`, `.sheets`, `.picture`) and a card's file (`approval.card_file_text`,
`_sheets`, `_picture`) read as their words, a workbook's sheets, or a picture the desktop can't
draw (an iPhone's HEIC, a TIFF) as the engine draws it; another chat's file is refused."""

import base64
import io
from pathlib import Path

import pytest
from fastapi.testclient import TestClient
from PIL import Image

from atlas.api.contracts.rpc import RpcErrorCode
from tests.api.google_accounts import connect_google
from tests.api.message_uploads import upload
from tests.api.rpc import Rpc, RpcError
from tests.api.test_ws_approvals import card_of
from tests.api.test_ws_email_files import ask
from tests.fakes.documents import docx_with, pptx_with, xlsx_with
from tests.fakes.fake_google import FakeGoogle
from tests.fakes.fake_openai import FakeOpenAI
from tests.test_pictures import iphone_photo, saved

FIXTURES = Path(__file__).parents[1] / "integrations" / "fixtures"
WHOLE = 1024 * 1024
DOCX = "application/vnd.openxmlformats-officedocument.wordprocessingml.document"
XLSX = "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet"
PIPELINE: dict[str, list[list[object]]] = {
    "Pipeline": [["Deal", "Amount"], ["Acme", 18240]],
    "Notes": [["Renews in March"]],
}
PIPELINE_SHEETS = [
    {"name": "Pipeline", "rows": [["Deal", "Amount"], ["Acme", "18240"]], "truncated": False},
    {"name": "Notes", "rows": [["Renews in March"]], "truncated": False},
]


def sent(rpc: Rpc, session: str, name: str, content: bytes, media_type: str = "") -> str:
    return upload(rpc, session, name, content, media_type, chunk=WHOLE)


# Office files are made when the tests are collected, each time with its own timestamps, so their
# ids are fixed words rather than drawn from the bytes.
@pytest.mark.parametrize(
    ("name", "content", "words"),
    [
        ("order.docx", docx_with("Order form", "Signed by Priya."), "Order form\n\nSigned by"),
        ("pilot.pptx", pptx_with("Pilot plan"), "# Pilot plan"),
        ("pipeline.ipynb", (FIXTURES / "pipeline.ipynb").read_bytes(), "```python\nimport pandas"),
        ("renewal.eml", (FIXTURES / "renewal.eml").read_bytes(), "Subject: Northwind renewal"),
        (
            "reply.msg",
            (FIXTURES / "tutanota-reply.msg").read_bytes(),
            "Attachments (each read by its name with inside):",
        ),
    ],
    ids=["word", "powerpoint", "notebook", "eml", "msg"],
)
def test_a_file_the_rep_sent_reads_as_its_words(
    rpc: Rpc, name: str, content: bytes, words: str
) -> None:
    session = rpc.call("session.create")["session_id"]
    file_id = sent(rpc, session, name, content)

    read = rpc.call("message_file.text", {"session_id": session, "file_id": file_id})

    assert words in read["content"]
    assert read["truncated"] is False


def test_a_workbook_the_rep_sent_reads_as_its_sheets(rpc: Rpc) -> None:
    session = rpc.call("session.create")["session_id"]
    file_id = sent(rpc, session, "pipeline.xlsx", xlsx_with(PIPELINE), XLSX)

    read = rpc.call("message_file.sheets", {"session_id": session, "file_id": file_id})

    assert read == {"sheets": PIPELINE_SHEETS, "drive_state": None}


@pytest.mark.parametrize(
    "method", ["message_file.text", "message_file.sheets", "message_file.picture"]
)
def test_another_chats_file_is_refused(rpc: Rpc, method: str) -> None:
    session = rpc.call("session.create")["session_id"]
    file_id = sent(rpc, session, "pipeline.xlsx", xlsx_with(PIPELINE), XLSX)
    elsewhere = rpc.call("session.create")["session_id"]

    with pytest.raises(RpcError, match="wasn't sent in this chat") as refused:
        rpc.call(method, {"session_id": elsewhere, "file_id": file_id})

    assert refused.value.code == RpcErrorCode.INVALID_PARAMS


def test_a_file_with_no_sheets_or_words_it_can_read_is_refused(rpc: Rpc) -> None:
    session = rpc.call("session.create")["session_id"]
    order = sent(rpc, session, "order.docx", docx_with("Order form"), DOCX)
    broken = sent(rpc, session, "broken.docx", b"not a document", DOCX)

    with pytest.raises(RpcError, match="isn't a spreadsheet"):
        rpc.call("message_file.sheets", {"session_id": session, "file_id": order})
    with pytest.raises(RpcError) as refused:
        rpc.call("message_file.text", {"session_id": session, "file_id": broken})

    assert refused.value.code == RpcErrorCode.INVALID_PARAMS


def test_an_email_cards_word_file_and_workbook_read_as_their_words_and_sheets(
    fake_openai: FakeOpenAI, rpc: Rpc, browser: TestClient, fake_google: FakeGoogle
) -> None:
    connect_google(rpc, browser, fake_google, "vivek@esoteria.ai")
    session = rpc.call("session.create")["session_id"]
    order = sent(rpc, session, "order.docx", docx_with("Order form", "Signed by Priya."), DOCX)
    pipeline = sent(rpc, session, "pipeline.xlsx", xlsx_with(PIPELINE), XLSX)
    email = {
        "to": ["sam@acme.com"],
        "subject": "The order",
        "body": "Here they are, Sam.",
        "attachments": [{"message_file_id": order}, {"message_file_id": pipeline}],
    }

    card = card_of(ask(fake_openai, rpc, session, "Email both:", email, order, pipeline))
    words = rpc.call("approval.card_file_text", {"approval_id": card["id"], "index": 0})
    sheets = rpc.call("approval.card_file_sheets", {"approval_id": card["id"], "index": 1})

    assert words == {"content": "Order form\n\nSigned by Priya.", "truncated": False}
    assert sheets == {"sheets": PIPELINE_SHEETS, "drive_state": None}
    with pytest.raises(RpcError, match="isn't on this card") as refused:
        rpc.call("approval.card_file_text", {"approval_id": card["id"], "index": 2})
    assert refused.value.code == RpcErrorCode.INVALID_PARAMS
    # A pane opened on a place the card now holds another file at reads nothing of that one.
    with pytest.raises(RpcError, match="files changed since this one opened"):
        rpc.call(
            "approval.card_file_text",
            {"approval_id": card["id"], "index": 1, "name": "order.docx"},
        )


def drawn(read: dict[str, str]) -> tuple[str, str | None, tuple[int, int]]:
    """A picture read's media type, and the kind and size of the picture its bytes hold."""
    picture = Image.open(io.BytesIO(base64.b64decode(read["data"])))
    return read["media_type"], picture.format, picture.size


def test_an_iphone_photo_the_rep_sent_reads_as_a_jpeg_the_pane_draws(rpc: Rpc) -> None:
    session = rpc.call("session.create")["session_id"]
    photo = sent(rpc, session, "IMG_0042.HEIC", iphone_photo(), "image/heic")
    order = sent(rpc, session, "order.docx", docx_with("Order form"), DOCX)

    read = rpc.call("message_file.picture", {"session_id": session, "file_id": photo})

    assert drawn(read) == ("image/jpeg", "JPEG", (1229, 2048))
    # The rep's file stays as sent: Download reads it whole.
    kept = rpc.call("message_file.read", {"session_id": session, "file_id": photo})
    assert base64.b64decode(kept["data"]) == iphone_photo()
    with pytest.raises(RpcError, match="isn't a picture") as refused:
        rpc.call("message_file.picture", {"session_id": session, "file_id": order})
    assert refused.value.code == RpcErrorCode.INVALID_PARAMS


def test_a_cards_tiff_reads_as_a_jpeg_and_a_changed_place_reads_nothing(
    fake_openai: FakeOpenAI, rpc: Rpc, browser: TestClient, fake_google: FakeGoogle
) -> None:
    connect_google(rpc, browser, fake_google, "vivek@esoteria.ai")
    session = rpc.call("session.create")["session_id"]
    scan = sent(rpc, session, "scan.tif", saved("TIFF", (800, 600)), "image/tiff")
    order = sent(rpc, session, "order.docx", docx_with("Order form"), DOCX)
    email = {
        "to": ["sam@acme.com"],
        "subject": "The scan",
        "body": "Here it is, Sam.",
        "attachments": [{"message_file_id": scan}, {"message_file_id": order}],
    }

    card = card_of(ask(fake_openai, rpc, session, "Email both:", email, scan, order))
    read = rpc.call(
        "approval.card_file_picture", {"approval_id": card["id"], "index": 0, "name": "scan.tif"}
    )

    assert drawn(read) == ("image/jpeg", "JPEG", (800, 600))
    with pytest.raises(RpcError, match="Atlas can't open order.docx") as refused:
        rpc.call("approval.card_file_picture", {"approval_id": card["id"], "index": 1})
    assert refused.value.code == RpcErrorCode.INVALID_PARAMS
    # A pane opened on a place the card now holds another file at reads nothing of that one.
    with pytest.raises(RpcError, match="files changed since this one opened") as refused:
        rpc.call(
            "approval.card_file_picture",
            {"approval_id": card["id"], "index": 1, "name": "scan.tif"},
        )
    assert refused.value.code == RpcErrorCode.INVALID_PARAMS
