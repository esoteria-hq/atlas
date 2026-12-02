"""Which Google kind a file Atlas makes is placed as (.scratch/drive-files/issues/02-docs-and-
slides-and-conversion-losses.md): a document or deck becomes a Google Doc or Slides file, a legacy
Office file its Google kind, a file in Google Drive stays the Office file it is unless a Google one
was asked for, and a file that is no spreadsheet, document or deck stays a chat file."""

from typing import Any

import pytest
from fastapi.testclient import TestClient

from atlas.document_models import DocumentSpec, Generated, Verification
from atlas.integrations import document_runtime
from tests.api.cloud_computers import name_cloud_computer
from tests.api.drive_placing_cases import PIPELINE, USER, folders_in, placed_as, sheets_in
from tests.api.google_accounts import connect_google
from tests.api.rpc import Rpc
from tests.api.tool_runs import run_tool
from tests.fakes.fake_cloud_computer import FakeCloudComputer
from tests.fakes.fake_google import FakeGoogle
from tests.fakes.fake_openai import FakeOpenAI
from tests.fakes.google_data import GOOGLE_DOC, GOOGLE_SHEET, GOOGLE_SLIDES

# Made files are looked at before they may go to the drive.
pytestmark = pytest.mark.usefixtures("pages_look_fine")


@pytest.mark.parametrize(
    "made",
    [
        {"name": "proposal.pdf", "blocks": [{"text": "Annual price: 42000"}]},
        {"name": "pipeline.csv", "content": "Account,Amount\nAcme,120\n"},
        {"name": "notes.md", "content": "# Acme\n\nRenewal in March."},
        {"name": "notes.txt", "content": "Renewal in March."},
        {"name": "dashboard.html", "content": "<!doctype html><title>Pipeline</title>"},
    ],
    ids=["pdf", "csv", "markdown", "text", "web page"],
)
def test_files_that_are_not_spreadsheets_documents_or_decks_stay_chat_files(
    made: dict[str, Any],
    fake_openai: FakeOpenAI,
    rpc: Rpc,
    browser: TestClient,
    fake_google: FakeGoogle,
) -> None:
    connect_google(rpc, browser, fake_google, USER)

    called = run_tool(fake_openai, rpc, "WriteDocument", made)

    assert "file" in called.result, called.result
    assert "drive_file" not in called.result
    assert fake_google.drive(USER).files == []


@pytest.mark.parametrize(
    ("made", "google_type", "app", "link"),
    [
        (
            {
                "name": "Acme proposal.docx",
                "save_to_drive": True,
                "google_format": True,
                "title": "Acme proposal",
                "blocks": [{"text": "Hi"}],
            },
            GOOGLE_DOC,
            "Google Docs",
            "https://docs.google.com/document/d/{id}/edit",
        ),
        (
            {
                "name": "Acme pitch.pptx",
                "save_to_drive": True,
                "google_format": True,
                "slides": [{"title": "Why Acme"}, {"title": "Pricing"}],
            },
            GOOGLE_SLIDES,
            "Google Slides",
            "https://docs.google.com/presentation/d/{id}/edit",
        ),
    ],
    ids=["document", "deck"],
)
def test_a_document_or_deck_atlas_makes_is_a_google_doc_or_slides_in_the_atlas_folder(
    made: dict[str, Any],
    google_type: str,
    app: str,
    link: str,
    fake_openai: FakeOpenAI,
    rpc: Rpc,
    browser: TestClient,
    fake_google: FakeGoogle,
) -> None:
    connect_google(rpc, browser, fake_google, USER)

    called = run_tool(fake_openai, rpc, "WriteDocument", made)

    [folder] = folders_in(fake_google)
    [placed] = placed_as(fake_google, google_type)
    assert (placed.name, placed.parents) == (made["name"].rsplit(".", 1)[0], [folder.file_id])
    drive_file = {
        "provider": "google",
        "account": USER,
        "app": app,
        "link": link.format(id=placed.file_id),
    }
    assert called.result["drive_file"] == {**drive_file, "file_id": placed.file_id}
    assert "drive_lost" not in called.result
    published = rpc.call("artifact.get", {"id": called.result["file"]["id"]})["file"]
    assert published["drive_file"] == drive_file


@pytest.mark.parametrize(
    ("name", "sent_as", "google_type", "app"),
    [
        ("territory.xls", "application/vnd.ms-excel", GOOGLE_SHEET, "Google Sheets"),
        ("proposal.doc", "application/msword", GOOGLE_DOC, "Google Docs"),
        ("pitch.ppt", "application/vnd.ms-powerpoint", GOOGLE_SLIDES, "Google Slides"),
    ],
    ids=["xls", "doc", "ppt"],
)
def test_a_legacy_office_file_is_placed_as_its_google_kind(
    name: str,
    sent_as: str,
    google_type: str,
    app: str,
    monkeypatch: pytest.MonkeyPatch,
    fake_openai: FakeOpenAI,
    rpc: Rpc,
    browser: TestClient,
    fake_google: FakeGoogle,
    fake_cloud_computer: FakeCloudComputer,
) -> None:
    async def checked(spec: DocumentSpec, source: bytes, *_: object) -> Generated:
        return Generated(content="", verification=Verification(layout="passed"))

    # The file is a stand-in, not a real old Office file: its checks pass here.
    monkeypatch.setattr(document_runtime, "generate", checked)
    connect_google(rpc, browser, fake_google, USER)
    name_cloud_computer()
    fake_cloud_computer.file(f"work/{name}", b"\xd0\xcf\x11\xe0 an old Office file")

    called = run_tool(
        fake_openai,
        rpc,
        "PublishFile",
        {"path": f"work/{name}", "save_to_drive": True, "google_format": True},
    )

    [folder] = folders_in(fake_google)
    [placed] = placed_as(fake_google, google_type)
    assert (placed.name, placed.parents) == (name.rsplit(".", 1)[0], [folder.file_id])
    assert placed.converted_from == sent_as
    assert called.result["drive_file"]["app"] == app
    assert "drive_lost" not in called.result


def test_a_file_in_google_drive_stays_the_office_file_it_is_unless_a_google_one_was_asked_for(
    fake_openai: FakeOpenAI, rpc: Rpc, browser: TestClient, fake_google: FakeGoogle
) -> None:
    connect_google(rpc, browser, fake_google, USER)
    as_is = {key: value for key, value in PIPELINE.items() if key != "google_format"}

    kept = run_tool(fake_openai, rpc, "WriteDocument", as_is).result
    converted = run_tool(
        fake_openai, rpc, "WriteDocument", {**PIPELINE, "name": "Q4 forecast.xlsx"}
    ).result

    assert (
        kept["drive_file"]["app"] == "Excel" and converted["drive_file"]["app"] == "Google Sheets"
    )
    xlsx = "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet"
    assert [f.name for f in placed_as(fake_google, xlsx)] == ["Q4 pipeline.xlsx"]
    assert [f.name for f in sheets_in(fake_google)] == ["Q4 forecast"]
    assert "drive_lost" not in kept
