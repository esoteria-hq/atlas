"""20 Dec Gmail & Google Drive safety rules, runtime raw-update guards, and read-only checks."""

from __future__ import annotations

import pytest
from fastapi.testclient import TestClient

from atlas.integrations import google_catalogue
from atlas.tools import declarations
from atlas.tools.registry import ONLY_READS, definitions
from tests.api.cloud_computers import name_cloud_computer
from tests.api.google_accounts import connect_google
from tests.api.rpc import Rpc
from tests.api.slack_chat import run_tool
from tests.fakes.fake_cloud_computer import FakeCloudComputer
from tests.fakes.fake_google import FakeGoogle
from tests.fakes.fake_openai import FakeOpenAI
from tests.fakes.google_data import GOOGLE_DOC, GOOGLE_SHEET, GOOGLE_SLIDES, DriveFile

USER = "alex@example.com"


def _tool_description(name: str) -> str:
    tools = {tool["name"]: str(tool["description"]) for tool in definitions("chat")}
    return tools[name]


def test_gmail_and_calendar_read_tools_remain_only_reads() -> None:
    read_tools = (
        "SearchEmailThreads",
        "ReadEmailThread",
        "FindContacts",
        "ListCalendarEvents",
        "FindFreeTime",
        "SearchConnectedFiles",
        "ReadConnectedFile",
        "SearchGoogleMethods",
    )
    for name in read_tools:
        assert declarations.effects(name) == ONLY_READS, name

    catalogue = google_catalogue.methods()
    for method in catalogue.values():
        if method.family in ("gmail", "calendar") and method.http_method == "GET":
            assert method.reads is True, method.id
    assert catalogue["calendar.freebusy.query"].reads is True


def test_gmail_bulk_trash_safety_guidance_and_refusal() -> None:
    note = google_catalogue.NOTES["gmail"]
    batch_modify = google_catalogue.methods()["gmail.users.messages.batchModify"]
    for text in (note, batch_modify.about):
        lower = text.lower()
        assert "—" not in text
        assert "travel confirmation" in lower
        assert "receipt" in lower
        assert "e-ticket" in lower

    assert google_catalogue.body_refusal(batch_modify, {"addLabelIds": ["TRASH"]}) == (
        google_catalogue.DELETE_REFUSAL
    )
    assert google_catalogue.methods()["gmail.users.messages.trash"].refused == (
        google_catalogue.DELETE_REFUSAL
    )
    assert google_catalogue.methods()["gmail.users.threads.trash"].refused == (
        google_catalogue.DELETE_REFUSAL
    )


def test_drive_safety_guidance_covers_trash_raw_update_upload_account_and_comments() -> None:
    catalogue = google_catalogue.methods()
    drive_note = google_catalogue.NOTES["drive"]
    upload_desc = _tool_description("UploadFile")
    update_about = catalogue["drive.files.update"].about
    create_about = catalogue["drive.files.create"].about
    comment_about = catalogue["drive.comments.create"].about

    for text in (drive_note, upload_desc, update_about, create_about, comment_about):
        assert "—" not in text

    for text in (drive_note, update_about, upload_desc):
        lower = text.lower()
        assert "trash" in lower and "in place" in lower
        assert "raw content" in lower

    for text in (drive_note, create_about, upload_desc):
        lower = text.lower()
        assert "personal" in lower and "travel" in lower and "company" in lower

    for text in (drive_note, comment_about):
        lower = text.lower()
        assert "not anchored" in lower
        assert "suggestion" in lower


@pytest.mark.parametrize(
    "body",
    [
        {"mimeType": GOOGLE_DOC, "name": "Plan"},
        {"mimeType": GOOGLE_SHEET, "name": "Budget"},
        {"mimeType": GOOGLE_SLIDES, "name": "Deck"},
        {"content": "raw replacement text"},
        {"media": "base64data"},
        {"data": "raw bytes"},
    ],
)
def test_drive_files_update_refuses_raw_workspace_content_replacement(
    body: dict[str, str],
) -> None:
    update_method = google_catalogue.methods()["drive.files.update"]
    refusal = google_catalogue.body_refusal(update_method, body)
    assert refusal is not None
    lower = refusal.lower()
    assert "docs" in lower and "sheets" in lower and "slides" in lower
    assert "in place" in lower


def test_drive_files_update_still_allows_metadata_rename_and_refuses_trash() -> None:
    update_method = google_catalogue.methods()["drive.files.update"]
    assert google_catalogue.body_refusal(update_method, {"name": "Q4 Plan"}) is None
    assert (
        google_catalogue.body_refusal(update_method, {"trashed": True})
        == google_catalogue.DELETE_REFUSAL
    )


@pytest.mark.parametrize(
    ("file_id", "name", "mime_type"),
    [
        ("gdoc-1", "Project Plan", GOOGLE_DOC),
        ("gsheet-1", "Q4 Forecast", GOOGLE_SHEET),
        ("gslides-1", "Board Deck", GOOGLE_SLIDES),
    ],
)
def test_upload_file_refuses_replacing_google_doc_sheet_or_slides(
    fake_openai: FakeOpenAI,
    rpc: Rpc,
    browser: TestClient,
    fake_google: FakeGoogle,
    fake_cloud_computer: FakeCloudComputer,
    file_id: str,
    name: str,
    mime_type: str,
) -> None:
    connect_google(rpc, browser, fake_google, USER)
    name_cloud_computer()
    fake_google.drive(USER).files.append(
        DriveFile(
            file_id=file_id,
            name=name,
            mime_type=mime_type,
            modified="2026-10-08T12:00:00.000Z",
            revision=2,
        )
    )
    fake_cloud_computer.file("work/replacement.txt", b"new raw bytes")

    called = run_tool(
        fake_openai,
        rpc,
        "UploadFile",
        {"from": {"path": "work/replacement.txt"}, "file_id": file_id},
    )

    assert "error" in called
    lower = called["error"].lower()
    assert "in place" in lower
    assert "docs" in lower and "sheets" in lower and "slides" in lower
    assert len(fake_google.drive(USER).files) == 1
