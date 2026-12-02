"""Files the rep sends, and removing: a cleaned-up version of a spreadsheet the rep sent is a new
Drive file, the rep's file unchanged; Remove file, deleting a chat and Forget everything remove
only what Atlas keeps, never deleting, trashing or moving anything in the rep's Drive or OneDrive.
Deleting the account is the server's (`builder._change`, `infra/server/profiles.delete`): it
removes the profile without starting its engine, so no provider hears of it
(.scratch/drive-files/issues/13-message-files-and-removing.md)."""

import base64
import hashlib
import io
from collections.abc import Callable
from typing import Any

import pytest
from fastapi.testclient import TestClient

from tests.api.google_accounts import connect_google, connect_microsoft
from tests.api.message_uploads import upload
from tests.api.rpc import Rpc
from tests.api.test_ws_message_files import send
from tests.api.tool_runs import run_tool
from tests.fakes.fake_google import FakeGoogle
from tests.fakes.fake_microsoft import FakeMicrosoft
from tests.fakes.fake_openai import FakeOpenAI, ToolCall
from tests.fakes.google_data import FOLDER, GOOGLE_SHEET

# Made files are looked at before they may go to the drive.
pytestmark = pytest.mark.usefixtures("pages_look_fine")

REP = "rep@example.com"
PIPELINE: dict[str, Any] = {
    "name": "Q4 pipeline.xlsx",
    "save_to_drive": True,
    "google_format": True,
    "sheets": [{"name": "Deals", "rows": [["Account", "Amount"], ["Acme", 120]]}],
}
XLSX = "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet"


def workbook(*rows: list[Any]) -> bytes:
    import openpyxl

    book = openpyxl.Workbook()
    sheet = book.active
    assert sheet is not None
    sheet.title = "Deals"
    for row in rows:
        sheet.append(row)
    saved = io.BytesIO()
    book.save(saved)
    return saved.getvalue()


def read_back(rpc: Rpc, session_id: str, file_id: str) -> tuple[bytes, str]:
    """A file the rep sent, as the chat reads it back whole, and its digest."""
    content, digest = b"", ""
    while True:
        chunk = rpc.call(
            "message_file.read",
            {"session_id": session_id, "file_id": file_id, "offset": len(content)},
        )
        content += base64.b64decode(chunk["data"])
        digest = chunk["digest"]
        if chunk["eof"]:
            return content, digest


def test_a_cleaned_up_spreadsheet_the_rep_sent_is_a_new_sheet_and_theirs_is_unchanged(
    fake_openai: FakeOpenAI, rpc: Rpc, browser: TestClient, fake_google: FakeGoogle
) -> None:
    connect_google(rpc, browser, fake_google, REP)
    session_id = rpc.call("session.create")["session_id"]
    sent = workbook(["account", " amount "], ["acme ", "120"])
    sent_id = upload(rpc, session_id, "pipeline.xlsx", sent, XLSX, chunk=4096)
    cleaned = {
        "name": "Pipeline (clean).xlsx",
        "save_to_drive": True,
        "google_format": True,
        "source": {"message_file_id": sent_id},
        "sheets": [{"name": "Deals", "cells": {"A1": "Account", "B1": "Amount", "A2": "Acme"}}],
    }
    fake_openai.reply(ToolCall("WriteDocument", cleaned, call_id="clean"))
    fake_openai.reply("Here's the cleaned-up sheet.")

    send(rpc, session_id, "Clean this up", [sent_id])

    files = fake_google.drive(REP).files
    [folder] = [f for f in files if f.mime_type == FOLDER]
    [sheet] = [f for f in files if f.mime_type == GOOGLE_SHEET]
    assert (sheet.name, sheet.parents) == ("Pipeline (clean)", [folder.file_id])
    assert sheet.sheets == {"Deals": [["Account", "Amount"], ["Acme", "120"]]}
    assert read_back(rpc, session_id, sent_id) == (sent, hashlib.sha256(sent).hexdigest())


def drive_changes(fake_google: FakeGoogle, fake_microsoft: FakeMicrosoft, since: int) -> list[str]:
    """Every request after the first `since` that would change a file in a drive: anything but a
    read of Drive's or OneDrive's files."""
    return [
        f"{r.method} {r.url}"
        for r in [*fake_google.requests, *fake_microsoft.requests][since:]
        if r.method != "GET" and "drive" in r.url.path.lower()
    ]


def remove_file(rpc: Rpc, made: dict[str, Any]) -> None:
    assert rpc.call("artifact.delete", {"id": made["file"]["id"]}) == {"deleted": True}


def delete_the_chat(rpc: Rpc, made: dict[str, Any]) -> None:
    file = rpc.call("artifact.get", {"id": made["file"]["id"]})["file"]
    rpc.call("session.delete", {"session_id": file["session_id"]})


def forget_everything(rpc: Rpc, made: dict[str, Any]) -> None:
    assert rpc.call("rep.export")["sessions"]
    rpc.call("rep.forget")


@pytest.mark.parametrize(
    "removing",
    [remove_file, delete_the_chat, forget_everything],
    ids=["remove-file", "delete-the-chat", "forget-everything"],
)
def test_removing_in_atlas_leaves_the_google_sheet_where_the_rep_has_it(
    removing: Callable[[Rpc, dict[str, Any]], None],
    fake_openai: FakeOpenAI,
    rpc: Rpc,
    browser: TestClient,
    fake_google: FakeGoogle,
    fake_microsoft: FakeMicrosoft,
) -> None:
    connect_google(rpc, browser, fake_google, REP)
    made = run_tool(fake_openai, rpc, "WriteDocument", PIPELINE).result
    [sheet] = [f for f in fake_google.drive(REP).files if f.mime_type == GOOGLE_SHEET]
    [folder] = [f for f in fake_google.drive(REP).files if f.mime_type == FOLDER]
    # Placing it changed the drive, as removing it would have.
    assert drive_changes(fake_google, fake_microsoft, 0)
    since = len(fake_google.requests) + len(fake_microsoft.requests)

    removing(rpc, made)

    assert drive_changes(fake_google, fake_microsoft, since) == []
    assert fake_google.drive(REP).files == [folder, sheet]
    assert (sheet.trashed, sheet.parents) == (False, [folder.file_id])


@pytest.mark.parametrize(
    "removing",
    [remove_file, delete_the_chat, forget_everything],
    ids=["remove-file", "delete-the-chat", "forget-everything"],
)
def test_removing_in_atlas_leaves_the_onedrive_workbook_where_the_rep_has_it(
    removing: Callable[[Rpc, dict[str, Any]], None],
    fake_openai: FakeOpenAI,
    rpc: Rpc,
    browser: TestClient,
    fake_google: FakeGoogle,
    fake_microsoft: FakeMicrosoft,
) -> None:
    connect_microsoft(rpc, browser, fake_microsoft, "rep@contoso.com")
    made = run_tool(fake_openai, rpc, "WriteDocument", PIPELINE).result
    drive = fake_microsoft.drive("rep@contoso.com")
    [folder] = [f for f in drive.files if f.folder]
    [workbook] = [f for f in drive.files if f.name == "Q4 pipeline.xlsx"]
    # Placing it changed the drive, as removing it would have.
    assert drive_changes(fake_google, fake_microsoft, 0)
    since = len(fake_google.requests) + len(fake_microsoft.requests)

    removing(rpc, made)

    assert drive_changes(fake_google, fake_microsoft, since) == []
    assert drive.files == [folder, workbook]
    assert (workbook.deleted, workbook.parent) == (False, folder.item_id)
