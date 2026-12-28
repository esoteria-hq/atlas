"""20 Dec Gmail & Google Drive safety rules, runtime raw-update guards, and read-only checks."""

from __future__ import annotations

import pytest
from fastapi.testclient import TestClient

from atlas.integrations import google_catalogue
from tests.api.cloud_computers import name_cloud_computer
from tests.api.google_accounts import connect_google
from tests.api.rpc import Rpc
from tests.api.slack_chat import run_tool
from tests.fakes.fake_cloud_computer import FakeCloudComputer
from tests.fakes.fake_google import FakeGoogle
from tests.fakes.fake_openai import FakeOpenAI
from tests.fakes.google_data import GOOGLE_DOC, GOOGLE_SHEET, GOOGLE_SLIDES, DriveFile

USER = "alex@example.com"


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
