"""Google Docs, Sheets and Slides through any product."""

import json
import re
from typing import Any

import pytest
from fastapi.testclient import TestClient

from atlas.integrations import google_catalogue
from tests.api.google_accounts import connect_google
from tests.api.rpc import Rpc
from tests.fakes.fake_google import FakeGoogle
from tests.fakes.fake_openai import FakeOpenAI, ToolCall, conversation
from tests.fakes.google_data import GOOGLE_DOC, GOOGLE_SLIDES, DriveFile

type Json = dict[str, Any]

REP = "rowan@example.com"  # allow-word: rep
DOC = "doc-1"
DOCS = "docs.googleapis.com"
EDIT = f"/v1/documents/{DOC}:batchUpdate"
GUARDED_EDIT: Json = {
    "requests": [{"insertText": {"location": {"index": 1}, "text": "Pricing\n"}}],
    "writeControl": {"requiredRevisionId": "rev-1"},
}


@pytest.fixture(autouse=True)
def connected(rpc: Rpc, browser: TestClient, fake_google: FakeGoogle) -> str:
    return connect_google(rpc, browser, fake_google, REP)


def run_calls(
    fake_openai: FakeOpenAI, rpc: Rpc, *calls: ToolCall
) -> tuple[dict[str, Json], list[Json]]:
    for call in calls:
        fake_openai.reply(call)
    fake_openai.reply("Done.")
    session_id = rpc.call("session.create")["session_id"]
    events = rpc.submit(session_id, "Work on my doc")
    outputs = {
        item["call_id"]: json.loads(item["output"])
        for item in conversation(fake_openai.requests[-1])
        if item["type"] == "function_call_output"
    }
    from tests.api.action_decisions import commit, result

    for call_id, output in outputs.items():
        if "approval_id" in output:
            card_event = next(
                e
                for e in events
                if e["type"] == "approval.request"
                and e["payload"]["card"]["id"] == output["approval_id"]
            )
            outputs[call_id] = result(commit(fake_openai, rpc, [card_event]))
    return outputs, events


def call(call_id: str, method: str, parameters: Json, body: Json | None = None) -> ToolCall:
    arguments: Json = {"method": method, "parameters": parameters, "summary": "Edit the plan"}
    if body is not None:
        arguments["body"] = body
    return ToolCall("RunGoogleMethod", arguments, call_id=call_id)


def make_doc(call_id: str = "call-1") -> ToolCall:
    return call(call_id, "docs.documents.create", {}, {"title": "Plan"})


def edit_doc(call_id: str = "call-2", body: Json = GUARDED_EDIT) -> ToolCall:
    return call(call_id, "docs.documents.batchUpdate", {"documentId": DOC}, body)


def cards(events: list[Json]) -> list[Json]:
    return [e["payload"]["card"] for e in events if e["type"] == "approval.request"]


def approve(rpc: Rpc, card: Json) -> Json:
    rpc.call("approval.decide", {"approval_id": card["id"], "decision": "approve"})
    while (event := rpc.event())["payload"].get("card", {}).get("status") in (None, "sending"):
        pass
    return event["payload"]["card"]


def test_a_big_answer_is_trimmed_to_the_fields_asked_for(
    fake_openai: FakeOpenAI, rpc: Rpc, fake_google: FakeGoogle
) -> None:
    fake_google.answer("GET", DOCS, f"/v1/documents/{DOC}", {"revisionId": "rev-1"})

    outputs, _ = run_calls(
        fake_openai,
        rpc,
        call("call-1", "docs.documents.get", {"documentId": DOC, "fields": "revisionId"}),
    )

    assert outputs["call-1"]["response"] == {"revisionId": "rev-1"}
    [read] = fake_google.calls(DOCS)
    assert read.url.params["fields"] == "revisionId"


def test_searching_for_doc_methods_brings_the_tips_for_editing_docs(
    fake_openai: FakeOpenAI, rpc: Rpc
) -> None:
    search = ToolCall("SearchGoogleMethods", {"query": "insert text in a document"}, call_id="s")

    outputs, _ = run_calls(fake_openai, rpc, search)

    assert "requiredRevisionId" in outputs["s"]["notes"]["docs"]


def test_a_new_doc_is_made_and_filled_with_no_card_while_only_the_rep_can_see_it(
    fake_openai: FakeOpenAI, rpc: Rpc, fake_google: FakeGoogle
) -> None:
    fake_google.answer("POST", DOCS, "/v1/documents", {"documentId": DOC, "title": "Plan"})
    fake_google.answer("POST", DOCS, EDIT, {"documentId": DOC, "replies": [{}]})
    fake_google.drive(REP).add(DriveFile(DOC, "Plan", GOOGLE_DOC))

    outputs, events = run_calls(fake_openai, rpc, make_doc(), edit_doc())

    assert outputs["call-1"]["link"] == f"https://docs.google.com/document/d/{DOC}/edit"
    assert cards(events) == []
    made, edited = fake_google.calls(DOCS)
    assert (made.url.path, edited.url.path, edited.body) == ("/v1/documents", EDIT, GUARDED_EDIT)


def test_requested_shared_doc_edit_runs_without_an_approval_card(
    fake_openai: FakeOpenAI, rpc: Rpc, fake_google: FakeGoogle
) -> None:
    fake_google.answer("POST", DOCS, "/v1/documents", {"documentId": DOC, "title": "Plan"})
    fake_google.drive(REP).add(DriveFile(DOC, "Plan", GOOGLE_DOC, shared=True))

    _, events = run_calls(fake_openai, rpc, make_doc(), edit_doc())

    assert cards(events) == []
    assert [c.url.path for c in fake_google.calls(DOCS)] == ["/v1/documents", EDIT]


def test_an_existing_private_doc_is_edited_without_an_approval_card(
    fake_openai: FakeOpenAI, rpc: Rpc, fake_google: FakeGoogle
) -> None:
    fake_google.drive(REP).add(DriveFile(DOC, "Plan", GOOGLE_DOC))

    _, events = run_calls(fake_openai, rpc, edit_doc("call-1"))

    assert cards(events) == []
    [edited] = fake_google.calls(DOCS)
    assert edited.body == GUARDED_EDIT


def test_a_requested_edit_of_the_users_own_doc_drive_hides_runs_as_any_requested_edit(
    fake_openai: FakeOpenAI, rpc: Rpc, fake_google: FakeGoogle
) -> None:
    hidden = DriveFile(DOC, "Plan", GOOGLE_DOC, given_to_atlas=False)
    fake_google.drive(REP).add(hidden)  # allow-word: rep

    _, events = run_calls(fake_openai, rpc, edit_doc("call-1"))

    assert cards(events) == []
    assert [c.url.path for c in fake_google.calls(DOCS)] == [EDIT]
    assert [c.url.path for c in fake_google.calls("www.googleapis.com")] == []


def test_a_completed_document_edit_cannot_repeat_with_a_new_call_id(
    fake_openai: FakeOpenAI, rpc: Rpc, fake_google: FakeGoogle
) -> None:
    fake_google.drive(REP).add(DriveFile(DOC, "Plan", GOOGLE_DOC, shared=True))
    fake_google.answer("POST", DOCS, EDIT, {"documentId": DOC, "replies": [{}]})
    outputs, events = run_calls(fake_openai, rpc, edit_doc("first"), edit_doc("again"))

    assert cards(events) == []
    assert len(fake_google.calls(DOCS)) == 1
    assert outputs["first"]["status"] == "sent"
    assert "already has a sent card" in outputs["again"]["next"]
    [edited] = fake_google.calls(DOCS)
    assert edited.body == GUARDED_EDIT


def test_requested_file_creation_in_a_folder_runs_without_a_card(
    fake_openai: FakeOpenAI, rpc: Rpc, fake_google: FakeGoogle
) -> None:
    in_a_folder = {"name": "Notes", "mimeType": GOOGLE_DOC, "parents": ["team-folder"]}

    _, events = run_calls(fake_openai, rpc, call("call-1", "drive.files.create", {}, in_a_folder))

    assert cards(events) == []
    [made] = fake_google.calls("www.googleapis.com")
    assert made.body == in_a_folder


def test_an_edit_by_position_without_the_revision_it_read_is_refused(
    fake_openai: FakeOpenAI, rpc: Rpc, fake_google: FakeGoogle
) -> None:
    unguarded = {"requests": GUARDED_EDIT["requests"]}
    replace_only = {"requests": [{"replaceAllText": {"containsText": {"text": "Q3"}}}]}

    outputs, events = run_calls(
        fake_openai, rpc, edit_doc("call-1", unguarded), edit_doc("call-2", replace_only)
    )

    assert "requiredRevisionId" in outputs["call-1"]["error"]
    assert cards(events) == []
    [edited] = fake_google.calls(DOCS)
    assert edited.body == replace_only


def test_a_doc_whose_revision_changed_is_not_overwritten(
    fake_openai: FakeOpenAI, rpc: Rpc, fake_google: FakeGoogle
) -> None:
    stale = {"error": {"code": 400, "message": "The required revision ID 'rev-1' doesn't match."}}
    fake_google.answer("POST", DOCS, EDIT, stale, status=400)
    outputs, events = run_calls(fake_openai, rpc, edit_doc("call-1"))
    assert cards(events) == []
    assert outputs["call-1"]["error"] == (
        "The file changed after Atlas read it, so nothing was changed. Ask Atlas to read it again"
        " and redo the edit."
    )


def test_requested_file_creation_returns_the_provider_receipt(
    fake_openai: FakeOpenAI, rpc: Rpc, fake_google: FakeGoogle
) -> None:
    body = {"name": "Notes", "mimeType": GOOGLE_DOC, "parents": ["team-folder"]}
    fake_google.answer("POST", "www.googleapis.com", "/drive/v3/files", {"id": "file-9"})
    outputs, events = run_calls(fake_openai, rpc, call("call-1", "drive.files.create", {}, body))
    assert outputs["call-1"]["response"]["id"] == "file-9"
    assert cards(events) == []
    [made] = fake_google.calls("www.googleapis.com")
    assert made.body == body


SHEET = "sheet-1"
SHEETS = "sheets.googleapis.com"
SHEETS_EDIT = f"/v4/spreadsheets/{SHEET}:batchUpdate"


def edit_sheet(body: Json) -> ToolCall:
    return call("call-1", "sheets.spreadsheets.batchUpdate", {"spreadsheetId": SHEET}, body)


def run_on_always_allow(
    fake_openai: FakeOpenAI, rpc: Rpc, connection_id: str, tool_call: ToolCall
) -> list[Json]:
    rpc.call(
        "permission_levels.set",
        {"connection_id": connection_id, "action": "google_api_call", "level": "always_allow"},
    )
    fake_openai.reply(tool_call)
    fake_openai.reply("Done.")
    session_id = rpc.call("session.create")["session_id"]
    return rpc.submit(session_id, "Work on my sheet")


@pytest.mark.parametrize(
    "deletes",
    [
        {"deleteSheet": {"sheetId": 0}},
        {"deleteDimension": {"range": {"sheetId": 0, "dimension": "ROWS", "endIndex": 9}}},
        {"deleteRange": {"range": {"sheetId": 0}, "shiftDimension": "ROWS"}},
        {"deleteNamedRange": {"namedRangeId": "n1"}},
    ],
)
def test_deleting_from_a_sheet_keeps_its_card_on_always_allow(
    fake_openai: FakeOpenAI, rpc: Rpc, fake_google: FakeGoogle, connected: str, deletes: Json
) -> None:
    body = {"requests": [{"repeatCell": {"fields": "userEnteredFormat"}}, deletes]}

    events = run_on_always_allow(fake_openai, rpc, connected, edit_sheet(body))

    assert [card["status"] for card in cards(events)] == ["pending"]
    assert fake_google.calls(SHEETS) == []


def test_editing_cells_in_a_sheet_still_runs_with_no_card_on_always_allow(
    fake_openai: FakeOpenAI, rpc: Rpc, fake_google: FakeGoogle, connected: str
) -> None:
    body = {"requests": [{"repeatCell": {"fields": "userEnteredFormat.textFormat.bold"}}]}
    fake_google.answer("POST", SHEETS, SHEETS_EDIT, {"spreadsheetId": SHEET, "replies": [{}]})

    events = run_on_always_allow(fake_openai, rpc, connected, edit_sheet(body))

    assert cards(events) == []
    [edited] = fake_google.calls(SHEETS)
    assert (edited.url.path, edited.body) == (SHEETS_EDIT, body)


USER = "rowan@example.com"


def test_catalogue_notes_fields_examples_use_dots_not_slashes_and_succeed_against_editors(
    fake_openai: FakeOpenAI, rpc: Rpc, fake_google: FakeGoogle
) -> None:
    doc = DriveFile(DOC, "Team plan Q1", GOOGLE_DOC, given_to_atlas=False, text="Q1 goals")
    deck = DriveFile("deck-1", "Kickoff", GOOGLE_SLIDES, given_to_atlas=False, text="Kickoff")
    fake_google.drive(USER).add(doc)
    fake_google.drive(USER).add(deck)

    doc_fields = re.findall(r"'([^']*revisionId[^']*)'", google_catalogue.NOTES["docs"])
    slide_fields = re.findall(r"'([^']*revisionId[^']*)'", google_catalogue.NOTES["slides"])
    assert doc_fields and slide_fields
    assert all("/" not in f for f in [*doc_fields, *slide_fields])

    outputs, _ = run_calls(
        fake_openai,
        rpc,
        call("doc-get", "docs.documents.get", {"documentId": DOC, "fields": doc_fields[0]}),
        call(
            "slide-get",
            "slides.presentations.get",
            {"presentationId": "deck-1", "fields": slide_fields[0]},
        ),
    )

    assert "error" not in outputs["doc-get"], outputs["doc-get"]
    assert "error" not in outputs["slide-get"], outputs["slide-get"]


def test_a_read_400_mentioning_revision_returns_googles_error_not_file_changed(
    fake_openai: FakeOpenAI, rpc: Rpc, fake_google: FakeGoogle
) -> None:
    fake_google.drive(USER).add(DriveFile(DOC, "Team plan Q1", GOOGLE_DOC, given_to_atlas=False))
    bad_fields = "revisionId,body.content(startIndex,endIndex,paragraph/elements(textRun/content))"

    outputs, _ = run_calls(
        fake_openai,
        rpc,
        call("call-1", "docs.documents.get", {"documentId": DOC, "fields": bad_fields}),
    )

    error = outputs["call-1"]["error"]
    assert "Invalid field selection" in error
    assert "The file changed after Atlas read it" not in error


def test_an_unguarded_write_400_mentioning_revision_is_not_rewritten_as_file_changed(
    fake_openai: FakeOpenAI, rpc: Rpc, fake_google: FakeGoogle
) -> None:
    fake_google.answer(
        "POST",
        DOCS,
        EDIT,
        {"error": {"code": 400, "message": "Invalid revision parameter in replaceAllText."}},
        status=400,
    )
    replace_only = {"requests": [{"replaceAllText": {"containsText": {"text": "Q1"}}}]}

    outputs, _ = run_calls(fake_openai, rpc, edit_doc("call-1", replace_only))

    error = outputs["call-1"]["error"]
    assert "Invalid revision parameter" in error
    assert "The file changed after Atlas read it" not in error


def test_reading_a_drive_hidden_google_doc_succeeds_without_leaking_connection_problems(
    fake_openai: FakeOpenAI, rpc: Rpc, fake_google: FakeGoogle
) -> None:
    fake_google.drive(USER).add(
        DriveFile(DOC, "Team plan Q1", GOOGLE_DOC, given_to_atlas=False, text="Q1 priorities")
    )
    bridge_read = ToolCall(
        "CallDynamicTool",
        {
            "namespace": "apps",
            "toolName": "ReadConnectedFile",
            "arguments": {
                "account": USER,
                "file_id": f"https://docs.google.com/document/d/{DOC}/edit?tab=t.0",
            },
        },
        call_id="read-1",
    )

    outputs, _ = run_calls(fake_openai, rpc, bridge_read)

    assert outputs["read-1"]["name"] == "Team plan Q1"
    assert "Q1 priorities" in outputs["read-1"]["text"]
    assert "connection_problems" not in outputs["read-1"]


def test_editing_a_drive_hidden_google_doc_does_not_leak_not_found_connection_problems(
    fake_openai: FakeOpenAI, rpc: Rpc, fake_google: FakeGoogle
) -> None:
    fake_google.drive(USER).add(DriveFile(DOC, "Team plan Q1", GOOGLE_DOC, given_to_atlas=False))
    bridge_edit = ToolCall(
        "CallDynamicTool",
        {
            "namespace": "google",
            "toolName": "RunGoogleMethod",
            "arguments": {
                "method": "docs.documents.batchUpdate",
                "parameters": {"documentId": DOC},
                "body": GUARDED_EDIT,
                "summary": "Add Next Steps to Team plan Q1",
            },
        },
        call_id="edit-1",
    )

    outputs, _ = run_calls(fake_openai, rpc, bridge_edit)

    assert "error" not in outputs["edit-1"], outputs["edit-1"]
    assert "connection_problems" not in outputs["edit-1"]


def test_reading_a_missing_google_doc_still_reports_connection_problems(
    fake_openai: FakeOpenAI, rpc: Rpc
) -> None:
    bridge_read = ToolCall(
        "CallDynamicTool",
        {
            "namespace": "apps",
            "toolName": "ReadConnectedFile",
            "arguments": {
                "account": USER,
                "file_id": "https://docs.google.com/document/d/missing-doc/edit",
            },
        },
        call_id="read-missing",
    )

    outputs, _ = run_calls(fake_openai, rpc, bridge_read)

    assert "error" in outputs["read-missing"]
    assert outputs["read-missing"]["connection_problems"][0]["category"] == "not_found"
