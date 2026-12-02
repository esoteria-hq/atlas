"""Which drive a Drive file goes to, and when it can't go: the first connected drive that lets
Atlas save there, unless the request names one; a connection that needs reconnecting, none
connected, a file too big or one the drive refuses leave a chat file, the published file
recording why, the tool result saying so and, for a broken connection, a Connect card, the work
carrying on (.scratch/drive-files/issues/04-which-account-and-failed-placement.md)."""

import base64
from typing import Any

import pytest
from fastapi.testclient import TestClient

from atlas.connections import google
from tests.api.google_accounts import connect_google, connect_microsoft
from tests.api.rpc import Rpc
from tests.api.tool_runs import run_tool, tool_output
from tests.fakes.fake_google import FakeGoogle
from tests.fakes.fake_microsoft import FakeMicrosoft
from tests.fakes.fake_openai import FakeOpenAI, ToolCall
from tests.fakes.google_data import GOOGLE_SHEET

# Made files are looked at before they may go to the drive.
pytestmark = pytest.mark.usefixtures("pages_look_fine")

GOOGLE_REP = "rep@example.com"
MICROSOFT_REP = "rep@contoso.com"
PIPELINE: dict[str, Any] = {
    "name": "Q4 pipeline.xlsx",
    "save_to_drive": True,
    "google_format": True,
    "sheets": [{"name": "Deals", "rows": [["Account", "Amount"], ["Acme", 120]]}],
}


def sheets_in(fake_google: FakeGoogle) -> list[str]:
    return [f.name for f in fake_google.drive(GOOGLE_REP).files if f.mime_type == GOOGLE_SHEET]


def onedrive_files(fake_microsoft: FakeMicrosoft) -> list[str]:
    return [f.name for f in fake_microsoft.drive(MICROSOFT_REP).files if not f.folder]


def published(rpc: Rpc, called_result: dict[str, Any]) -> dict[str, Any]:
    return rpc.call("artifact.get", {"id": called_result["file"]["id"]})["file"]


def test_with_both_connected_the_file_goes_to_the_drive_connected_first(
    fake_openai: FakeOpenAI,
    rpc: Rpc,
    browser: TestClient,
    fake_google: FakeGoogle,
    fake_microsoft: FakeMicrosoft,
) -> None:
    connect_microsoft(rpc, browser, fake_microsoft, MICROSOFT_REP)
    connect_google(rpc, browser, fake_google, GOOGLE_REP)

    called = run_tool(fake_openai, rpc, "WriteDocument", PIPELINE)

    assert onedrive_files(fake_microsoft) == ["Q4 pipeline.xlsx"]
    assert sheets_in(fake_google) == []
    assert called.result["drive_file"]["account"] == MICROSOFT_REP
    assert f"{MICROSOFT_REP}'s OneDrive" in called.result["drive_message"]


def test_a_drive_the_request_names_gets_the_file(
    fake_openai: FakeOpenAI,
    rpc: Rpc,
    browser: TestClient,
    fake_google: FakeGoogle,
    fake_microsoft: FakeMicrosoft,
) -> None:
    connect_microsoft(rpc, browser, fake_microsoft, MICROSOFT_REP)
    connect_google(rpc, browser, fake_google, GOOGLE_REP)

    by_account = run_tool(
        fake_openai, rpc, "WriteDocument", {**PIPELINE, "drive_account": GOOGLE_REP}
    )
    by_drive = run_tool(
        fake_openai,
        rpc,
        "WriteDocument",
        {**PIPELINE, "name": "Renewals.xlsx", "drive_account": "Google Drive"},
    )

    assert sheets_in(fake_google) == ["Q4 pipeline", "Renewals"]
    assert onedrive_files(fake_microsoft) == []
    assert by_account.result["drive_file"]["account"] == GOOGLE_REP
    assert by_drive.result["drive_file"]["account"] == GOOGLE_REP
    assert f"{GOOGLE_REP}'s Google Drive" in by_account.result["drive_message"]


def test_a_drive_named_that_isnt_connected_leaves_a_chat_file_that_says_so(
    fake_openai: FakeOpenAI, rpc: Rpc, browser: TestClient, fake_google: FakeGoogle
) -> None:
    connect_google(rpc, browser, fake_google, GOOGLE_REP)

    called = run_tool(fake_openai, rpc, "WriteDocument", {**PIPELINE, "drive_account": "OneDrive"})

    assert "drive_file" not in called.result
    assert called.result["drive_problem"] == "not_connected"
    assert GOOGLE_REP in called.result["drive_message"]
    assert sheets_in(fake_google) == []
    assert published(rpc, called.result)["drive_problem"] == "not_connected"


def test_removing_google_sends_the_next_file_to_onedrive(
    fake_openai: FakeOpenAI,
    rpc: Rpc,
    browser: TestClient,
    fake_google: FakeGoogle,
    fake_microsoft: FakeMicrosoft,
) -> None:
    google_id = connect_google(rpc, browser, fake_google, GOOGLE_REP)
    connect_microsoft(rpc, browser, fake_microsoft, MICROSOFT_REP)
    run_tool(fake_openai, rpc, "WriteDocument", PIPELINE)
    rpc.call("connection.remove", {"connection_id": google_id})

    called = run_tool(fake_openai, rpc, "WriteDocument", {**PIPELINE, "name": "Renewals.xlsx"})

    assert sheets_in(fake_google) == ["Q4 pipeline"]
    assert onedrive_files(fake_microsoft) == ["Renewals.xlsx"]
    assert called.result["drive_file"]["account"] == MICROSOFT_REP


def test_a_connection_that_needs_reconnecting_leaves_a_chat_file_and_a_connect_card(
    fake_openai: FakeOpenAI, rpc: Rpc, browser: TestClient, fake_google: FakeGoogle
) -> None:
    connect_google(rpc, browser, fake_google, GOOGLE_REP)
    fake_google.revoke_sign_in(GOOGLE_REP)
    fake_openai.reply(ToolCall("WriteDocument", PIPELINE, call_id="made"))
    fake_openai.reply("It's here in the chat; reconnect Google to put it in your Drive.")
    session_id = rpc.call("session.create")["session_id"]

    events = rpc.submit(session_id, "Make the Q4 pipeline sheet")

    result = tool_output(fake_openai, "made")
    assert "drive_file" not in result
    assert result["drive_problem"] == "needs_reconnect"
    assert "reconnect" in result["drive_message"].lower()
    [card] = rpc.call("connect_card.list", {"session_id": session_id})["cards"]
    assert (card["connector"], card["state"]) == ("google", "waiting")
    assert result["connect_card"] == card["id"]
    # The model is told the card it made and its id, as every card's tool says it.
    assert result["card"] == f"Reconnecting Google is now a card in the chat (id: {card['id']})."
    assert [e["payload"]["card"]["id"] for e in events if e["type"] == "connect.card"] == [
        card["id"]
    ]
    file = published(rpc, result)
    assert (file["drive_file"], file["drive_problem"]) == (None, "needs_reconnect")
    made = rpc.call("artifact.read", {"id": file["id"]})["data"]
    assert base64.b64decode(made).startswith(b"PK")
    # The work isn't held: the run went on to its answer.
    assert events[-1]["payload"]["text"].startswith("It's here in the chat")


def test_a_second_file_while_the_connection_is_broken_asks_to_reconnect_only_once(
    fake_openai: FakeOpenAI, rpc: Rpc, browser: TestClient, fake_google: FakeGoogle
) -> None:
    connect_google(rpc, browser, fake_google, GOOGLE_REP)
    fake_google.revoke_sign_in(GOOGLE_REP)
    fake_openai.reply(ToolCall("WriteDocument", PIPELINE, call_id="first"))
    fake_openai.reply(
        ToolCall("WriteDocument", {**PIPELINE, "name": "Renewals.xlsx"}, call_id="second")
    )
    fake_openai.reply("Done.")
    session_id = rpc.call("session.create")["session_id"]

    rpc.submit(session_id, "Make the Q4 pipeline and renewals sheets")

    cards = rpc.call("connect_card.list", {"session_id": session_id})["cards"]
    assert [card["connector"] for card in cards] == ["google"]


def test_a_file_too_big_for_the_drive_stays_a_chat_file_with_a_plain_reason(
    monkeypatch: pytest.MonkeyPatch,
    fake_openai: FakeOpenAI,
    rpc: Rpc,
    browser: TestClient,
    fake_google: FakeGoogle,
) -> None:
    connect_google(rpc, browser, fake_google, GOOGLE_REP)
    # Drive converts spreadsheets up to a size; here, one smaller than this workbook.
    monkeypatch.setitem(google.MOST_CONVERTED, "spreadsheet", 1000)

    called = run_tool(fake_openai, rpc, "WriteDocument", PIPELINE)

    assert called.result["drive_problem"] == "too_big"
    assert "too big" in called.result["drive_message"]
    assert fake_google.drive(GOOGLE_REP).files == []
    assert published(rpc, called.result)["drive_problem"] == "too_big"


def test_a_file_onedrive_says_is_too_big_stays_a_chat_file(
    fake_openai: FakeOpenAI, rpc: Rpc, browser: TestClient, fake_microsoft: FakeMicrosoft
) -> None:
    connect_microsoft(rpc, browser, fake_microsoft, MICROSOFT_REP)
    fake_microsoft.drive(MICROSOFT_REP).most_bytes = 1000

    called = run_tool(fake_openai, rpc, "WriteDocument", PIPELINE)

    assert called.result["drive_problem"] == "too_big"
    assert onedrive_files(fake_microsoft) == []


def test_a_file_the_drive_refuses_stays_a_chat_file_with_the_drive_s_reason(
    fake_openai: FakeOpenAI, rpc: Rpc, browser: TestClient, fake_google: FakeGoogle
) -> None:
    connect_google(rpc, browser, fake_google, GOOGLE_REP)
    fake_google.drive_writes.refusing = (
        403,
        "storageQuotaExceeded",
        "The user's Drive storage quota has been exceeded.",
    )

    called = run_tool(fake_openai, rpc, "WriteDocument", PIPELINE)

    assert "drive_file" not in called.result
    assert called.result["drive_problem"] == "refused"
    assert "storage quota has been exceeded" in called.result["drive_message"]
    assert published(rpc, called.result)["drive_problem"] == "refused"
    assert rpc.call("connect_card.list", {"session_id": called.session_id})["cards"] == []


def test_with_no_drive_connected_the_file_stays_a_chat_file_that_says_so(
    fake_openai: FakeOpenAI, rpc: Rpc
) -> None:
    called = run_tool(fake_openai, rpc, "WriteDocument", PIPELINE)

    assert "file" in called.result
    assert called.result["drive_problem"] == "not_connected"
    assert published(rpc, called.result)["drive_file"] is None
