"""Placing a Drive file for a Microsoft rep: a spreadsheet, document or deck Atlas makes goes into
the Atlas folder of their OneDrive as the Excel, Word or PowerPoint file itself, without a card,
the folder found again by its recorded id, and the card opens it in the app on the web
(.scratch/drive-files/issues/03-microsoft-atlas-folder-in-onedrive.md)."""

import base64
from typing import Any

import pytest
from fastapi.testclient import TestClient

from tests.api.google_accounts import connect_microsoft
from tests.api.rpc import Rpc
from tests.api.tool_runs import once_answered, run_tool, tool_output
from tests.fakes.documents import xlsx_with
from tests.fakes.fake_microsoft import FakeMicrosoft, OneDriveFile
from tests.fakes.fake_openai import FakeOpenAI, ToolCall

# Made files are looked at before they may go to the drive.
pytestmark = pytest.mark.usefixtures("pages_look_fine")

REP = "rep@contoso.com"
PIPELINE: dict[str, Any] = {
    "name": "Q4 pipeline.xlsx",
    "save_to_drive": True,
    "sheets": [{"name": "Deals", "rows": [["Account", "Amount"], ["Acme", 120]]}],
}
# The same workbook with Acme's amount corrected: a new version within the same work.
CORRECTED: dict[str, Any] = {
    **PIPELINE,
    "sheets": [{"name": "Deals", "rows": [["Account", "Amount"], ["Acme", 150]]}],
}


def folders_in(fake_microsoft: FakeMicrosoft) -> list[OneDriveFile]:
    return [f for f in fake_microsoft.drive(REP).files if f.folder]


def files_in(fake_microsoft: FakeMicrosoft) -> list[OneDriveFile]:
    return [f for f in fake_microsoft.drive(REP).files if not f.folder]


@pytest.mark.parametrize(
    ("made", "app"),
    [
        (PIPELINE, "Excel"),
        (
            {
                "name": "Acme proposal.docx",
                "save_to_drive": True,
                "title": "Acme",
                "blocks": [{"text": "Hi"}],
            },
            "Word",
        ),
        (
            {"name": "Acme pitch.pptx", "save_to_drive": True, "slides": [{"title": "Why Acme"}]},
            "PowerPoint",
        ),
    ],
    ids=["spreadsheet", "document", "deck"],
)
def test_an_office_file_atlas_makes_lands_in_the_onedrive_atlas_folder_as_it_is(
    made: dict[str, Any],
    app: str,
    fake_openai: FakeOpenAI,
    rpc: Rpc,
    browser: TestClient,
    fake_microsoft: FakeMicrosoft,
) -> None:
    connect_microsoft(rpc, browser, fake_microsoft, REP)

    called = run_tool(fake_openai, rpc, "WriteDocument", made)

    [folder] = folders_in(fake_microsoft)
    [placed] = files_in(fake_microsoft)
    assert (folder.name, folder.parent) == ("Atlas", "")
    assert (placed.name, placed.parent) == (made["name"], folder.item_id)
    made_bytes = rpc.call("artifact.read", {"id": called.result["file"]["id"]})["data"]
    assert placed.content == base64.b64decode(made_bytes)
    drive_file = {"provider": "microsoft", "account": REP, "app": app, "link": placed.web_url}
    assert placed.web_url.startswith("https://contoso-my.sharepoint.com/")
    file_id = f"{placed.drive_id}/{placed.item_id}"
    assert called.result["drive_file"] == {**drive_file, "file_id": file_id}
    assert "drive_lost" not in called.result
    assert rpc.call("approval.list")["cards"] == []
    published = rpc.call("artifact.get", {"id": called.result["file"]["id"]})["file"]
    assert published["drive_file"] == drive_file


def test_the_onedrive_atlas_folder_is_made_once_and_found_by_its_id_after_a_rename_or_move(
    fake_openai: FakeOpenAI, rpc: Rpc, browser: TestClient, fake_microsoft: FakeMicrosoft
) -> None:
    connect_microsoft(rpc, browser, fake_microsoft, REP)
    run_tool(fake_openai, rpc, "WriteDocument", PIPELINE)
    [folder] = folders_in(fake_microsoft)
    folder.name, folder.parent = "Atlas work", "the-reps-projects"

    run_tool(fake_openai, rpc, "WriteDocument", {**PIPELINE, "name": "Renewals.xlsx"})

    assert folders_in(fake_microsoft) == [folder]
    assert [f.parent for f in files_in(fake_microsoft)] == [folder.item_id] * 2


def test_a_deleted_onedrive_atlas_folder_is_replaced_with_a_new_one(
    fake_openai: FakeOpenAI, rpc: Rpc, browser: TestClient, fake_microsoft: FakeMicrosoft
) -> None:
    connect_microsoft(rpc, browser, fake_microsoft, REP)
    run_tool(fake_openai, rpc, "WriteDocument", PIPELINE)
    [deleted] = folders_in(fake_microsoft)
    deleted.deleted = True

    run_tool(fake_openai, rpc, "WriteDocument", {**PIPELINE, "name": "Renewals.xlsx"})

    [fresh] = [folder for folder in folders_in(fake_microsoft) if not folder.deleted]
    assert (fresh.name, fresh.parent) == ("Atlas", "")
    renewals = next(f for f in files_in(fake_microsoft) if f.name == "Renewals.xlsx")
    assert renewals.parent == fresh.item_id


def test_a_file_named_like_one_already_in_the_atlas_folder_gets_a_new_name(
    fake_openai: FakeOpenAI, rpc: Rpc, browser: TestClient, fake_microsoft: FakeMicrosoft
) -> None:
    connect_microsoft(rpc, browser, fake_microsoft, REP)
    run_tool(fake_openai, rpc, "WriteDocument", PIPELINE)

    called = run_tool(fake_openai, rpc, "WriteDocument", PIPELINE)

    names = sorted(f.name for f in files_in(fake_microsoft))
    assert names == ["Q4 pipeline 1.xlsx", "Q4 pipeline.xlsx"]
    second = next(f for f in files_in(fake_microsoft) if f.name == "Q4 pipeline 1.xlsx")
    assert called.result["drive_file"]["link"] == second.web_url


def test_a_new_version_within_the_same_work_goes_into_the_same_onedrive_file(
    fake_openai: FakeOpenAI, rpc: Rpc, browser: TestClient, fake_microsoft: FakeMicrosoft
) -> None:
    connect_microsoft(rpc, browser, fake_microsoft, REP)
    fake_openai.reply(ToolCall("WriteDocument", PIPELINE, call_id="made"))
    fake_openai.reply(ToolCall("WriteDocument", CORRECTED, call_id="remade"))
    fake_openai.reply("Done.")
    session_id = rpc.call("session.create")["session_id"]

    rpc.submit(session_id, "Make the Q4 pipeline sheet, and check Acme's amount")

    [placed] = files_in(fake_microsoft)
    remade = tool_output(fake_openai, "remade")
    made_bytes = rpc.call("artifact.read", {"id": remade["file"]["id"]})["data"]
    assert placed.content == base64.b64decode(made_bytes)
    assert tool_output(fake_openai, "made")["drive_file"] == remade["drive_file"]
    assert remade["drive_file"]["link"] == placed.web_url


def test_a_new_version_never_writes_over_what_the_rep_changed_in_the_workbook(
    fake_openai: FakeOpenAI, rpc: Rpc, browser: TestClient, fake_microsoft: FakeMicrosoft
) -> None:
    connect_microsoft(rpc, browser, fake_microsoft, REP)
    theirs = xlsx_with({"Deals": [["Account", "Amount"], ["Acme", 120], ["Globex", 75]]})

    def rep_types() -> None:
        files_in(fake_microsoft)[0].content = theirs

    fake_openai.reply(ToolCall("WriteDocument", PIPELINE, call_id="made"))
    fake_openai.reply(
        ToolCall("WriteDocument", CORRECTED, call_id="remade"),
        when=once_answered("made", rep_types),
    )
    fake_openai.reply("Done.")

    rpc.submit(rpc.call("session.create")["session_id"], "Make the Q4 pipeline sheet, then redo it")

    [placed] = files_in(fake_microsoft)
    assert (placed.content, placed.versions) == (theirs, [])
    remade = tool_output(fake_openai, "remade")
    assert "drive_file" not in remade
    assert "RunMicrosoftMethod" in remade["drive_message"]


def test_a_new_version_of_a_workbook_the_rep_shared_since_is_a_separate_private_one(
    fake_openai: FakeOpenAI, rpc: Rpc, browser: TestClient, fake_microsoft: FakeMicrosoft
) -> None:
    connect_microsoft(rpc, browser, fake_microsoft, REP)

    def share() -> None:
        files_in(fake_microsoft)[0].shared_with = ["sam@contoso.com"]

    fake_openai.reply(ToolCall("WriteDocument", PIPELINE, call_id="made"))
    fake_openai.reply(
        ToolCall("WriteDocument", CORRECTED, call_id="remade"),
        when=once_answered("made", share),
    )
    fake_openai.reply("Done.")

    rpc.submit(rpc.call("session.create")["session_id"], "Make the Q4 pipeline sheet, then redo it")

    shared, new = files_in(fake_microsoft)
    assert shared.versions == []
    assert new.shared_with == []
    remade = tool_output(fake_openai, "remade")
    assert remade["drive_file"]["file_id"] == f"{new.drive_id}/{new.item_id}"
    assert "shared" in remade["drive_message"]
