"""Follow-up changes to a Google Drive file Atlas made: in a later chat the same Sheet, Doc or
Slides file is found and edited through the Google editing, keeping what the rep typed into it, with
no card; Docs and Slides edits carry the revision they were worked out from, so a clash with the
rep's own edit is read again and redone; a moved file is edited where it is; a trashed one is never
restored, and the change goes into a new Drive file made from the last version Atlas has
(.scratch/drive-files/issues/09-follow-ups-edit-the-same-google-file.md)."""

import json
from typing import Any

import pytest
from fastapi.testclient import TestClient

from atlas.integrations.api_call import CHANGED_SINCE_READ
from tests.api.google_accounts import connect_google
from tests.api.rpc import Rpc
from tests.api.tool_runs import run_tool, tool_output
from tests.fakes.fake_google import FakeGoogle
from tests.fakes.fake_openai import FakeOpenAI, Matcher, ToolCall, conversation
from tests.fakes.google_data import FOLDER, GOOGLE_DOC, GOOGLE_SHEET, GOOGLE_SLIDES, DriveFile
from tests.fakes.side_calls import is_side_call

# Made files are looked at before they may go to the drive.
pytestmark = pytest.mark.usefixtures("pages_look_fine")

type Json = dict[str, Any]

REP = "rep@example.com"
PIPELINE: Json = {
    "name": "Q4 pipeline.xlsx",
    "save_to_drive": True,
    "google_format": True,
    "sheets": [{"name": "Deals", "rows": [["Account", "Amount"], ["Acme", 120]]}],
}
CLOSE_DATES: Json = {"values": [["Close date"], ["2026-11-30"]]}


def placed_as(fake_google: FakeGoogle, google_type: str) -> list[DriveFile]:
    return [f for f in fake_google.drive(REP).files if f.mime_type == google_type]


def close_dates(file_id: str) -> Json:
    """The model's call adding a close-date column to the Sheet `file_id`."""
    return {
        "method": "sheets.spreadsheets.values.update",
        "parameters": {"spreadsheetId": file_id, "range": "Deals!C1:C2", "valueInputOption": "RAW"},
        "body": CLOSE_DATES,
        "summary": "Add a close-date column",
    }


def test_a_follow_up_in_a_later_chat_edits_the_same_sheet_keeping_what_the_rep_typed(
    fake_openai: FakeOpenAI, rpc: Rpc, browser: TestClient, fake_google: FakeGoogle
) -> None:
    connect_google(rpc, browser, fake_google, REP)
    made = run_tool(fake_openai, rpc, "WriteDocument", PIPELINE).result
    [sheet] = placed_as(fake_google, GOOGLE_SHEET)
    assert made["drive_file"]["file_id"] == sheet.file_id
    assert "RunGoogleMethod" in made["drive_message"]
    # The rep typed a new amount into the Sheet in their browser.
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
    connect_google(rpc, browser, fake_google, REP)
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


def test_a_trashed_sheet_is_left_in_the_trash_and_the_change_goes_into_a_new_sheet(
    fake_openai: FakeOpenAI, rpc: Rpc, browser: TestClient, fake_google: FakeGoogle
) -> None:
    connect_google(rpc, browser, fake_google, REP)
    made = run_tool(fake_openai, rpc, "WriteDocument", PIPELINE).result
    [sheet] = placed_as(fake_google, GOOGLE_SHEET)
    sheet.trashed = True
    published_id = made["file"]["id"]

    refused = run_tool(fake_openai, rpc, "RunGoogleMethod", close_dates(sheet.file_id)).result
    remade = run_tool(
        fake_openai,
        rpc,
        "WriteDocument",
        {
            "name": "Q4 pipeline.xlsx",
            "save_to_drive": True,
            "google_format": True,
            "source": {"published_id": published_id},
            "sheets": [{"name": "Deals", "cells": {"C1": "Close date", "C2": "2026-11-30"}}],
        },
    ).result

    assert "WriteDocument" in refused["error"] and published_id in refused["error"]
    assert "original is gone" in remade["drive_gone"]
    trashed, new = placed_as(fake_google, GOOGLE_SHEET)
    assert (trashed, trashed.trashed) == (sheet, True)
    assert trashed.sheets == {"Deals": [["Account", "Amount"], ["Acme", "120"]]}
    assert (new.trashed, new.parents) == (False, sheet.parents)
    assert new.sheets == {
        "Deals": [["Account", "Amount", "Close date"], ["Acme", "120", "2026-11-30"]]
    }
    assert remade["drive_file"]["file_id"] == new.file_id
    published = rpc.call("artifact.get", {"id": remade["file"]["id"]})["file"]
    assert published["drive_file"]["link"] == new.link


def test_a_new_version_within_the_same_work_never_goes_into_a_sheet_the_rep_trashed(
    fake_openai: FakeOpenAI, rpc: Rpc, browser: TestClient, fake_google: FakeGoogle
) -> None:
    connect_google(rpc, browser, fake_google, REP)
    fake_openai.reply(ToolCall("WriteDocument", PIPELINE, call_id="made"))
    fake_openai.reply(
        ToolCall(
            "WriteDocument",
            {**PIPELINE, "sheets": [{"name": "Deals", "rows": [["Account", "Amount"]]}]},
            call_id="remade",
        ),
        when=trashing_the_sheet_once(fake_google, "made"),
    )
    fake_openai.reply("Done.")

    rpc.submit(rpc.call("session.create")["session_id"], "Make the Q4 pipeline sheet, then redo it")

    trashed, new = placed_as(fake_google, GOOGLE_SHEET)
    assert trashed.sheets == {"Deals": [["Account", "Amount"], ["Acme", "120"]]}
    assert (new.trashed, new.sheets) == (False, {"Deals": [["Account", "Amount"]]})
    assert tool_output(fake_openai, "remade")["drive_file"]["file_id"] == new.file_id


def trashing_the_sheet_once(fake_google: FakeGoogle, call_id: str) -> Matcher:
    """Matches the run's request after the call `call_id` answered, the rep having trashed the
    Sheet it made in the meantime."""

    def answered(body: Json) -> bool:
        if is_side_call(body) or not any(
            item.get("call_id") == call_id and item["type"] == "function_call_output"
            for item in conversation(body)
        ):
            return False
        for sheet in placed_as(fake_google, GOOGLE_SHEET):
            sheet.trashed = True
        return True

    return answered


DOC_EDIT: Json = {"insertText": {"location": {"index": 1}, "text": "Pricing\n"}}


@pytest.mark.parametrize(
    ("made", "google_type", "app", "edit"),
    [
        (
            {
                "name": "Acme proposal.docx",
                "save_to_drive": True,
                "google_format": True,
                "title": "Acme",
                "blocks": [{"text": "Hi"}],
            },
            GOOGLE_DOC,
            "docs.documents",
            DOC_EDIT,
        ),
        (
            {
                "name": "Acme pitch.pptx",
                "save_to_drive": True,
                "google_format": True,
                "slides": [{"title": "Why Acme"}],
            },
            GOOGLE_SLIDES,
            "slides.presentations",
            {"createSlide": {}},
        ),
    ],
    ids=["doc", "slides"],
)
def test_a_doc_or_slides_follow_up_redoes_its_edit_after_the_rep_s_own(
    made: Json,
    google_type: str,
    app: str,
    edit: Json,
    fake_openai: FakeOpenAI,
    rpc: Rpc,
    browser: TestClient,
    fake_google: FakeGoogle,
) -> None:
    connect_google(rpc, browser, fake_google, REP)
    run_tool(fake_openai, rpc, "WriteDocument", made)
    [file] = placed_as(fake_google, google_type)
    words, slides = file.text, file.slides
    # The rep edited it in their browser after Atlas last read it, at rev-1.
    file.text += "\nRep's note"
    file.slides += 1
    file.revision += 1
    named = {"documentId" if google_type == GOOGLE_DOC else "presentationId": file.file_id}

    def edited(call_id: str, revision: str) -> ToolCall:
        body = {"requests": [edit], "writeControl": {"requiredRevisionId": revision}}
        arguments = {
            "method": f"{app}.batchUpdate",
            "parameters": named,
            "body": body,
            "summary": "Add the pricing",
        }
        return ToolCall("RunGoogleMethod", arguments, call_id=call_id)

    read = {"method": f"{app}.get", "parameters": {**named, "fields": "revisionId"}}
    fake_openai.reply(edited("stale", "rev-1"))
    fake_openai.reply(ToolCall("RunGoogleMethod", read, call_id="read"))
    fake_openai.reply(edited("redone", "rev-2"))
    fake_openai.reply("Done.")

    rpc.submit(rpc.call("session.create")["session_id"], "Add the pricing to it")

    assert tool_output(fake_openai, "stale")["error"] == CHANGED_SINCE_READ
    assert tool_output(fake_openai, "read")["response"]["revisionId"] == "rev-2"
    assert tool_output(fake_openai, "redone")["message"].startswith("Done:")
    assert placed_as(fake_google, google_type) == [file]
    if google_type == GOOGLE_DOC:
        assert file.text == f"Pricing\n{words}\nRep's note"
    else:
        assert file.slides == slides + 2
    assert rpc.call("approval.list")["cards"] == []


def test_a_sheet_the_rep_moved_is_edited_in_its_new_folder(
    fake_openai: FakeOpenAI, rpc: Rpc, browser: TestClient, fake_google: FakeGoogle
) -> None:
    connect_google(rpc, browser, fake_google, REP)
    made = run_tool(fake_openai, rpc, "WriteDocument", PIPELINE).result
    [sheet] = placed_as(fake_google, GOOGLE_SHEET)
    fake_google.drive(REP).add(DriveFile("drive-deals", "Deals 2026", FOLDER))
    sheet.parents = ["drive-deals"]

    edited = run_tool(
        fake_openai, rpc, "RunGoogleMethod", close_dates(made["drive_file"]["file_id"])
    ).result

    assert edited["message"].startswith("Done:"), edited
    assert (placed_as(fake_google, GOOGLE_SHEET), sheet.parents) == ([sheet], ["drive-deals"])
    assert sheet.sheets["Deals"][0] == ["Account", "Amount", "Close date"]


def test_a_later_chat_s_search_names_a_sheet_the_rep_trashed_and_atlas_s_last_version_of_it(
    fake_openai: FakeOpenAI, rpc: Rpc, browser: TestClient, fake_google: FakeGoogle
) -> None:
    connect_google(rpc, browser, fake_google, REP)
    made = run_tool(fake_openai, rpc, "WriteDocument", PIPELINE).result
    [sheet] = placed_as(fake_google, GOOGLE_SHEET)
    sheet.trashed = True

    found = run_tool(fake_openai, rpc, "SearchConnectedFiles", {"name": "pipeline"}).result

    assert found["files"] == []
    assert found["removed"] == [
        {
            "account": REP,
            "name": "Q4 pipeline",
            "app": "Google Sheets",
            "published_id": made["file"]["id"],
        }
    ]
    assert "WriteDocument" in found["message"]
    assert sheet.trashed


def test_a_new_version_document_edit_makes_in_the_same_work_looks_for_the_doc_once(
    fake_openai: FakeOpenAI, rpc: Rpc, browser: TestClient, fake_google: FakeGoogle
) -> None:
    connect_google(rpc, browser, fake_google, REP)
    proposal = {
        "name": "Acme proposal.docx",
        "save_to_drive": True,
        "google_format": True,
        "title": "Acme",
        "blocks": [{"text": "Hi"}],
    }
    fake_openai.reply(ToolCall("WriteDocument", proposal, call_id="made"))
    fake_openai.reply(
        ToolCall(
            "WriteDocument",
            lambda body: {
                **proposal,
                "source": {"published_id": output_of(body, "made")["file"]["id"]},
                "blocks": [{"text": "Pricing is attached."}],
            },
            call_id="remade",
        )
    )
    fake_openai.reply("Done.")

    rpc.submit(rpc.call("session.create")["session_id"], "Make the proposal, then add pricing")

    # Google Drive can't refuse a save once the file changed, so the new version is a Doc beside.
    doc, beside = placed_as(fake_google, GOOGLE_DOC)
    assert "Pricing is attached." in beside.text
    lookups = [
        r
        for r in fake_google.requests
        if r.method == "GET"
        and r.url.path == f"/drive/v3/files/{doc.file_id}"
        and r.url.params.get("fields") == "id,mimeType,trashed"
    ]
    assert len(lookups) == 1


def output_of(body: Json, call_id: str) -> Json:
    """What the call `call_id` gave back, as the request `body` carries it."""
    return json.loads(
        next(
            item["output"]
            for item in conversation(body)
            if item.get("call_id") == call_id and item["type"] == "function_call_output"
        )
    )


def lookups_of(fake_google: FakeGoogle, since: int, sheets: list[DriveFile]) -> list[object]:
    """Each time Atlas looked for one of `sheets` in the drive after the first `since` requests."""
    paths = {f"/drive/v3/files/{sheet.file_id}" for sheet in sheets}
    return [r for r in fake_google.requests[since:] if r.method == "GET" and r.url.path in paths]


def test_a_search_that_failed_looks_for_none_of_atlas_s_files(
    fake_openai: FakeOpenAI, rpc: Rpc, browser: TestClient, fake_google: FakeGoogle
) -> None:
    connect_google(rpc, browser, fake_google, REP)
    run_tool(fake_openai, rpc, "WriteDocument", PIPELINE)
    refused = {"error": {"code": 400, "message": "Invalid query", "errors": [{"reason": "x"}]}}
    fake_google.answer("GET", "www.googleapis.com", "/drive/v3/files", refused, status=400)
    since = len(fake_google.requests)

    found = run_tool(fake_openai, rpc, "SearchConnectedFiles", {"name": "pipeline"}).result

    assert found["problems"]
    assert "removed" not in found
    assert lookups_of(fake_google, since, placed_as(fake_google, GOOGLE_SHEET)) == []


def test_a_search_that_filled_its_page_looks_for_none_of_atlas_s_files(
    fake_openai: FakeOpenAI, rpc: Rpc, browser: TestClient, fake_google: FakeGoogle
) -> None:
    connect_google(rpc, browser, fake_google, REP)
    run_tool(fake_openai, rpc, "WriteDocument", PIPELINE)
    run_tool(fake_openai, rpc, "WriteDocument", {**PIPELINE, "name": "Pipeline West.xlsx"})
    since = len(fake_google.requests)

    found = run_tool(
        fake_openai, rpc, "SearchConnectedFiles", {"name": "pipeline", "max_results": 1}
    ).result

    assert len(found["files"]) == 1
    assert "removed" not in found
    assert lookups_of(fake_google, since, placed_as(fake_google, GOOGLE_SHEET)) == []
