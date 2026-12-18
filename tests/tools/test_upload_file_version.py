"""Optimistic `expected_file_version` guard on `UploadFile` for Google Drive and OneDrive."""

from __future__ import annotations

from fastapi.testclient import TestClient

from tests.api.cloud_computers import name_cloud_computer
from tests.api.google_accounts import connect_google, connect_microsoft
from tests.api.rpc import Rpc
from tests.api.slack_chat import run_tool
from tests.fakes.fake_cloud_computer import FakeCloudComputer
from tests.fakes.fake_google import FakeGoogle
from tests.fakes.fake_microsoft import FakeMicrosoft
from tests.fakes.fake_openai import FakeOpenAI
from tests.fakes.google_data import DriveFile
from tests.fakes.onedrive_files import OneDriveFile

USER = "alex@example.com"
DOCX_MIME = "application/vnd.openxmlformats-officedocument.wordprocessingml.document"
DRAFT_V2 = b"PK updated contract v2"


def test_google_drive_upload_succeeds_when_expected_version_matches_modified_time(
    fake_openai: FakeOpenAI,
    rpc: Rpc,
    browser: TestClient,
    fake_google: FakeGoogle,
    fake_cloud_computer: FakeCloudComputer,
) -> None:
    connect_google(rpc, browser, fake_google, USER)
    name_cloud_computer()
    fake_google.drive(USER).files.append(
        DriveFile(
            file_id="gdoc-1",
            name="MSA.docx",
            mime_type=DOCX_MIME,
            content=b"PK v1",
            modified="2026-10-08T12:00:00.000Z",
            revision=3,
        )
    )
    fake_cloud_computer.file("work/MSA.docx", DRAFT_V2)

    called = run_tool(
        fake_openai,
        rpc,
        "UploadFile",
        {
            "from": {"path": "work/MSA.docx"},
            "file_id": "gdoc-1",
            "expected_file_version": "2026-10-08T12:00:00.000Z",
        },
    )

    assert "error" not in called
    assert called["account"] == USER
    assert called["name"] == "MSA.docx"
    assert len(fake_google.drive(USER).files) == 2


def test_google_drive_upload_succeeds_when_expected_version_matches_server_revision(
    fake_openai: FakeOpenAI,
    rpc: Rpc,
    browser: TestClient,
    fake_google: FakeGoogle,
    fake_cloud_computer: FakeCloudComputer,
) -> None:
    connect_google(rpc, browser, fake_google, USER)
    name_cloud_computer()
    fake_google.drive(USER).files.append(
        DriveFile(
            file_id="gdoc-2",
            name="OrderForm.docx",
            mime_type=DOCX_MIME,
            content=b"PK v1",
            modified="2026-10-08T12:00:00.000Z",
            revision=7,
        )
    )
    fake_cloud_computer.file("work/OrderForm.docx", DRAFT_V2)

    called = run_tool(
        fake_openai,
        rpc,
        "UploadFile",
        {
            "from": {"path": "work/OrderForm.docx"},
            "file_id": "gdoc-2",
            "expected_file_version": "7",
        },
    )

    assert "error" not in called
    assert called["name"] == "OrderForm.docx"
    assert len(fake_google.drive(USER).files) == 2


def test_google_drive_upload_refuses_stale_expected_version_without_overwriting(
    fake_openai: FakeOpenAI,
    rpc: Rpc,
    browser: TestClient,
    fake_google: FakeGoogle,
    fake_cloud_computer: FakeCloudComputer,
) -> None:
    connect_google(rpc, browser, fake_google, USER)
    name_cloud_computer()
    fake_google.drive(USER).files.append(
        DriveFile(
            file_id="gdoc-3",
            name="MSA.docx",
            mime_type=DOCX_MIME,
            content=b"PK teammate edit",
            modified="2026-10-09T18:45:00.000Z",
            revision=5,
        )
    )
    fake_cloud_computer.file("work/MSA.docx", DRAFT_V2)

    called = run_tool(
        fake_openai,
        rpc,
        "UploadFile",
        {
            "from": {"path": "work/MSA.docx"},
            "file_id": "gdoc-3",
            "expected_file_version": "2026-10-08T12:00:00.000Z",
        },
    )

    assert called["conflict"] == "file_version_mismatch"
    assert called["file_id"] == "gdoc-3"
    assert called["expected_file_version"] == "2026-10-08T12:00:00.000Z"
    assert called["current_file_version"] == "2026-10-09T18:45:00.000Z"
    assert "2026-10-08T12:00:00.000Z" in called["error"]
    assert "2026-10-09T18:45:00.000Z" in called["error"]
    assert len(fake_google.drive(USER).files) == 1
    assert fake_google.drive(USER).files[0].content == b"PK teammate edit"


def test_onedrive_upload_replaces_in_place_when_expected_ctag_matches(
    fake_openai: FakeOpenAI,
    rpc: Rpc,
    browser: TestClient,
    fake_microsoft: FakeMicrosoft,
    fake_cloud_computer: FakeCloudComputer,
) -> None:
    connect_microsoft(rpc, browser, fake_microsoft, USER)
    name_cloud_computer()
    existing = OneDriveFile("item-42", "MSA.docx", content=b"PK v1")
    fake_microsoft.drive(USER).add(existing)
    expected_ctag = existing.ctag
    fake_cloud_computer.file("work/MSA.docx", DRAFT_V2)

    called = run_tool(
        fake_openai,
        rpc,
        "UploadFile",
        {
            "from": {"path": "work/MSA.docx"},
            "account": USER,
            "file_id": f"{existing.drive_id}/{existing.item_id}",
            "expected_file_version": expected_ctag,
        },
    )

    assert "error" not in called
    assert existing.content == DRAFT_V2
    assert existing.versions == [b"PK v1"]
    assert called["file_id"] == f"{existing.drive_id}/{existing.item_id}"
    assert called["file_version"] == existing.ctag
    assert called["link"] == existing.web_url


def test_onedrive_upload_refuses_mismatched_version_and_preserves_teammate_edits(
    fake_openai: FakeOpenAI,
    rpc: Rpc,
    browser: TestClient,
    fake_microsoft: FakeMicrosoft,
    fake_cloud_computer: FakeCloudComputer,
) -> None:
    connect_microsoft(rpc, browser, fake_microsoft, USER)
    name_cloud_computer()
    existing = OneDriveFile("item-99", "MSA.docx", content=b"PK v1")
    stale_ctag = existing.ctag
    existing.content = b"PK teammate v2"
    fake_microsoft.drive(USER).add(existing)
    fake_cloud_computer.file("work/MSA.docx", DRAFT_V2)

    called = run_tool(
        fake_openai,
        rpc,
        "UploadFile",
        {
            "from": {"path": "work/MSA.docx"},
            "account": USER,
            "file_id": f"{existing.drive_id}/{existing.item_id}",
            "expected_file_version": stale_ctag,
        },
    )

    assert called["conflict"] == "file_version_mismatch"
    assert called["expected_file_version"] == stale_ctag
    assert called["current_file_version"] == existing.ctag
    assert stale_ctag in called["error"]
    assert existing.ctag in called["error"]
    assert existing.content == b"PK teammate v2"
    assert existing.versions == []


def test_expected_file_version_without_target_file_id_is_refused(
    fake_openai: FakeOpenAI,
    rpc: Rpc,
    browser: TestClient,
    fake_google: FakeGoogle,
    fake_cloud_computer: FakeCloudComputer,
) -> None:
    connect_google(rpc, browser, fake_google, USER)
    name_cloud_computer()
    fake_cloud_computer.file("work/MSA.docx", DRAFT_V2)

    called = run_tool(
        fake_openai,
        rpc,
        "UploadFile",
        {
            "from": {"path": "work/MSA.docx"},
            "expected_file_version": "2026-10-08T12:00:00.000Z",
        },
    )

    assert "file_id" in called["error"]
    assert fake_google.drive(USER).files == []


def test_onedrive_upload_accepts_matching_etag(
    fake_openai: FakeOpenAI,
    rpc: Rpc,
    browser: TestClient,
    fake_microsoft: FakeMicrosoft,
    fake_cloud_computer: FakeCloudComputer,
) -> None:
    connect_microsoft(rpc, browser, fake_microsoft, USER)
    name_cloud_computer()
    existing = OneDriveFile("item-77", "Redline.docx", content=b"PK initial")
    fake_microsoft.drive(USER).add(existing)
    expected_etag = existing.etag
    fake_cloud_computer.file("work/Redline.docx", DRAFT_V2)

    called = run_tool(
        fake_openai,
        rpc,
        "UploadFile",
        {
            "from": {"path": "work/Redline.docx"},
            "account": USER,
            "file_id": f"{existing.drive_id}/{existing.item_id}",
            "expected_file_version": expected_etag,
        },
    )

    assert "error" not in called
    assert existing.content == DRAFT_V2
    assert called["file_id"] == f"{existing.drive_id}/{existing.item_id}"
