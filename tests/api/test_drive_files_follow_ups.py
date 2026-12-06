"""Follow-up edits keep the user's changes and find the same Sheet after it moves."""

import pytest
from fastapi.testclient import TestClient

from tests.api.drive_follow_up_cases import PIPELINE, USER, close_dates, placed_as
from tests.api.google_accounts import connect_google
from tests.api.rpc import Rpc
from tests.api.tool_runs import run_tool
from tests.fakes.fake_google import FakeGoogle
from tests.fakes.fake_openai import FakeOpenAI
from tests.fakes.google_data import FOLDER, GOOGLE_SHEET, DriveFile

pytestmark = pytest.mark.usefixtures("pages_look_fine")


def test_a_follow_up_in_a_later_chat_edits_the_same_sheet_keeping_what_the_rep_typed(
    fake_openai: FakeOpenAI, rpc: Rpc, browser: TestClient, fake_google: FakeGoogle
) -> None:
    connect_google(rpc, browser, fake_google, USER)
    made = run_tool(fake_openai, rpc, "WriteDocument", PIPELINE).result
    [sheet] = placed_as(fake_google, GOOGLE_SHEET)
    assert made["drive_file"]["file_id"] == sheet.file_id
    assert "RunGoogleMethod" in made["drive_message"]
    # The user typed a new amount into the Sheet in their browser.
    sheet.sheets["Deals"][1][1] = "150"

    found = run_tool(fake_openai, rpc, "SearchConnectedFiles", {"name": "Q4 pipeline"}).result
    [listed] = found["files"]
    edited = run_tool(fake_openai, rpc, "RunGoogleMethod", close_dates(listed["file_id"])).result

    assert edited["message"].startswith("Done:"), edited
    assert placed_as(fake_google, GOOGLE_SHEET) == [sheet]
    assert sheet.sheets == {
        "Deals": [["Account", "Amount", "Close date"], ["Acme", "150", "2026-11-30"]]
    }
    assert rpc.call("approval.list")["cards"] == []


def test_document_edit_of_the_sheet_in_a_later_chat_points_to_editing_it_in_place(
    fake_openai: FakeOpenAI, rpc: Rpc, browser: TestClient, fake_google: FakeGoogle
) -> None:
    connect_google(rpc, browser, fake_google, USER)
    made = run_tool(fake_openai, rpc, "WriteDocument", PIPELINE).result
    [sheet] = placed_as(fake_google, GOOGLE_SHEET)
    sheet.sheets["Deals"][1][1] = "150"
    remade = {
        "name": "Q4 pipeline.xlsx",
        "save_to_drive": True,
        "google_format": True,
        "source": {"published_id": made["file"]["id"]},
        "sheets": [{"name": "Deals", "cells": {"C1": "Close date"}}],
    }

    refused = run_tool(fake_openai, rpc, "WriteDocument", remade).result

    assert "RunGoogleMethod" in refused["error"]
    assert sheet.file_id in refused["error"]
    assert placed_as(fake_google, GOOGLE_SHEET) == [sheet]
    assert sheet.sheets["Deals"] == [["Account", "Amount"], ["Acme", "150"]]
    assert len(rpc.call("artifact.list")["files"]) == 1


def test_a_sheet_the_rep_moved_is_edited_in_its_new_folder(
    fake_openai: FakeOpenAI, rpc: Rpc, browser: TestClient, fake_google: FakeGoogle
) -> None:
    connect_google(rpc, browser, fake_google, USER)
    made = run_tool(fake_openai, rpc, "WriteDocument", PIPELINE).result
    [sheet] = placed_as(fake_google, GOOGLE_SHEET)
    fake_google.drive(USER).add(DriveFile("drive-deals", "Deals 2026", FOLDER))
    sheet.parents = ["drive-deals"]

    edited = run_tool(
        fake_openai, rpc, "RunGoogleMethod", close_dates(made["drive_file"]["file_id"])
    ).result

    assert edited["message"].startswith("Done:"), edited
    assert (placed_as(fake_google, GOOGLE_SHEET), sheet.parents) == ([sheet], ["drive-deals"])
    assert sheet.sheets["Deals"][0] == ["Account", "Amount", "Close date"]
