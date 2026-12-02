"""Follow-up changes to an Excel Drive file Atlas made in OneDrive: the same workbook is edited
through Graph's workbook ranges, keeping what the rep typed into it, with no card while only the
rep sees it; each edit names the workbook's eTag it was worked out from, so a clash with the rep's
own edit is read again and redone; a workbook the rep shared, or one Atlas didn't make, still gets
a card; a deleted one is never looked for, and the change goes into a new Drive file
(.scratch/drive-files/issues/10-follow-ups-edit-the-same-excel-file.md)."""

from typing import Any

import pytest
from fastapi.testclient import TestClient

from tests.api.drive_file_reads import cells
from tests.api.google_accounts import connect_microsoft
from tests.api.rpc import Rpc
from tests.api.tool_runs import run_tool, tool_output
from tests.fakes.documents import xlsx_with
from tests.fakes.fake_microsoft import FakeMicrosoft, OneDriveFile
from tests.fakes.fake_openai import FakeOpenAI, ToolCall

# Made files are looked at before they may go to the drive.
pytestmark = pytest.mark.usefixtures("pages_look_fine")

type Json = dict[str, Any]

REP = "rep@contoso.com"
PIPELINE: Json = {
    "name": "Q4 pipeline.xlsx",
    "save_to_drive": True,
    "sheets": [{"name": "Deals", "rows": [["Account", "Amount"], ["Acme", 120]]}],
}
# What the rep made of the workbook in Excel on the web.
EDITED: dict[str, list[list[object]]] = {"Deals": [["Account", "Amount"], ["Acme", 150]]}


def workbooks(fake_microsoft: FakeMicrosoft) -> list[OneDriveFile]:
    return [f for f in fake_microsoft.drive(REP).files if f.name.endswith(".xlsx")]


def close_dates(workbook: OneDriveFile, etag: str) -> Json:
    """The model's call adding a close-date column to `workbook`, worked out from `etag`."""
    return {
        "method": "drives.items.workbook.worksheets.UpdateRange",
        "parameters": {
            "drive-id": workbook.drive_id,
            "driveItem-id": workbook.item_id,
            "workbookWorksheet-id": "Deals",
            "address": "C1:C2",
            "If-Match": etag,
        },
        "body": {"values": [["Close date"], ["2026-11-30"]]},
        "summary": "Add a close-date column",
    }


def test_a_follow_up_in_a_later_chat_edits_the_same_workbook_keeping_what_the_rep_typed(
    fake_openai: FakeOpenAI, rpc: Rpc, browser: TestClient, fake_microsoft: FakeMicrosoft
) -> None:
    connect_microsoft(rpc, browser, fake_microsoft, REP)
    made = run_tool(fake_openai, rpc, "WriteDocument", PIPELINE).result
    [workbook] = workbooks(fake_microsoft)
    assert "RunMicrosoftMethod" in made["drive_message"]
    assert workbook.item_id in made["drive_message"]
    workbook.content = xlsx_with(EDITED)

    edited = run_tool(
        fake_openai, rpc, "RunMicrosoftMethod", close_dates(workbook, workbook.etag)
    ).result

    assert edited["message"].startswith("Done:"), edited
    assert workbooks(fake_microsoft) == [workbook]
    assert cells(workbook.content) == [
        ["Account", "Amount", "Close date"],
        ["Acme", "150", "2026-11-30"],
    ]
    assert rpc.call("approval.list")["cards"] == []


def test_an_edit_worked_out_before_the_rep_s_own_is_read_again_and_redone(
    fake_openai: FakeOpenAI, rpc: Rpc, browser: TestClient, fake_microsoft: FakeMicrosoft
) -> None:
    connect_microsoft(rpc, browser, fake_microsoft, REP)
    run_tool(fake_openai, rpc, "WriteDocument", PIPELINE)
    [workbook] = workbooks(fake_microsoft)
    read_before = workbook.etag
    # The rep edited it in Excel on the web after Atlas read it.
    workbook.content = xlsx_with(EDITED)
    rep_edited = workbook.etag
    item = {"drive-id": workbook.drive_id, "driveItem-id": workbook.item_id, "$select": "eTag"}
    fake_openai.reply(ToolCall("RunMicrosoftMethod", close_dates(workbook, read_before), "stale"))
    fake_openai.reply(
        ToolCall("RunMicrosoftMethod", {"method": "drives.GetItems", "parameters": item}, "read")
    )
    fake_openai.reply(ToolCall("RunMicrosoftMethod", close_dates(workbook, rep_edited), "redone"))
    fake_openai.reply("Done.")

    rpc.submit(rpc.call("session.create")["session_id"], "Add close dates to the Q4 pipeline")

    assert "changed after Atlas read it" in tool_output(fake_openai, "stale")["error"]
    assert tool_output(fake_openai, "read")["response"]["eTag"] == rep_edited
    assert tool_output(fake_openai, "redone")["message"].startswith("Done:")
    assert cells(workbook.content)[1] == ["Acme", "150", "2026-11-30"]
    assert rpc.call("approval.list")["cards"] == []


@pytest.mark.parametrize("whose", ["shared", "not_made_by_atlas"])
def test_a_workbook_the_rep_shared_or_atlas_did_not_make_still_gets_a_card(
    whose: str,
    fake_openai: FakeOpenAI,
    rpc: Rpc,
    browser: TestClient,
    fake_microsoft: FakeMicrosoft,
) -> None:
    connect_microsoft(rpc, browser, fake_microsoft, REP)
    if whose == "shared":
        run_tool(fake_openai, rpc, "WriteDocument", PIPELINE)
        [workbook] = workbooks(fake_microsoft)
        workbook.shared_with = ["sam@contoso.com"]
    else:
        workbook = OneDriveFile("item-rep", "Territories.xlsx", xlsx_with(EDITED))
        fake_microsoft.drive(REP).add(workbook)
    before = workbook.content

    proposed = run_tool(
        fake_openai, rpc, "RunMicrosoftMethod", close_dates(workbook, workbook.etag)
    )

    assert "approval_id" in proposed.result, proposed.result
    [card] = rpc.call("approval.list")["cards"]
    assert card["id"] == proposed.result["approval_id"]
    assert workbook.content == before


def test_document_edit_of_the_workbook_in_a_later_chat_points_to_editing_it_in_place(
    fake_openai: FakeOpenAI, rpc: Rpc, browser: TestClient, fake_microsoft: FakeMicrosoft
) -> None:
    connect_microsoft(rpc, browser, fake_microsoft, REP)
    made = run_tool(fake_openai, rpc, "WriteDocument", PIPELINE).result
    [workbook] = workbooks(fake_microsoft)
    workbook.content = xlsx_with(EDITED)
    remade = {
        "name": "Q4 pipeline.xlsx",
        "save_to_drive": True,
        "source": {"published_id": made["file"]["id"]},
        "sheets": [{"name": "Deals", "cells": {"C1": "Close date"}}],
    }

    refused = run_tool(fake_openai, rpc, "WriteDocument", remade).result

    assert "RunMicrosoftMethod" in refused["error"]
    assert workbook.item_id in refused["error"]
    assert workbooks(fake_microsoft) == [workbook]
    assert cells(workbook.content) == [["Account", "Amount"], ["Acme", "150"]]
    assert len(rpc.call("artifact.list")["files"]) == 1


def test_a_deleted_workbook_is_never_edited_and_the_change_goes_into_a_new_one(
    fake_openai: FakeOpenAI, rpc: Rpc, browser: TestClient, fake_microsoft: FakeMicrosoft
) -> None:
    connect_microsoft(rpc, browser, fake_microsoft, REP)
    made = run_tool(fake_openai, rpc, "WriteDocument", PIPELINE).result
    [workbook] = workbooks(fake_microsoft)
    workbook.deleted = True
    published_id = made["file"]["id"]

    refused = run_tool(
        fake_openai, rpc, "RunMicrosoftMethod", close_dates(workbook, workbook.etag)
    ).result
    remade = run_tool(
        fake_openai,
        rpc,
        "WriteDocument",
        {
            "name": "Q4 pipeline.xlsx",
            "save_to_drive": True,
            "source": {"published_id": published_id},
            "sheets": [{"name": "Deals", "cells": {"C1": "Close date"}}],
        },
    ).result

    assert "WriteDocument" in refused["error"] and published_id in refused["error"]
    assert "original is gone" in remade["drive_gone"]
    deleted, new = workbooks(fake_microsoft)
    assert (deleted, deleted.deleted, new.deleted) == (workbook, True, False)
    assert cells(new.content)[0] == ["Account", "Amount", "Close date"]
    assert remade["drive_file"]["file_id"] == f"{new.drive_id}/{new.item_id}"
