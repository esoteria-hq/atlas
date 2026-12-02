"""Follow-up changes to a Word or PowerPoint Drive file Atlas made in OneDrive: Graph can't edit
them piecemeal, so `WriteDocument` starts from the file as it is now, with the user's own edits,
and replaces the same item's content only while its eTag is the one Atlas read; a clash with the
user's own edit replaces nothing and Atlas reads it again; a file the user shared, or one Atlas
didn't make, is never replaced without the user's review
(.scratch/drive-files/issues/11-follow-ups-to-word-and-powerpoint-in-onedrive.md)."""

from typing import Any

import pytest
from fastapi.testclient import TestClient

from tests.api.drive_word_follow_up_cases import (
    PITCH,
    PROPOSAL,
    USER,
    Json,
    office_files,
    paragraphs,
    slide_titles,
    user_saves_once,
)
from tests.api.google_accounts import connect_microsoft
from tests.api.rpc import Rpc
from tests.api.tool_runs import run_tool, tool_output
from tests.fakes.documents import docx_with, pptx_with
from tests.fakes.fake_microsoft import FakeMicrosoft, OneDriveFile
from tests.fakes.fake_openai import FakeOpenAI, ToolCall

pytestmark = pytest.mark.usefixtures("pages_look_fine")


@pytest.mark.parametrize(
    ("made", "rep_edited", "change", "read", "expected"),
    [
        (
            PROPOSAL,
            docx_with("Hi Priya", "User's note"),
            {"blocks": [{"text": "Pricing is attached."}]},
            paragraphs,
            ["Hi Priya", "User's note", "Pricing is attached."],
        ),
        (
            PITCH,
            pptx_with("Why Acme", "User's slide"),
            {"slides": [{"title": "Pricing"}]},
            slide_titles,
            ["Why Acme", "User's slide", "Pricing"],
        ),
    ],
    ids=["document", "deck"],
)
def test_a_follow_up_replaces_the_same_onedrive_file_starting_from_the_rep_s_version(
    made: Json,
    rep_edited: bytes,
    change: Json,
    read: Any,
    expected: list[str],
    fake_openai: FakeOpenAI,
    rpc: Rpc,
    browser: TestClient,
    fake_microsoft: FakeMicrosoft,
) -> None:
    connect_microsoft(rpc, browser, fake_microsoft, USER)
    first = run_tool(fake_openai, rpc, "WriteDocument", made).result
    [placed] = office_files(fake_microsoft)
    item_id, link = placed.item_id, placed.web_url
    assert "WriteDocument" in first["drive_message"]
    placed.content = rep_edited

    edited = run_tool(
        fake_openai,
        rpc,
        "WriteDocument",
        {"name": made["name"], "source": {"published_id": first["file"]["id"]}, **change},
    ).result

    assert "file" in edited, edited
    assert office_files(fake_microsoft) == [placed]
    assert (placed.item_id, placed.web_url) == (item_id, link)
    assert read(placed.content) == expected
    assert placed.versions == [rep_edited]
    assert edited["drive_file"] == first["drive_file"]
    published = rpc.call("artifact.get", {"id": edited["file"]["id"]})["file"]
    assert published["drive_file"]["link"] == link
    assert rpc.call("approval.list")["cards"] == []


def test_the_rep_s_edit_while_atlas_edits_stops_the_replacement_and_atlas_reads_it_again(
    monkeypatch: pytest.MonkeyPatch,
    fake_openai: FakeOpenAI,
    rpc: Rpc,
    browser: TestClient,
    fake_microsoft: FakeMicrosoft,
) -> None:
    connect_microsoft(rpc, browser, fake_microsoft, USER)
    first = run_tool(fake_openai, rpc, "WriteDocument", PROPOSAL).result
    [placed] = office_files(fake_microsoft)
    placed.content = docx_with("Hi Priya")
    rep_editing = user_saves_once(monkeypatch, placed, docx_with("Hi Priya", "User's note"))
    edit = {
        "name": PROPOSAL["name"],
        "source": {"published_id": first["file"]["id"]},
        "blocks": [{"text": "Pricing is attached."}],
    }
    fake_openai.reply(ToolCall("WriteDocument", edit, call_id="clashed"))
    fake_openai.reply(ToolCall("WriteDocument", edit, call_id="redone"))
    fake_openai.reply("Done.")

    rpc.submit(rpc.call("session.create")["session_id"], "Add the pricing line to the proposal")

    assert "nothing was replaced" in tool_output(fake_openai, "clashed")["error"]
    assert "file" in tool_output(fake_openai, "redone")
    assert placed.versions == [rep_editing]
    assert paragraphs(placed.content) == ["Hi Priya", "User's note", "Pricing is attached."]
    assert len(rpc.call("artifact.list")["files"]) == 2


def test_a_file_the_rep_shared_is_never_replaced(
    fake_openai: FakeOpenAI, rpc: Rpc, browser: TestClient, fake_microsoft: FakeMicrosoft
) -> None:
    connect_microsoft(rpc, browser, fake_microsoft, USER)
    first = run_tool(fake_openai, rpc, "WriteDocument", PROPOSAL).result
    [placed] = office_files(fake_microsoft)
    placed.shared_with = ["sam@contoso.com"]
    before = placed.content

    refused = run_tool(
        fake_openai,
        rpc,
        "WriteDocument",
        {**PROPOSAL, "source": {"published_id": first["file"]["id"]}},
    ).result

    assert "shared" in refused["error"]
    assert (placed.content, placed.versions) == (before, [])
    assert len(rpc.call("artifact.list")["files"]) == 1


def test_a_file_atlas_did_not_make_is_replaced_only_on_the_rep_s_card_and_edits_become_new_files(
    fake_openai: FakeOpenAI, rpc: Rpc, browser: TestClient, fake_microsoft: FakeMicrosoft
) -> None:
    connect_microsoft(rpc, browser, fake_microsoft, USER)
    plan = docx_with("User's plan")
    theirs = OneDriveFile("item-user", "Territory plan.docx", plan)
    fake_microsoft.drive(USER).add(theirs)
    replace = {
        "method": "drives.UpdateItemsContent",
        "parameters": {"drive-id": theirs.drive_id, "driveItem-id": theirs.item_id},
        "summary": "Replace the territory plan",
    }

    proposed = run_tool(fake_openai, rpc, "RunMicrosoftMethod", replace).result
    copied = run_tool(
        fake_openai,
        rpc,
        "WriteDocument",
        {
            "name": "Territory plan.docx",
            "save_to_drive": True,
            "source": {"file_id": f"{theirs.drive_id}/{theirs.item_id}", "account": USER},
            "blocks": [{"text": "West added."}],
        },
    ).result

    assert "approval_id" in proposed, proposed
    assert (theirs.content, theirs.versions) == (plan, [])
    [new] = [f for f in office_files(fake_microsoft) if f is not theirs]
    assert paragraphs(new.content) == ["User's plan", "West added."]
    assert copied["drive_file"]["file_id"] == f"{new.drive_id}/{new.item_id}"
