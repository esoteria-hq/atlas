"""Chat can recover an attachment by its exact name within a known email message."""

from fastapi.testclient import TestClient

from tests.api.google_accounts import connect_google
from tests.api.rpc import Rpc
from tests.api.tool_runs import run_tool
from tests.fakes.documents import pdf_with
from tests.fakes.fake_google import FakeGoogle
from tests.fakes.fake_openai import FakeOpenAI
from tests.fakes.google_data import Mail

ACCOUNT = "user@example.com"


def test_named_attachment_uses_current_thread_metadata_instead_of_a_stale_id(
    rpc: Rpc, browser: TestClient, fake_google: FakeGoogle, fake_openai: FakeOpenAI
) -> None:
    resume = pdf_with("Climate finance CV")
    fake_google.mailbox(ACCOUNT).add(
        Mail(
            "cv",
            "Mira <mira@example.com>",
            "CV",
            attachments=[("Mira CV.pdf", len(resume))],
            files={"Mira CV.pdf": resume},
        ),
    )
    connect_google(rpc, browser, fake_google, ACCOUNT)
    called = run_tool(
        fake_openai,
        rpc,
        "ReadConnectedFile",
        {
            "account": ACCOUNT,
            "thread_id": "cv",
            "message_id": "cv-1",
            "attachment_name": "Mira CV.pdf",
            "attachment_id": "stale-opaque-id",
        },
    )
    assert called.step["ok"] is True, called.result
    assert called.result["name"] == "Mira CV.pdf"
    assert "Climate finance CV" in called.result["text"]


def test_named_attachment_never_substitutes_another_message_or_ambiguous_name(
    rpc: Rpc, browser: TestClient, fake_google: FakeGoogle, fake_openai: FakeOpenAI
) -> None:
    fake_google.mailbox(ACCOUNT).add(
        Mail("cv", "Mira", "CV", attachments=[("CV.txt", 3)], files={"CV.txt": b"one"}),
        Mail("cv", "Mira", "CV", attachments=[("CV.txt", 3)], files={"CV.txt": b"two"}),
    )
    connect_google(rpc, browser, fake_google, ACCOUNT)
    ambiguous = run_tool(
        fake_openai,
        rpc,
        "ReadConnectedFile",
        {
            "account": ACCOUNT,
            "thread_id": "cv",
            "attachment_name": "CV.txt",
        },
    )
    assert ambiguous.step["ok"] is False
    assert "more than one" in ambiguous.result["error"]
    missing = run_tool(
        fake_openai,
        rpc,
        "ReadConnectedFile",
        {
            "account": ACCOUNT,
            "thread_id": "cv",
            "message_id": "elsewhere-1",
            "attachment_name": "CV.txt",
        },
    )
    assert missing.step["ok"] is False
    assert "No attachment" in missing.result["error"]
