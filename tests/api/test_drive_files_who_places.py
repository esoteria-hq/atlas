"""Who may place a Drive file, and where: only in an Atlas folder only the rep sees (a shared one
sends the file to the top of the drive, private, the result saying why), never sharing it; in a
saved Routine's run as in chat, without a card; and, for work Atlas started itself, only after the
rep approves the save card
(.scratch/drive-files/issues/05-private-folder-routines-and-atlas-own-work.md)."""

from contextlib import closing
from typing import Any

import pytest
from fastapi.testclient import TestClient

from atlas.store import routines
from atlas.store.db import connect
from tests.api.google_accounts import connect_google, connect_microsoft
from tests.api.rpc import Json, Rpc
from tests.api.test_automatic_routines import settled
from tests.api.test_ws_approvals import decide, updates_until_settled
from tests.api.tool_runs import run_tool
from tests.fakes.fake_google import FakeGoogle
from tests.fakes.fake_microsoft import FakeMicrosoft
from tests.fakes.fake_openai import FakeOpenAI, ToolCall
from tests.fakes.google_data import FOLDER, GOOGLE_SHEET, DriveFile

# Made files are looked at before they may go to the drive.
pytestmark = pytest.mark.usefixtures("pages_look_fine")

REP = "rep@example.com"
MICROSOFT_REP = "rep@contoso.com"
PIPELINE: dict[str, Any] = {
    "name": "Q4 pipeline.xlsx",
    "save_to_drive": True,
    "google_format": True,
    "sheets": [{"name": "Deals", "rows": [["Account", "Amount"], ["Acme", 120]]}],
}


def sheets_in(fake_google: FakeGoogle) -> list[DriveFile]:
    return [f for f in fake_google.drive(REP).files if f.mime_type == GOOGLE_SHEET]


def atlas_folder(fake_google: FakeGoogle) -> DriveFile:
    [folder] = [f for f in fake_google.drive(REP).files if f.mime_type == FOLDER]
    return folder


def shared_anything(fake_google: FakeGoogle, fake_microsoft: FakeMicrosoft) -> list[str]:
    """Every request that would share a file: Drive's permissions, Graph's invite and links."""
    return [
        str(r.url)
        for r in [*fake_google.requests, *fake_microsoft.requests]
        if r.method != "GET" and any(w in r.url.path for w in ("permissions", "invite", "Link"))
    ]


def test_a_shared_atlas_folder_sends_the_file_to_the_top_of_the_drive_and_says_why(
    fake_openai: FakeOpenAI,
    rpc: Rpc,
    browser: TestClient,
    fake_google: FakeGoogle,
    fake_microsoft: FakeMicrosoft,
) -> None:
    connect_google(rpc, browser, fake_google, REP)
    run_tool(fake_openai, rpc, "WriteDocument", PIPELINE)
    atlas_folder(fake_google).shared = True

    called = run_tool(fake_openai, rpc, "WriteDocument", {**PIPELINE, "name": "Renewals.xlsx"})

    renewals = next(sheet for sheet in sheets_in(fake_google) if sheet.name == "Renewals")
    assert (renewals.parents, renewals.shared) == ([], False)
    assert called.result["drive_file"]["link"] == renewals.link
    assert called.result["drive_problem"] == "folder_shared"
    assert "shared" in called.result["drive_message"]
    published = rpc.call("artifact.get", {"id": called.result["file"]["id"]})["file"]
    assert published["drive_problem"] == "folder_shared"
    assert shared_anything(fake_google, fake_microsoft) == []


def test_a_shared_onedrive_atlas_folder_sends_the_file_to_the_top_of_onedrive(
    fake_openai: FakeOpenAI,
    rpc: Rpc,
    browser: TestClient,
    fake_google: FakeGoogle,
    fake_microsoft: FakeMicrosoft,
) -> None:
    connect_microsoft(rpc, browser, fake_microsoft, MICROSOFT_REP)
    run_tool(fake_openai, rpc, "WriteDocument", PIPELINE)
    drive = fake_microsoft.drive(MICROSOFT_REP)
    [folder] = [f for f in drive.files if f.folder]
    folder.shared_with = ["sam@contoso.com"]

    called = run_tool(fake_openai, rpc, "WriteDocument", {**PIPELINE, "name": "Renewals.xlsx"})

    renewals = next(f for f in drive.files if f.name == "Renewals.xlsx")
    assert (renewals.parent, renewals.shared_with) == ("", [])
    assert called.result["drive_file"]["link"] == renewals.web_url
    assert called.result["drive_problem"] == "folder_shared"
    assert shared_anything(fake_google, fake_microsoft) == []


def test_a_private_atlas_folder_takes_the_file_and_nothing_is_shared(
    fake_openai: FakeOpenAI,
    rpc: Rpc,
    browser: TestClient,
    fake_google: FakeGoogle,
    fake_microsoft: FakeMicrosoft,
) -> None:
    connect_google(rpc, browser, fake_google, REP)

    called = run_tool(fake_openai, rpc, "WriteDocument", PIPELINE)

    [sheet] = sheets_in(fake_google)
    assert (sheet.parents, sheet.shared) == ([atlas_folder(fake_google).file_id], False)
    assert "drive_problem" not in called.result
    assert shared_anything(fake_google, fake_microsoft) == []


def pipeline_routine(rpc: Rpc) -> str:
    return rpc.call(
        "routine.save",
        {
            "name": "Weekly pipeline",
            "instruction": "Make my Q4 pipeline sheet each Monday.",
            "trigger": {"kind": "schedule", "cron": "0 9 * * 1"},
        },
    )["routine"]["id"]


def run_routine(rpc: Rpc, fake_openai: FakeOpenAI, routine_id: str) -> Json:
    fake_openai.reply(ToolCall("WriteDocument", PIPELINE))
    fake_openai.reply("The pipeline sheet is made.")
    # Workbook creation includes the real converter and independent saved-byte verification.
    return settled(rpc, rpc.call("routine.run", {"routine_id": routine_id})["task_id"])


def test_a_saved_routine_s_spreadsheet_goes_into_the_atlas_folder_without_a_card(
    fake_openai: FakeOpenAI, rpc: Rpc, browser: TestClient, fake_google: FakeGoogle
) -> None:
    connect_google(rpc, browser, fake_google, REP)

    task = run_routine(rpc, fake_openai, pipeline_routine(rpc))

    assert task["status"] == "completed"
    [sheet] = sheets_in(fake_google)
    assert sheet.parents == [atlas_folder(fake_google).file_id]
    assert rpc.call("approval.list")["cards"] == []


def test_work_atlas_started_itself_asks_with_the_save_card_before_placing(
    fake_openai: FakeOpenAI, rpc: Rpc, browser: TestClient, fake_google: FakeGoogle
) -> None:
    connect_google(rpc, browser, fake_google, REP)
    routine_id = pipeline_routine(rpc)
    with closing(connect()) as database:
        routines.made_by_atlas(database, routine_id, "atlas_initiated", "a-wake-up")
        database.commit()

    run_routine(rpc, fake_openai, routine_id)

    assert fake_google.drive(REP).files == []
    [card] = rpc.call("approval.list")["cards"]
    assert card["status"] == "pending"
    assert card["heading"] == "Allow Atlas to save Q4 pipeline.xlsx to your drive?"
    rpc.settle_review_turns()
    fake_openai.reply("It's in your Drive.")
    decide(rpc, card, "approve")
    assert updates_until_settled(rpc)[-1]["status"] == "sent"
    # The save card asks for no Google Sheet, so the workbook goes up as it is.
    [sheet] = [
        f
        for f in fake_google.drive(REP).files
        if f.mime_type == "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet"
    ]
    assert sheet.parents == [atlas_folder(fake_google).file_id]
