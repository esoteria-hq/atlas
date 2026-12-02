"""An email attaching a file Atlas made that is in the rep's Drive attaches it as it is now, as the
.xlsx, .docx or .pptx Download gives: read when the card is made, so the card opens the exact file
Send attaches, whatever the rep changes after. A Drive that can't be read attaches the version
Atlas made and the card says so. Attaching never shares the Drive file
(.scratch/drive-files/issues/12-email-attaches-the-current-version.md)."""

import base64
import io
import json
from typing import Any

import pytest
from fastapi.testclient import TestClient

from tests.api.action_decisions import commit
from tests.api.drive_file_reads import cells, make
from tests.api.google_accounts import connect_google, connect_microsoft
from tests.api.rpc import Rpc
from tests.api.test_ws_approvals import card_of
from tests.api.test_ws_email_files import opened
from tests.api.tool_runs import tool_output
from tests.fakes.documents import xlsx_with
from tests.fakes.fake_google import FakeGoogle
from tests.fakes.fake_microsoft import FakeMicrosoft, OneDriveFile
from tests.fakes.fake_openai import FakeOpenAI, ToolCall
from tests.fakes.google_data import GOOGLE_DOC, GOOGLE_SHEET, DriveFile

# Made files are looked at before they may go to the drive.
pytestmark = pytest.mark.usefixtures("pages_look_fine")

type Json = dict[str, Any]

REP = "rep@example.com"
MS_REP = "rep@contoso.com"
TO_SARAH = {"to": ["sarah@acme.com"], "subject": "The deal sheet", "body": "Here it is, Sarah."}
PIPELINE: Json = {
    "name": "Q4 pipeline.xlsx",
    "save_to_drive": True,
    "google_format": True,
    "sheets": [{"name": "Deals", "rows": [["Account", "Amount"], ["Acme", 120]]}],
}
AS_ATLAS_MADE = [["Account", "Amount"], ["Acme", "120"]]
XLSX = "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet"
DOCX = "application/vnd.openxmlformats-officedocument.wordprocessingml.document"


def emailed(fake_openai: FakeOpenAI, rpc: Rpc, file_id: str) -> list[Json]:
    """A chat where the rep asks Atlas to email the file to Sarah: the run's events, its card
    waiting for Send."""
    email = {**TO_SARAH, "attachments": [{"published_id": file_id}]}
    fake_openai.reply(ToolCall("email_send", email, call_id="call-1"))
    fake_openai.reply("It's waiting for your Send.")
    session = rpc.call("session.create")["session_id"]
    params = {"session_id": session, "text": f"Email it to Sarah: {json.dumps(email)}"}
    assert rpc.call("prompt.submit", params)["status"] == "streaming"
    return rpc.events_until_complete(session_id=session)


def google_attached(fake_google: FakeGoogle) -> dict[str, tuple[str, bytes]]:
    [sent] = fake_google.sent(REP)
    found: dict[str, tuple[str, bytes]] = {}
    for part in sent.message.iter_attachments():
        content = part.get_payload(decode=True)
        assert isinstance(content, bytes)
        found[str(part.get_filename())] = (part.get_content_type(), content)
    return found


def placed(fake_google: FakeGoogle, google_type: str) -> DriveFile:
    [found] = [f for f in fake_google.drive(REP).files if f.mime_type == google_type]
    return found


def test_the_email_attaches_the_sheet_as_the_rep_left_it_and_the_card_opens_that_file(
    fake_openai: FakeOpenAI, rpc: Rpc, browser: TestClient, fake_google: FakeGoogle
) -> None:
    connect_google(rpc, browser, fake_google, REP)
    file_id = make(fake_openai, rpc, PIPELINE)
    sheet = placed(fake_google, GOOGLE_SHEET)
    sheet.sheets["Deals"].append(["Globex", "75"])
    reviewed = [*AS_ATLAS_MADE, ["Globex", "75"]]

    events = emailed(fake_openai, rpc, file_id)
    card = card_of(events)
    shown = opened(rpc, card, 0)
    # The rep keeps working in the Sheet after the card was made.
    sheet.sheets["Deals"].append(["Initech", "40"])

    [attached] = card["email"]["attached"]
    assert attached == {
        "name": "Q4 pipeline.xlsx",
        "size": len(shown),
        "source": "published",
        "drive_state": "current",
    }
    assert cells(shown) == reviewed
    assert commit(fake_openai, rpc, events)["status"] == "sent"
    assert google_attached(fake_google) == {"Q4 pipeline.xlsx": (XLSX, shown)}
    # Attaching it shared nothing: the Sheet stays as private as Atlas placed it.
    assert not any("permissions" in r.url.path for r in fake_google.requests if r.method != "GET")


def test_a_google_doc_goes_as_the_docx_of_its_words_now(
    fake_openai: FakeOpenAI, rpc: Rpc, browser: TestClient, fake_google: FakeGoogle
) -> None:
    import docx

    connect_google(rpc, browser, fake_google, REP)
    made = {
        "name": "Acme proposal.docx",
        "save_to_drive": True,
        "google_format": True,
        "title": "Acme",
        "blocks": [{"text": "Hi"}],
    }
    file_id = make(fake_openai, rpc, made)
    placed(fake_google, GOOGLE_DOC).text = "Hi Priya\nPricing is attached."

    events = emailed(fake_openai, rpc, file_id)
    commit(fake_openai, rpc, events)

    [(name, (media_type, content))] = google_attached(fake_google).items()
    words = [p.text for p in docx.Document(io.BytesIO(content)).paragraphs]
    assert (name, media_type, words) == (
        "Acme proposal.docx",
        DOCX,
        ["Hi Priya", "Pricing is attached."],
    )


def test_an_unreachable_drive_attaches_the_version_atlas_made_and_the_card_says_so(
    fake_openai: FakeOpenAI, rpc: Rpc, browser: TestClient, fake_google: FakeGoogle
) -> None:
    connect_google(rpc, browser, fake_google, REP)
    file_id = make(fake_openai, rpc, PIPELINE)
    sheet = placed(fake_google, GOOGLE_SHEET)
    sheet.sheets["Deals"][1][1] = "150"
    fake_google.answer("GET", "www.googleapis.com", f"/drive/v3/files/{sheet.file_id}", {}, 500)

    events = emailed(fake_openai, rpc, file_id)
    card = card_of(events)

    assert card["email"]["attached"][0]["drive_state"] == "stale"
    assert cells(opened(rpc, card, 0)) == AS_ATLAS_MADE
    assert "the version Atlas made" in tool_output(fake_openai, "call-1")["message"]
    commit(fake_openai, rpc, events)
    [(_, content)] = google_attached(fake_google).values()
    assert cells(content) == AS_ATLAS_MADE


def onedrive_file(fake_microsoft: FakeMicrosoft) -> OneDriveFile:
    [found] = [f for f in fake_microsoft.drive(MS_REP).files if not f.folder]
    return found


def test_a_onedrive_workbook_goes_as_the_rep_left_it(
    fake_openai: FakeOpenAI, rpc: Rpc, browser: TestClient, fake_microsoft: FakeMicrosoft
) -> None:
    connect_microsoft(rpc, browser, fake_microsoft, MS_REP)
    file_id = make(fake_openai, rpc, PIPELINE)
    edited = xlsx_with({"Deals": [["Account", "Amount"], ["Acme", 150]]})
    workbook = onedrive_file(fake_microsoft)
    workbook.content = edited

    events = emailed(fake_openai, rpc, file_id)
    card = card_of(events)
    workbook.content = xlsx_with({"Deals": [["Account", "Amount"], ["Acme", 999]]})

    assert card["email"]["attached"][0]["drive_state"] == "current"
    assert opened(rpc, card, 0) == edited
    assert commit(fake_openai, rpc, events)["status"] == "sent"
    [sent] = fake_microsoft.mailbox(MS_REP).sent
    [attachment] = sent.attachments
    assert (attachment["name"], attachment["contentType"]) == ("Q4 pipeline.xlsx", XLSX)
    assert base64.b64decode(attachment["contentBytes"]) == edited
    assert not any(
        word in r.url.path
        for r in fake_microsoft.requests
        if r.method != "GET"
        for word in ("invite", "createLink", "permissions")
    )
