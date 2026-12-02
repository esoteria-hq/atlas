"""Placing a spreadsheet in Drive (.scratch/drive-files/issues/01-spreadsheet-becomes-a-google-
sheet.md): a file Atlas makes stays in Atlas unless the user asks for their Drive; then a
spreadsheet made by the document worker or published from the cloud computer becomes a Google Sheet
in the Atlas folder, without a card, only once its checks passed."""

import base64
from typing import Any

import pytest
from fastapi.testclient import TestClient

from atlas.document_models import CheckStatus, DocumentSpec, Generated, Verification
from atlas.integrations import document_runtime
from tests.api.cloud_computers import name_cloud_computer
from tests.api.drive_placing_cases import (
    PIPELINE,
    USER,
    folders_in,
    rendered_pages,
    sheets_in,
    workbook,
)
from tests.api.google_accounts import connect_google
from tests.api.rpc import Rpc
from tests.api.tool_runs import run_tool
from tests.fakes.fake_cloud_computer import FakeCloudComputer
from tests.fakes.fake_google import FakeGoogle
from tests.fakes.fake_openai import FakeOpenAI
from tests.fakes.side_calls import is_vision_call

# Made files are looked at before they may go to the drive.
pytestmark = pytest.mark.usefixtures("pages_look_fine")


@pytest.mark.parametrize(
    "made",
    [
        {k: v for k, v in PIPELINE.items() if k != "save_to_drive"},
        {"name": "Acme proposal.docx", "blocks": [{"text": "Annual price: 42000"}]},
        {"name": "Acme deck.pptx", "slides": [{"title": "Acme", "body": ["Renewal"]}]},
    ],
    ids=["spreadsheet", "document", "deck"],
)
def test_a_file_atlas_makes_stays_in_atlas_unless_the_user_asks_for_their_drive(
    made: dict[str, Any],
    fake_openai: FakeOpenAI,
    rpc: Rpc,
    browser: TestClient,
    fake_google: FakeGoogle,
) -> None:
    connect_google(rpc, browser, fake_google, USER)

    called = run_tool(fake_openai, rpc, "WriteDocument", made)

    assert "file" in called.result, called.result
    assert fake_google.drive(USER).files == []
    assert "drive_file" not in called.result
    assert "stays in Atlas" in called.result["drive_message"]
    assert rpc.call("approval.list")["cards"] == []
    assert (
        rpc.call("artifact.get", {"id": called.result["file"]["id"]})["file"]["drive_file"] is None
    )


def test_a_spreadsheet_atlas_makes_is_a_google_sheet_in_the_atlas_folder(
    fake_openai: FakeOpenAI, rpc: Rpc, browser: TestClient, fake_google: FakeGoogle
) -> None:
    connect_google(rpc, browser, fake_google, USER)

    called = run_tool(fake_openai, rpc, "WriteDocument", PIPELINE)

    [folder] = folders_in(fake_google)
    [sheet] = sheets_in(fake_google)
    assert (folder.name, folder.parents) == ("Atlas", [])
    assert (sheet.name, sheet.parents) == ("Q4 pipeline", [folder.file_id])
    assert sheet.sheets == {"Deals": [["Account", "Amount"], ["Acme", "120"]]}
    link = f"https://docs.google.com/spreadsheets/d/{sheet.file_id}/edit"
    drive_file = {"provider": "google", "account": USER, "app": "Google Sheets", "link": link}
    assert called.result["drive_file"] == {**drive_file, "file_id": sheet.file_id}
    assert rpc.call("approval.list")["cards"] == []
    published = rpc.call("artifact.get", {"id": called.result["file"]["id"]})["file"]
    assert published["drive_file"] == drive_file


def test_a_spreadsheet_published_from_the_cloud_computer_is_a_google_sheet_too(
    fake_openai: FakeOpenAI,
    rpc: Rpc,
    browser: TestClient,
    fake_google: FakeGoogle,
    fake_cloud_computer: FakeCloudComputer,
) -> None:
    connect_google(rpc, browser, fake_google, USER)
    name_cloud_computer()
    fake_cloud_computer.file("work/territory.xlsx", workbook(["Region", "Owner"], ["West", "Dana"]))

    called = run_tool(
        fake_openai,
        rpc,
        "PublishFile",
        {"save_to_drive": True, "google_format": True, "path": "work/territory.xlsx"},
    )

    [folder] = folders_in(fake_google)
    [sheet] = sheets_in(fake_google)
    assert (sheet.name, sheet.parents) == ("territory", [folder.file_id])
    assert sheet.sheets == {"Territory": [["Region", "Owner"], ["West", "Dana"]]}
    assert called.result["drive_file"]["link"] == sheet.link
    assert called.result["drive_file"]["app"] == "Google Sheets"


@pytest.mark.parametrize("calculation", ["passed", "failed", "unavailable"])
def test_cloud_workbook_checks_control_drive_placement_and_remain_available(
    calculation: CheckStatus,
    monkeypatch: pytest.MonkeyPatch,
    fake_openai: FakeOpenAI,
    rpc: Rpc,
    browser: TestClient,
    fake_google: FakeGoogle,
    fake_cloud_computer: FakeCloudComputer,
) -> None:
    connect_google(rpc, browser, fake_google, USER)
    name_cloud_computer()
    original = workbook(["Region", "Owner"], ["West", "Dana"])
    fake_cloud_computer.file("work/territory.xlsx", original)

    async def inspected(spec: DocumentSpec, source: bytes, *_: object) -> Generated:
        checks = Verification(calculation=calculation, layout="passed")
        return Generated(content="", verification=checks)

    monkeypatch.setattr(document_runtime, "generate", inspected)
    called = run_tool(
        fake_openai,
        rpc,
        "PublishFile",
        {"save_to_drive": True, "google_format": True, "path": "work/territory.xlsx"},
    )

    assert called.result["verification"]["calculation"] == calculation
    published = called.result["file"]
    assert (
        rpc.call("artifact.get", {"id": published["id"]})["file"]["verification"]["calculation"]
        == calculation
    )
    assert fake_cloud_computer.content("work/territory.xlsx") == original
    if calculation != "passed":
        # A check that failed or couldn't run leaves it unfinished: never in the drive.
        assert (
            base64.b64decode(rpc.call("artifact.read", {"id": published["id"]})["data"]) == original
        )
        assert fake_google.drive(USER).files == []
        assert "drive_file" not in called.result
        assert "Not finished" in called.result["message"]
    else:
        [sheet] = sheets_in(fake_google)
        assert called.result["drive_file"]["file_id"] == sheet.file_id
        assert sheet.sheets == {"Territory": [["Region", "Owner"], ["West", "Dana"]]}


def test_a_spreadsheet_whose_checks_failed_stays_a_chat_file(
    monkeypatch: pytest.MonkeyPatch,
    fake_openai: FakeOpenAI,
    rpc: Rpc,
    browser: TestClient,
    fake_google: FakeGoogle,
) -> None:
    connect_google(rpc, browser, fake_google, USER)
    rendered_pages(monkeypatch)
    fake_openai.reply(
        '{"passed": false, "reason": "The Amount column is cut off."}', when=is_vision_call
    )

    called = run_tool(fake_openai, rpc, "WriteDocument", PIPELINE)

    assert called.result["verification"]["layout"] == "failed"
    assert "drive_file" not in called.result
    assert fake_google.drive(USER).files == []
    published = rpc.call("artifact.get", {"id": called.result["file"]["id"]})["file"]
    assert published["drive_file"] is None
