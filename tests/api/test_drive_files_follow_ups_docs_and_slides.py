"""Doc and Slides follow-ups account for newer edits and find the previous version once."""

import json

import pytest
from fastapi.testclient import TestClient

from atlas.integrations.api_call import CHANGED_SINCE_READ
from tests.api.drive_follow_up_cases import USER, Json, placed_as
from tests.api.google_accounts import connect_google
from tests.api.rpc import Rpc
from tests.api.tool_runs import run_tool, tool_output
from tests.fakes.fake_google import FakeGoogle
from tests.fakes.fake_openai import FakeOpenAI, ToolCall, conversation
from tests.fakes.google_data import GOOGLE_DOC, GOOGLE_SLIDES

pytestmark = pytest.mark.usefixtures("pages_look_fine")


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
    connect_google(rpc, browser, fake_google, USER)
    run_tool(fake_openai, rpc, "WriteDocument", made)
    [file] = placed_as(fake_google, google_type)
    words, slides = file.text, file.slides
    # The user edited it in their browser after Atlas last read it, at rev-1.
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


def test_a_new_version_document_edit_makes_in_the_same_work_looks_for_the_doc_once(
    fake_openai: FakeOpenAI, rpc: Rpc, browser: TestClient, fake_google: FakeGoogle
) -> None:
    connect_google(rpc, browser, fake_google, USER)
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
