"""What the desktop's file keys read of a Drive file wherever they show it: the side pane's chat
files, a Routine's card in the Trail and the Documents reader all carry its Drive file, and the
Documents list keeps it; Download names a legacy file as the Office file it is now; Save to Drive
of a spreadsheet that isn't a Drive file yet makes it one
(.scratch/drive-files/issues/08-side-pane-trail-documents-open-in-app.md)."""

from datetime import UTC, datetime
from typing import Any

import pytest
from fastapi.testclient import TestClient

from atlas.document_models import DocumentSpec, Generated, Verification
from atlas.integrations import document_runtime
from tests.api.cloud_computers import name_cloud_computer
from tests.api.document_records import sent
from tests.api.google_accounts import connect_google
from tests.api.rpc import Rpc
from tests.api.test_drive_files_who_places import pipeline_routine, run_routine
from tests.api.tool_runs import run_tool
from tests.fakes.fake_cloud_computer import FakeCloudComputer
from tests.fakes.fake_google import FakeGoogle
from tests.fakes.fake_openai import FakeOpenAI
from tests.fakes.google_data import FOLDER, GOOGLE_SHEET, DriveFile

# Made files are looked at before they may go to the drive.
pytestmark = pytest.mark.usefixtures("pages_look_fine")

REP = "rep@example.com"
PIPELINE: dict[str, Any] = {
    "name": "Q4 pipeline.xlsx",
    "save_to_drive": True,
    "google_format": True,
    "sheets": [{"name": "Deals", "rows": [["Account", "Amount"], ["Acme", 120]]}],
}


def the_sheet(fake_google: FakeGoogle) -> DriveFile:
    [sheet] = [f for f in fake_google.drive(REP).files if f.mime_type == GOOGLE_SHEET]
    return sheet


def drive_file_of(sheet: DriveFile) -> dict[str, str]:
    return {"provider": "google", "account": REP, "app": "Google Sheets", "link": sheet.link}


def test_a_routine_s_card_carries_the_drive_file_its_run_made(
    fake_openai: FakeOpenAI, rpc: Rpc, browser: TestClient, fake_google: FakeGoogle
) -> None:
    connect_google(rpc, browser, fake_google, REP)

    task = run_routine(rpc, fake_openai, pipeline_routine(rpc))

    [file] = rpc.call("execution.get", {"task_id": task["id"]})["card"]["files"]
    assert file["drive_file"] == drive_file_of(the_sheet(fake_google))
    assert file["drive_problem"] is None


def test_a_drive_file_made_in_a_chat_is_on_the_documents_page_with_its_drive_file(
    fake_openai: FakeOpenAI, rpc: Rpc, browser: TestClient, fake_google: FakeGoogle
) -> None:
    connect_google(rpc, browser, fake_google, REP)
    file_id = run_tool(fake_openai, rpc, "WriteDocument", PIPELINE).result["file"]["id"]
    sent(file_id, datetime.now(UTC))

    [listed] = rpc.call("document.list")["documents"]
    opened = rpc.call("artifact.get", {"id": listed["file_id"]})["file"]

    assert (listed["title"], listed["file_id"]) == ("Q4 pipeline", file_id)
    assert opened["drive_file"] == drive_file_of(the_sheet(fake_google))


def test_download_of_a_legacy_spreadsheet_in_google_is_named_as_the_xlsx_it_is_now(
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
    connect_google(rpc, browser, fake_google, REP)
    name_cloud_computer()
    fake_cloud_computer.file("work/territory.xls", b"\xd0\xcf\x11\xe0 an old Office file")
    called = run_tool(
        fake_openai,
        rpc,
        "PublishFile",
        {"save_to_drive": True, "google_format": True, "path": "work/territory.xls"},
    )
    the_sheet(fake_google).sheets = {"Territory": [["Region", "Rep"], ["West", "Dana"]]}

    chunk = rpc.call("artifact.read", {"id": called.result["file"]["id"]})

    assert (chunk["name"], chunk["drive_state"]) == ("territory.xlsx", "current")


def test_save_to_drive_of_a_spreadsheet_that_isn_t_a_drive_file_yet_makes_it_one(
    fake_openai: FakeOpenAI, rpc: Rpc, browser: TestClient, fake_google: FakeGoogle
) -> None:
    made = run_tool(fake_openai, rpc, "WriteDocument", PIPELINE).result
    assert made["drive_problem"] == "not_connected"
    connect_google(rpc, browser, fake_google, REP)

    saved = rpc.call("artifact.save_to_drive", {"id": made["file"]["id"]})

    # Save to Drive asks for no Google Sheet, so the workbook goes up as it is.
    [sheet] = [
        f
        for f in fake_google.drive(REP).files
        if f.mime_type == "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet"
    ]
    [folder] = [f for f in fake_google.drive(REP).files if f.mime_type == FOLDER]
    assert (sheet.name, sheet.parents) == ("Q4 pipeline.xlsx", [folder.file_id])
    assert saved["refused"] is None and saved["place"]["provider"] == "google"
    assert sheet.file_id in saved["place"]["url"]
    file = rpc.call("artifact.get", {"id": made["file"]["id"]})["file"]
    assert (file["drive_file"]["app"], file["drive_problem"]) == ("Excel", None)
