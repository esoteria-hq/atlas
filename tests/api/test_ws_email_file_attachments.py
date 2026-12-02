"""Files attached inside a saved email file the user sent (.eml from Mail, .msg from Outlook): the
email lists them, and each is read by its own kind, and reaches any tool taking a file, through
`inside` (.scratch/files-and-documents/issues/07-read-files-inside-saved-emails.md)."""

import json
from email.message import EmailMessage
from pathlib import Path
from typing import Any

from tests.api.cloud_computers import name_cloud_computer
from tests.api.message_uploads import upload
from tests.api.rpc import Rpc
from tests.api.test_ws_message_files import send
from tests.fakes.fake_cloud_computer import FakeCloudComputer
from tests.fakes.fake_openai import FakeOpenAI, ToolCall, conversation
from tests.fakes.side_calls import is_vision_call

type Json = dict[str, Any]

FIXTURES = Path(__file__).parents[1] / "integrations" / "fixtures"
RENEWAL = (FIXTURES / "renewal.eml").read_bytes()
REPLY = (FIXTURES / "tutanota-reply.msg").read_bytes()


def result_of(fake_openai: FakeOpenAI, call_id: str) -> Json:
    return json.loads(
        next(
            item["output"]
            for item in conversation(fake_openai.requests[-1])
            if item.get("call_id") == call_id and item["type"] == "function_call_output"
        )
    )


def asked(fake_openai: FakeOpenAI, rpc: Rpc, name: str, content: bytes, call: Json) -> Json:
    session = rpc.call("session.create")["session_id"]
    file_id = upload(rpc, session, name, content, "", chunk=len(content))
    fake_openai.reply(ToolCall("ReadMessageFile", {"file_id": file_id, **call}, call_id="read"))
    fake_openai.reply("Done.")
    send(rpc, session, "What's attached?", [file_id])
    return result_of(fake_openai, "read")


def saved_email() -> bytes:
    """A saved email with a spreadsheet's rows attached as CSV."""
    message = EmailMessage()
    message["From"] = "priya@northwind.io"
    message["Subject"] = "Q4 deals"
    message.set_content("The deals are attached.")
    message.add_attachment(
        b"Account,Amount\nAcme,120\n", maintype="text", subtype="csv", filename="deals.csv"
    )
    return bytes(message)


def test_a_file_inside_a_saved_email_is_read_by_its_own_kind(
    fake_openai: FakeOpenAI, rpc: Rpc
) -> None:
    read = asked(fake_openai, rpc, "deals.eml", saved_email(), {"inside": "deals.csv"})

    assert "error" not in read, read
    assert (read["name"], read["type"]) == ("deals.csv", "CSV")
    assert "Acme,120" in read["text"]


def test_a_picture_inside_an_outlook_email_is_looked_at(fake_openai: FakeOpenAI, rpc: Rpc) -> None:
    fake_openai.reply("A product photo with the price 42,000.", when=is_vision_call)

    read = asked(fake_openai, rpc, "reply.msg", REPLY, {"inside": "serveimage.jpg"})

    assert (read["name"], read["type"]) == ("serveimage.jpg", "Picture")
    assert "42,000" in read["answer"]


def test_a_name_not_inside_says_what_is(fake_openai: FakeOpenAI, rpc: Rpc) -> None:
    read = asked(fake_openai, rpc, "renewal.eml", RENEWAL, {"inside": "pricing.xlsx"})

    assert "pricing.xlsx" in read["error"] and "terms.pdf" in read["error"]


def test_a_file_inside_reaches_the_cloud_computer_through_the_file_shape(
    fake_openai: FakeOpenAI, rpc: Rpc, fake_cloud_computer: FakeCloudComputer
) -> None:
    name_cloud_computer()
    session = rpc.call("session.create")["session_id"]
    file_id = upload(rpc, session, "renewal.eml", RENEWAL, "", chunk=len(RENEWAL))
    fake_openai.reply(
        ToolCall(
            "CopyToCloudComputer",
            {"from": {"message_file_id": file_id, "inside": "terms.pdf"}},
            call_id="copy",
        )
    )
    fake_openai.reply("Copied.")
    send(rpc, session, "Put the terms on your computer", [file_id])

    copied = result_of(fake_openai, "copy")
    assert "error" not in copied, copied
    [written] = [
        r.body for r in fake_cloud_computer.requests if r.path in ("/files/write", "/files/upload")
    ]
    assert "terms.pdf" in json.dumps(written)


def test_an_email_attached_in_an_email_comes_out_whole(fake_openai: FakeOpenAI, rpc: Rpc) -> None:
    forwarded = EmailMessage()
    forwarded["Subject"] = "Fwd: Q4 deals"
    forwarded.set_content("See below.")
    forwarded.add_attachment(_inner(), filename="deals.eml")

    read = asked(fake_openai, rpc, "fwd.eml", bytes(forwarded), {"inside": "deals.eml"})

    assert read["type"] == "Email", read
    assert "deals.csv" in read["text"]


def _inner() -> EmailMessage:
    import email
    from email import policy

    inner = email.message_from_bytes(saved_email(), policy=policy.default)
    assert isinstance(inner, EmailMessage)
    return inner
