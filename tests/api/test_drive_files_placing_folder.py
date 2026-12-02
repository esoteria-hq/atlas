"""The Atlas folder in the user's Drive and new versions of the files in it: the folder is made
once, found by its id after a rename or move, shared by files placed at the same moment and replaced
once trashed; a new version never writes over an edit the user makes while Atlas saves, and one of a
sheet the user shared since is a separate private sheet."""

import pytest
from fastapi.testclient import TestClient

from tests.api.drive_placing_cases import (
    CORRECTED,
    PIPELINE,
    USER,
    folder_lock_refusals,
    folders_asked,
    folders_in,
    made_twice,
    sheets_in,
)
from tests.api.google_accounts import connect_google
from tests.api.rpc import Rpc
from tests.api.tool_runs import once_answered, run_tool, tool_output
from tests.fakes.fake_google import FakeGoogle
from tests.fakes.fake_openai import FakeOpenAI, Hold, ToolCall
from tests.fakes.google_data import DriveFile
from tests.waits import HANG_GUARD, until

# Made files are looked at before they may go to the drive.
pytestmark = pytest.mark.usefixtures("pages_look_fine")


def test_the_atlas_folder_is_made_once_and_found_by_its_id_after_a_rename_or_move(
    fake_openai: FakeOpenAI, rpc: Rpc, browser: TestClient, fake_google: FakeGoogle
) -> None:
    connect_google(rpc, browser, fake_google, USER)
    run_tool(fake_openai, rpc, "WriteDocument", PIPELINE)
    [folder] = folders_in(fake_google)
    folder.name, folder.parents = "Atlas work", ["the-users-projects"]

    run_tool(fake_openai, rpc, "WriteDocument", {**PIPELINE, "name": "Renewals.xlsx"})

    assert folders_in(fake_google) == [folder]
    assert [sheet.parents for sheet in sheets_in(fake_google)] == [[folder.file_id]] * 2


def test_files_placed_at_the_same_moment_share_one_atlas_folder(
    monkeypatch: pytest.MonkeyPatch,
    fake_openai: FakeOpenAI,
    rpc: Rpc,
    browser: TestClient,
    fake_google: FakeGoogle,
) -> None:
    connect_google(rpc, browser, fake_google, USER)
    fake_google.folder_hold = hold = Hold()
    both_made = made_twice(monkeypatch)
    fake_openai.reply(ToolCall("WriteDocument", PIPELINE))
    fake_openai.reply(ToolCall("WriteDocument", {**PIPELINE, "name": "Renewals.xlsx"}))
    fake_openai.reply("Done.")
    fake_openai.reply("Done.")
    first, second = (rpc.call("session.create")["session_id"] for _ in range(2))

    turned_away = folder_lock_refusals(monkeypatch)

    rpc.call("prompt.submit", {"session_id": first, "text": "Make the Q4 pipeline sheet"})
    hold.wait_reached()
    rpc.call("prompt.submit", {"session_id": second, "text": "Make the renewals sheet"})
    assert both_made.wait(HANG_GUARD)
    # The second run reaches the Atlas folder while the first is still making it: it waits behind
    # the first, or asks for a folder of its own.
    until(lambda: turned_away[0] or len(folders_asked(fake_google)) >= 2)
    hold.release()
    finished: set[str] = set()
    while finished != {first, second}:
        event = rpc.event()
        if event["type"] == "message.complete":
            finished.add(event["session_id"])

    [folder] = folders_in(fake_google)
    assert [sheet.parents for sheet in sheets_in(fake_google)] == [[folder.file_id]] * 2


def test_a_trashed_atlas_folder_is_replaced_with_a_new_one(
    fake_openai: FakeOpenAI, rpc: Rpc, browser: TestClient, fake_google: FakeGoogle
) -> None:
    connect_google(rpc, browser, fake_google, USER)
    run_tool(fake_openai, rpc, "WriteDocument", PIPELINE)
    [trashed] = folders_in(fake_google)
    trashed.trashed = True

    run_tool(fake_openai, rpc, "WriteDocument", {**PIPELINE, "name": "Renewals.xlsx"})

    [fresh] = [folder for folder in folders_in(fake_google) if not folder.trashed]
    assert (fresh.name, fresh.parents) == ("Atlas", [])
    renewals = next(sheet for sheet in sheets_in(fake_google) if sheet.name == "Renewals")
    assert renewals.parents == [fresh.file_id]


def test_a_new_version_never_writes_over_an_edit_the_rep_makes_while_atlas_saves(
    fake_openai: FakeOpenAI, rpc: Rpc, browser: TestClient, fake_google: FakeGoogle
) -> None:
    connect_google(rpc, browser, fake_google, USER)

    def rep_types(sheet: DriveFile) -> None:
        sheet.sheets["Deals"][1].append("Call Priya")
        sheet.modified = "2026-10-21T09:30:00.000Z"

    # Drive can't refuse a save once the file changed, so an edit between Atlas's last look and
    # its upload would be written over: Atlas never replaces a Google file's content.
    fake_google.drive_writes.replacing = rep_types
    fake_openai.reply(ToolCall("WriteDocument", PIPELINE, call_id="made"))
    fake_openai.reply(ToolCall("WriteDocument", CORRECTED, call_id="remade"))
    fake_openai.reply("Done.")

    rpc.submit(rpc.call("session.create")["session_id"], "Make the Q4 pipeline sheet, then redo it")

    first, beside = sheets_in(fake_google)
    assert first.sheets == {"Deals": [["Account", "Amount"], ["Acme", "120"]]}
    assert beside.sheets == {"Deals": [["Account", "Amount"], ["Acme", "150"]]}
    made, remade = tool_output(fake_openai, "made"), tool_output(fake_openai, "remade")
    assert made["drive_file"]["file_id"] == first.file_id
    assert remade["drive_file"]["file_id"] == beside.file_id
    assert "separate file" in remade["drive_message"]


def test_a_new_version_of_a_sheet_the_rep_shared_since_is_a_separate_private_sheet(
    fake_openai: FakeOpenAI, rpc: Rpc, browser: TestClient, fake_google: FakeGoogle
) -> None:
    connect_google(rpc, browser, fake_google, USER)

    def share() -> None:
        sheets_in(fake_google)[0].shared = True

    fake_openai.reply(ToolCall("WriteDocument", PIPELINE, call_id="made"))
    fake_openai.reply(
        ToolCall("WriteDocument", CORRECTED, call_id="remade"),
        when=once_answered("made", share),
    )
    fake_openai.reply("Done.")

    rpc.submit(rpc.call("session.create")["session_id"], "Make the Q4 pipeline sheet, then redo it")

    shared, new = sheets_in(fake_google)
    assert shared.sheets == {"Deals": [["Account", "Amount"], ["Acme", "120"]]}
    assert (new.shared, new.sheets) == (False, {"Deals": [["Account", "Amount"], ["Acme", "150"]]})
    remade = tool_output(fake_openai, "remade")
    assert remade["drive_file"]["file_id"] == new.file_id
    assert "shared" in remade["drive_message"]
