"""The Rolodex's readings: each source's first fill (mail and calendar, a CRM, the Mac's iMessage
and documents) reads back to back until the model logs that source done, one that got nowhere
waits for something to change, one connected later or connected again is read back on its own,
then the day's reading at the user's reading time (the hourly ones: test_rolodex_hourly_*.py),
Slack's from the day it was connected only. A reading is a quiet run with its own tools, and code
stops it at its spending limit."""

import json
from contextlib import closing
from datetime import UTC, datetime, timedelta
from typing import Any

import pytest
from fastapi.testclient import TestClient

from atlas import config, files_computer
from atlas.devices.devices import ENGINE_DEVICE_ID
from atlas.store import rolodex_log, rolodex_uploads
from atlas.store.connections import save_connection
from atlas.store.db import connect
from atlas.store.rolodex_pages import ensure_folder, read
from atlas.store.sessions import create_session
from tests.api.app_sign_ins import connect_app
from tests.api.fake_mac import mac_on_the_line
from tests.api.fake_mac_files import MacFolders
from tests.api.google_accounts import connect_google
from tests.api.rolodex_readings import (
    DANA,
    DONE_WHAT,
    PRIYA_PAGE,
    READ_PRIYA,
    ROLE,
    connect_crm,
    ended,
    log_heading,
    mail_from_priya,
    quiet,
    readings,
    to_read,
    wait_until,
)
from tests.api.rpc import Rpc, RpcError
from tests.api.slack_cards import ESOTERIA, ROWAN
from tests.api.slack_chat import connect_slack
from tests.fakes.clock import MovableClock
from tests.fakes.fake_google import FakeGoogle
from tests.fakes.fake_mcp_vendor import FakeMcpVendor, VendorUser
from tests.fakes.fake_openai import FakeOpenAI, Hold, ToolCall, conversation, prompt_sent
from tests.fakes.fake_slack import FakeSlack
from tests.fakes.google_calendar import Event

PRIYA = (
    "---\nkind: person\nname: Priya Shah\nupdated: 2026-10-09\n---\n\n# Priya Shah\n"
    "\nUncertainties: none.\n"
)
# log.md once the user's words were carried over (none, in a new profile), before any reading.
STARTED = "# Log\n## [2026-10-09] user | carried over from the old Rolodex: 0 pages\n"
MAC_OFFLINE = "Rowan's MacBook Pro is offline (asleep, or Atlas isn't open on it)"
READING_REACHES_A_CRM = (
    "A Rolodex reading reads only the user's CRM among their apps; chat reads the others when"
    " the user asks."
)


@pytest.fixture
def clock() -> MovableClock:
    return MovableClock(datetime(2026, 10, 9, 3, 0, tzinfo=UTC))


@pytest.fixture
def app_options() -> dict[str, Any]:
    return {"run_briefs": False, "own_work": {"rolodex_readings", "rolodex_envelopes"}}


def _task_notes(body: dict[str, Any]) -> str:
    return "\n".join(
        str(item.get("content")) for item in body["input"] if item.get("role") == "developer"
    )


def test_nothing_is_read_before_a_connection(rpc: Rpc, fake_openai: FakeOpenAI) -> None:
    quiet()

    assert readings(fake_openai) == []


def test_the_first_fill_reads_until_logged_done_then_the_crm_once_a_day(
    rpc: Rpc,
    browser: TestClient,
    fake_google: FakeGoogle,
    fake_openai: FakeOpenAI,
    clock: MovableClock,
) -> None:
    config.save_rep_timezone("UTC")
    fake_openai.reply(
        ToolCall(
            "UpdateRolodex",
            {
                "action": "write",
                "files": [{"path": "people/priya-shah.md", "text": PRIYA}],
                "why": "first fill",
            },
        )
    )
    fake_openai.reply(log_heading(DONE_WHAT))
    fake_openai.reply("Read back to 2023-10-09; wrote Priya Shah.")

    connect_crm("dana@example.com")
    wait_until(lambda: ended("first_fill") == ["completed"])

    (first,) = readings(fake_openai)
    assert "first fill" in first and "back to 2023-10-09" in first
    assert f"`{DANA}`: start with what is newest" in first
    assert read("people/priya-shah.md").text == PRIYA  # pyright: ignore[reportOptionalMemberAccess] - the page was written above
    request = next(b for b in fake_openai.requests if ROLE in prompt_sent(b))
    offered = {tool["name"] for tool in request["tools"]}
    assert {"RunAppAction", "UpdateRolodex"} <= offered
    assert not offered & {
        "email_send",
        "AskUserQuestion",
        "EditCrmRecord",
        "GetDynamicTools",
        "slack_send",
    }
    quiet()
    assert len(readings(fake_openai)) == 1

    fake_openai.reply("Nothing new tonight.")
    clock.now = datetime(2026, 10, 9, 21, 0, tzinfo=UTC)
    wait_until(lambda: ended("nightly") == ["completed"])
    quiet()

    assert len(readings(fake_openai)) == 2
    assert "The day's reading" in readings(fake_openai)[1]


def test_a_night_is_read_even_while_the_first_fill_goes_on(
    rpc: Rpc,
    browser: TestClient,
    fake_google: FakeGoogle,
    fake_openai: FakeOpenAI,
    clock: MovableClock,
) -> None:
    config.save_rep_timezone("UTC")
    clock.now = datetime(2026, 10, 9, 21, 30, tzinfo=UTC)
    fake_openai.reply("Read tonight's mail.")
    fake_openai.reply("Read back to 2026-06-01.")

    connect_crm("dana@example.com")
    wait_until(lambda: len(readings(fake_openai)) == 2)

    tonight, fill = readings(fake_openai)
    assert "The day's reading" in tonight and "carry it on" not in tonight
    assert "first fill" in fill


def _fill_done(fake_openai: FakeOpenAI, *whats: str) -> None:
    """The next reading adds a first fill heading to log.md for each of `whats`."""
    for what in whats:
        fake_openai.reply(log_heading(what))
    fake_openai.reply("Read back to 2023-10-09.")


def test_the_macs_documents_are_read_back_when_the_mac_first_comes(
    rpc: Rpc,
    client: TestClient,
    browser: TestClient,
    fake_google: FakeGoogle,
    fake_openai: FakeOpenAI,
    clock: MovableClock,
) -> None:
    _fill_done(fake_openai, DONE_WHAT)
    connect_crm("dana@example.com")
    wait_until(lambda: ended("first_fill") == ["completed"])
    quiet()
    assert "mac documents" not in readings(fake_openai)[0]
    assert "the Mac's documents" not in readings(fake_openai)[0]

    fake_openai.reply("Read the documents.")
    clock.now = datetime(2026, 10, 9, 4, 0, tzinfo=UTC)
    with mac_on_the_line(client, "mac_files"):
        wait_until(lambda: ended("first_fill") == ["completed", "completed"])

    documents = readings(fake_openai)[-1]
    assert "`mac documents`: start with what is newest" in documents
    assert DANA not in documents
    assert ended("documents") == []
    request = [b for b in fake_openai.requests if ROLE in prompt_sent(b)][-1]
    assert "ListChangedMacDocuments" in {tool["name"] for tool in request["tools"]}


def test_off_a_mac_the_computers_documents_are_read_back_by_its_own_name(
    rpc: Rpc,
    client: TestClient,
    browser: TestClient,
    fake_google: FakeGoogle,
    fake_openai: FakeOpenAI,
    clock: MovableClock,
) -> None:
    files_computer.engine_reads_on("linux")
    _fill_done(fake_openai, DONE_WHAT)
    connect_crm("dana@example.com")
    wait_until(lambda: ended("first_fill") == ["completed"])
    quiet()

    fake_openai.reply("Read the documents.")
    clock.now = datetime(2026, 10, 9, 4, 0, tzinfo=UTC)
    with mac_on_the_line(
        client, "mac_files", device_id=ENGINE_DEVICE_ID, name="framework", platform="linux"
    ):
        wait_until(lambda: ended("first_fill") == ["completed", "completed"])

    documents = readings(fake_openai)[-1]
    assert "`computer documents`: start with what is newest" in documents
    assert "the computer's documents back to" in documents
    request = [b for b in fake_openai.requests if ROLE in prompt_sent(b)][-1]
    assert "the documents on their computer" in prompt_sent(request)
    assert "Mac" not in documents
    assert "Mac" not in prompt_sent(request).replace("ListChangedMacDocuments", "")


def test_documents_read_when_the_mac_comes_back_after_a_night_without_it(
    rpc: Rpc,
    client: TestClient,
    browser: TestClient,
    fake_google: FakeGoogle,
    fake_openai: FakeOpenAI,
    clock: MovableClock,
) -> None:
    config.save_rep_timezone("UTC")
    _fill_done(fake_openai, DONE_WHAT, "mac documents: done, back to 2021-10-09")
    with mac_on_the_line(client, "mac_files"):
        connect_crm("dana@example.com")
        wait_until(lambda: ended("first_fill") == ["completed"])
    fake_openai.reply("No Mac tonight: mail only.")
    clock.now = datetime(2026, 10, 9, 21, 0, tzinfo=UTC)
    wait_until(lambda: ended("nightly") == ["completed"])
    quiet()
    assert ended("documents") == []
    night = [b for b in fake_openai.requests if ROLE in prompt_sent(b)][-1]
    assert not {tool["name"] for tool in night["tools"]} & {
        "ListChangedMacDocuments",
        "SearchMacFiles",
        "ListMacFolder",
    }
    assert "documents on their Mac" not in prompt_sent(night)
    assert MAC_OFFLINE in _task_notes(night)

    fake_openai.reply("Read the new documents.")
    with mac_on_the_line(client, "mac_files"):
        wait_until(lambda: ended("documents") == ["completed"])

    assert "the Mac was away" in readings(fake_openai)[-1]
    assert ended("first_fill") == ["completed"]
    back = [b for b in fake_openai.requests if ROLE in prompt_sent(b)][-1]
    assert "ListChangedMacDocuments" in {tool["name"] for tool in back["tools"]}
    assert "is offline" not in _task_notes(back)


def test_a_document_edited_after_its_reading_is_read_again_within_the_hour(
    rpc: Rpc,
    client: TestClient,
    browser: TestClient,
    fake_google: FakeGoogle,
    fake_openai: FakeOpenAI,
    clock: MovableClock,
) -> None:
    config.save_rep_timezone("UTC")
    folders = MacFolders()
    folders.add(
        "~/Desktop/Call notes.txt", b"$87,500, two weeks", changed=clock.now.timestamp() - 86_400
    )
    _fill_done(fake_openai, DONE_WHAT, "mac documents: done, back to 2021-10-09")
    with mac_on_the_line(client, "mac_files") as mac, mac.serving(folders):
        connect_crm("dana@example.com")
        wait_until(lambda: ended("first_fill") == ["completed"])
        clock.now = datetime(2026, 10, 9, 4, 0, tzinfo=UTC)
        quiet()
        # Nothing changed since the documents were read: nothing is read again.
        assert ended("documents") == []

        edited = datetime(2026, 10, 9, 4, 20, tzinfo=UTC).timestamp()
        folders.change("~/Desktop/Call notes.txt", b"$92,000, three weeks", changed=edited)
        fake_openai.reply("Read the edited call notes.")
        clock.now = datetime(2026, 10, 9, 5, 0, tzinfo=UTC)
        wait_until(lambda: ended("documents") == ["completed"])

    assert "changed since" in readings(fake_openai)[-1]
    assert ended("first_fill") == ["completed"]


def test_a_source_connected_after_the_first_fill_is_read_back_on_its_own(
    rpc: Rpc,
    browser: TestClient,
    fake_google: FakeGoogle,
    fake_openai: FakeOpenAI,
    clock: MovableClock,
) -> None:
    _fill_done(fake_openai, DONE_WHAT)
    connect_crm("dana@example.com")
    wait_until(lambda: ended("first_fill") == ["completed"])
    quiet()
    assert rpc.call("rolodex.pages")["first_fill"]["done"] is True

    fake_openai.reply("Read the new account back to 2026-01-01.")
    clock.now = datetime(2026, 10, 9, 4, 0, tzinfo=UTC)
    connect_crm("dana@other.example")
    wait_until(lambda: ended("first_fill") == ["completed", "completed"])

    later = readings(fake_openai)[-1]
    assert "`attio dana@other.example`: start with what is newest" in later
    assert DANA not in later
    assert rpc.call("rolodex.pages")["first_fill"]["done"] is False


def test_a_source_connected_again_is_read_back_to_what_the_pages_have(
    rpc: Rpc,
    browser: TestClient,
    fake_google: FakeGoogle,
    fake_openai: FakeOpenAI,
    clock: MovableClock,
) -> None:
    _fill_done(fake_openai, DONE_WHAT)
    connect_crm("dana@example.com")
    wait_until(lambda: ended("first_fill") == ["completed"])
    quiet()

    _fill_done(fake_openai, f"{DANA}: done, back to 2026-09-01")
    clock.now = datetime(2026, 10, 9, 4, 0, tzinfo=UTC)
    connect_crm("dana@example.com", at=2.0)
    wait_until(lambda: ended("first_fill") == ["completed", "completed"])
    quiet()

    later = readings(fake_openai)[-1]
    assert f"`{DANA}`: connected again after a while" in later
    assert "stop once you reach what the source notes already have" in later
    # The second done is the one this connection waited for: nothing more is read.
    assert ended("first_fill") == ["completed", "completed"]


def test_slack_is_read_each_day_from_the_day_it_was_connected_never_back(
    rpc: Rpc,
    browser: TestClient,
    fake_slack: FakeSlack,
    fake_openai: FakeOpenAI,
    clock: MovableClock,
) -> None:
    config.save_rep_timezone("UTC")
    connect_slack(rpc, browser, fake_slack, ESOTERIA, ROWAN)
    quiet()
    assert readings(fake_openai) == []
    assert ended("first_fill") == []

    fake_openai.reply("Read today's Slack.")
    clock.now = datetime(2026, 10, 9, 21, 0, tzinfo=UTC)
    wait_until(lambda: ended("nightly") == ["completed"])

    (night,) = readings(fake_openai)
    assert "Slack" in night and "never before 2026-10-09" in night
    request = next(b for b in fake_openai.requests if ROLE in prompt_sent(b))
    offered = {tool["name"] for tool in request["tools"]}
    assert {"SearchSlack", "ReadSlackConversation"} <= offered
    assert "slack_send" not in offered


def test_only_mail_calendar_and_the_crm_are_read_back(
    rpc: Rpc, browser: TestClient, fake_google: FakeGoogle, fake_openai: FakeOpenAI
) -> None:
    _fill_done(fake_openai, DONE_WHAT)
    with closing(connect()) as database:
        for provider in ("linear", "notion", "attio"):
            save_connection(
                database, provider=provider, address="dana@example.com", name="", scopes=(), now=1
            )
        database.commit()

    connect_google(rpc, browser, fake_google, "dana@example.com")
    wait_until(lambda: ended("first_fill") == ["completed"])

    (first,) = readings(fake_openai)
    assert f"`{DANA}`" in first and "`attio dana@example.com`" in first
    assert "linear" not in first and "notion" not in first


def test_a_first_fill_that_got_nowhere_waits_for_something_to_change(
    rpc: Rpc,
    browser: TestClient,
    fake_google: FakeGoogle,
    fake_openai: FakeOpenAI,
    clock: MovableClock,
) -> None:
    fake_openai.reply("Couldn't read the mail.")
    connect_crm("dana@example.com")
    wait_until(lambda: ended("first_fill") == ["completed"])

    clock.now = datetime(2026, 10, 9, 3, 30, tzinfo=UTC)
    quiet()
    assert ended("first_fill") == ["completed"]

    fake_openai.reply("Read the new account.")
    connect_crm("dana@other.example")
    wait_until(lambda: ended("first_fill") == ["completed", "completed"])

    fake_openai.reply("Tried again a day later.")
    clock.now = datetime(2026, 10, 10, 3, 31, tzinfo=UTC)
    wait_until(lambda: ended("first_fill") == ["completed"] * 3)


def test_a_reading_reaches_no_app_but_a_crm(
    rpc: Rpc,
    browser: TestClient,
    fake_google: FakeGoogle,
    fake_openai: FakeOpenAI,
    fake_vendor_mcp_apps: dict[str, FakeMcpVendor],
) -> None:
    canva = fake_vendor_mcp_apps["canva"]
    canva.add_tool("search-designs", {"items": [{"title": "Acme pitch"}]})
    connect_app(rpc, browser, canva, VendorUser("dana@example.com", name="Dana", team="1001"))
    canva.requests.clear()
    search = {"app": "canva", "action": "search-designs", "arguments": {"query": "Acme"}}
    fake_openai.reply(ToolCall("RunAppAction", search, call_id="call-1"))
    fake_openai.reply(ToolCall("SearchAppActions", {"query": "designs"}, call_id="call-2"))
    fake_openai.reply("Done.")

    connect_crm("dana@example.com")
    wait_until(lambda: ended("first_fill") == ["completed"])

    outputs = {
        item["call_id"]: json.loads(item["output"])
        for item in conversation(fake_openai.requests[-1])
        if item["type"] == "function_call_output"
    }
    assert outputs["call-1"] == {"error": READING_REACHES_A_CRM}
    assert outputs["call-2"]["actions"] == []
    assert canva.requests == []
    assert "canva" not in readings(fake_openai)[0]


def test_imessage_is_read_while_the_mac_is_there(
    rpc: Rpc,
    client: TestClient,
    browser: TestClient,
    fake_google: FakeGoogle,
    fake_openai: FakeOpenAI,
) -> None:
    fake_openai.reply("Read the messages and documents.")

    with mac_on_the_line(client, "imessage", "mac_files"):
        wait_until(lambda: ended("first_fill") == ["completed"])

    (first,) = readings(fake_openai)
    assert "`imessage`" in first and "`mac documents`" in first
    request = next(b for b in fake_openai.requests if ROLE in prompt_sent(b))
    offered = {tool["name"] for tool in request["tools"]}
    assert {"SearchIMessages", "ReadIMessageConversation", "ListChangedMacDocuments"} <= offered
    assert "imessage_send" not in offered
    # Search needs words or a person: said in its description, since the API refuses a choice
    # of required arguments at the top of a tool's parameters.
    [search] = [tool for tool in request["tools"] if tool["name"] == "SearchIMessages"]
    assert not {"anyOf", "oneOf", "allOf"} & search["parameters"].keys()
    assert search["description"].endswith(" Needs query or person.")


def test_a_reading_has_only_the_tools_and_words_of_the_sources_there(
    rpc: Rpc, fake_openai: FakeOpenAI
) -> None:
    fake_openai.reply("Read the CRM.")

    connect_crm("dana@example.com")
    wait_until(lambda: ended("first_fill") == ["completed"])

    request = next(b for b in fake_openai.requests if ROLE in prompt_sent(b))
    offered = {tool["name"] for tool in request["tools"]}
    assert {"RunAppAction", "UpdateRolodex", "ReadRolodexUpload"} <= offered
    assert not offered & {
        "SearchIMessages",
        "ReadIMessageConversation",
        "ListChangedMacDocuments",
        "SearchMacFiles",
        "ListMacFolder",
        "SearchEmailThreads",
        "SearchSlack",
    }
    prompt = prompt_sent(request)
    assert "CRM" in prompt
    assert not any(word in prompt for word in ("iMessage", "Slack,", "documents on their Mac"))


def test_a_file_handed_in_is_read_into_pages_by_a_reading(
    rpc: Rpc,
    browser: TestClient,
    fake_google: FakeGoogle,
    fake_openai: FakeOpenAI,
) -> None:
    fake_openai.reply(log_heading(DONE_WHAT))
    first_fill = Hold()
    fake_openai.reply(first_fill, "Done.")
    connect_crm("dana@example.com")
    first_fill.wait_reached()
    csv = "Name,Email,Company\nPriya Shah,priya@northwind.com,Northwind\n\nTom Reed,tom@x.com,X\n"

    try:
        assert rpc.call("rolodex.upload_csv", {"name": "hubspot.csv", "text": csv}) == {"rows": 2}
        (upload,) = rolodex_uploads.waiting()
        fake_openai.reply(ToolCall("ReadRolodexUpload", {"upload": upload.id}, call_id="read"))
        fake_openai.reply("Read the file.")
    finally:
        first_fill.release()
    wait_until(lambda: ended("first_fill") == ["completed"])
    wait_until(lambda: ended("upload") == ["completed"])

    quiet()
    # Read once: a file a reading finished with isn't handed to another, logged read or not.
    assert ended("upload") == ["completed"]
    message = readings(fake_openai)[-1]
    assert upload.id in message and "hubspot.csv" in message
    read_back = next(
        json.loads(item["output"])
        for item in conversation(fake_openai.requests[-1])
        if item.get("call_id") == "read" and item["type"] == "function_call_output"
    )
    assert read_back["lines"] == [
        "Name,Email,Company",
        "Priya Shah,priya@northwind.com,Northwind",
        "Tom Reed,tom@x.com,X",
    ]


def test_linkedin_parts_make_one_file(rpc: Rpc) -> None:
    head = "Notes:\nFirst Name,Last Name,Company\n"
    assert rpc.call(
        "rolodex.upload_linkedin", {"name": "Connections.csv", "text": head + "Priya,Shah,NW\n"}
    ) == {"connections": 1}
    assert rpc.call(
        "rolodex.upload_linkedin",
        {
            "name": "Connections.csv",
            "text": "First Name,Last Name,Company\nTom,Reed,X\n",
            "continues": True,
        },
    ) == {"connections": 1}

    (upload,) = rolodex_uploads.waiting()
    assert upload.lines == 4
    assert rpc.call("rolodex.linkedin_file")["connections"] == 2


def test_linkedin_s_notes_above_its_header_are_no_connections(rpc: Rpc) -> None:
    # LinkedIn's Connections.csv as it comes: its notes, a quoted paragraph that may hold commas
    # and line ends, then a blank line before the header.
    text = (
        "Notes:\n"
        '"When exporting your connection data, you may notice that some of the email addresses'
        " are missing.\nYou will only see email addresses for connections who have allowed"
        ' their connections to see or download their email address, using this setting."\n'
        "\n"
        "First Name,Last Name,URL,Email Address,Company,Position,Connected On\n"
        "Priya,Shah,https://www.linkedin.com/in/priya,,Northwind,COO,01 Oct 2026\n"
        'Tom,Reed,https://www.linkedin.com/in/tom,,"Reed, Inc",CEO,02 Oct 2026\n'
        "Ana,Ruiz,https://www.linkedin.com/in/ana,,Contoso,VP Sales,03 Oct 2026\n"
    )

    assert rpc.call("rolodex.upload_linkedin", {"name": "Connections.csv", "text": text}) == {
        "connections": 3
    }
    assert rpc.call("rolodex.linkedin_file")["connections"] == 3


def test_linkedins_box_refuses_a_csv_that_isnt_linkedins_connections(rpc: Rpc) -> None:
    crm = "Company,Deal,Amount\nAcme,Pilot,3\nInitech,Renewal,4\n"

    with pytest.raises(RpcError, match="LinkedIn"):
        rpc.call("rolodex.upload_linkedin", {"name": "deals.csv", "text": crm})

    assert rolodex_uploads.waiting() == []
    assert rpc.call("rolodex.linkedin_file")["connections"] == 0


def test_a_crm_export_counts_its_records_not_its_lines(rpc: Rpc) -> None:
    text = 'Name,Email,Notes\nPriya Shah,priya@nw.com,"Met in Pune.\nWants pricing."\n'

    assert rpc.call("rolodex.upload_csv", {"name": "contacts.csv", "text": text}) == {"rows": 1}


def test_what_the_first_fill_spent_today_leaves_tonights_reading_its_own_limit(
    rpc: Rpc,
    browser: TestClient,
    fake_google: FakeGoogle,
    fake_openai: FakeOpenAI,
    clock: MovableClock,
) -> None:
    config.save_rep_timezone("UTC")
    fake_openai.reply(log_heading(DONE_WHAT))
    fake_openai.reply("Read back to 2023-10-09.")
    connect_crm("dana@example.com")
    wait_until(lambda: ended("first_fill") == ["completed"])
    with closing(connect()) as database:
        database.execute(
            "UPDATE tasks SET spent_usd = 40 WHERE id IN (SELECT task_id FROM rolodex_readings)"
        )
        database.commit()

    fake_openai.reply("Nothing new tonight.")
    clock.now = datetime(2026, 10, 9, 21, 0, tzinfo=UTC)

    wait_until(lambda: ended("nightly") == ["completed"])


def test_a_file_handed_in_without_any_connection_is_read_and_tried_again_until_logged(
    rpc: Rpc, fake_openai: FakeOpenAI, clock: MovableClock
) -> None:
    csv = "Name,Email\nPriya Shah,priya@northwind.com\n"
    fake_openai.reply("Looked at it.")
    rpc.call("rolodex.upload_csv", {"name": "hubspot.csv", "text": csv})
    wait_until(lambda: ended("upload") == ["completed"])
    quiet()
    assert ended("upload") == ["completed"]  # not again at once

    fake_openai.reply("Read it now.")
    clock.now = clock.now + timedelta(hours=1, minutes=1)
    wait_until(lambda: ended("upload") == ["completed", "completed"])


def test_a_part_handed_in_after_a_reading_began_is_read_too(
    rpc: Rpc, fake_openai: FakeOpenAI
) -> None:
    head = "Notes:\nFirst Name,Last Name,Company\n"
    fake_openai.reply("Read part one.")
    rpc.call(
        "rolodex.upload_linkedin", {"name": "Connections.csv", "text": head + "Priya,Shah,NW\n"}
    )
    wait_until(lambda: ended("upload") == ["completed"])

    fake_openai.reply("Read part two.")
    rpc.call(
        "rolodex.upload_linkedin",
        {
            "name": "Connections.csv",
            "text": "First Name,Last Name,Company\nTom,Reed,X\n",
            "continues": True,
        },
    )

    wait_until(lambda: ended("upload") == ["completed", "completed"])


def test_everyone_on_the_users_mail_is_handed_to_the_first_fill_and_ticked_off_once_read(
    rpc: Rpc, browser: TestClient, fake_google: FakeGoogle, fake_openai: FakeOpenAI
) -> None:
    mail_from_priya(fake_google)
    fake_openai.reply(READ_PRIYA)
    fake_openai.reply(
        ToolCall(
            "UpdateRolodex",
            {
                "action": "write",
                "files": [{"path": "people/priya-shah.md", "text": PRIYA_PAGE}],
                "why": "first fill",
            },
        )
    )
    fake_openai.reply("Read Priya.")

    connect_google(rpc, browser, fake_google, "dana@example.com")
    wait_until(lambda: to_read() == [("priya@northwind.com", "kept", 0, 0)])

    (first,) = readings(fake_openai)
    assert "### Priya Shah <priya@northwind.com>, last in touch 2026-10-07" in first
    assert "- `t-pricing` in dana@example.com · “Pricing” · 1 of their messages" in first
    quiet()
    assert len(readings(fake_openai)) == 1
    assert rpc.call("rolodex.pages")["first_fill"]["done"] is True


def test_someone_not_read_whole_waits_and_is_handed_again_then_not_kept_ticks_them_off(
    rpc: Rpc,
    browser: TestClient,
    fake_google: FakeGoogle,
    fake_openai: FakeOpenAI,
    clock: MovableClock,
) -> None:
    mail_from_priya(fake_google)
    fake_openai.reply("Couldn't get to Priya.")
    connect_google(rpc, browser, fake_google, "dana@example.com")
    wait_until(lambda: to_read() == [("priya@northwind.com", None, 1, 0)])
    quiet()
    assert ended("first_fill") == ["completed"]

    fake_openai.reply(READ_PRIYA)
    fake_openai.reply(log_heading("priya@northwind.com: an airline's help desk", kind="not kept"))
    fake_openai.reply("Read Priya: not kept.")
    clock.now = datetime(2026, 10, 10, 3, 1, tzinfo=UTC)

    wait_until(lambda: to_read() == [("priya@northwind.com", "not_kept", 0, 0)])
    assert "### Priya Shah" in readings(fake_openai)[-1]


def test_a_persons_page_gets_the_touches_code_keeps_from_their_mail_and_meetings(
    rpc: Rpc, browser: TestClient, fake_google: FakeGoogle, fake_openai: FakeOpenAI
) -> None:
    mail_from_priya(fake_google)
    fake_google.calendar("dana@example.com").add(
        *(
            Event(
                f"sync{week}",
                "Northwind sync",
                datetime(2026, 9, 1 + 7 * week, 15, 0, tzinfo=UTC),
                datetime(2026, 9, 1 + 7 * week, 16, 0, tzinfo=UTC),
                attendees=[("priya@northwind.com", "accepted"), ("dana@example.com", "accepted")],
            )
            for week in range(3)
        )
    )
    fake_openai.reply(READ_PRIYA)
    written = PRIYA_PAGE + "\n## Touches from mail and calendar\n\n- 1999-01-01 · made up\n"
    fake_openai.reply(
        ToolCall(
            "UpdateRolodex",
            {
                "action": "write",
                "files": [{"path": "people/priya-shah.md", "text": written}],
                "why": "first fill",
            },
        )
    )
    fake_openai.reply("Read Priya.")

    connect_google(rpc, browser, fake_google, "dana@example.com")

    touches = (
        "## Touches from mail and calendar\n\n"
        "- 2026-10-07 · email · “Pricing” · 1 message, last from Priya Shah · dana@example.com\n"
        "- 2026-09-15 · meeting · “Northwind sync” · 3 times, 2026-09-01 → 2026-09-15\n"
    )
    wait_until(lambda: _page_text("people/priya-shah.md").endswith(touches))
    assert "made up" not in _page_text("people/priya-shah.md")


def _page_text(path: str) -> str:
    page = read(path)
    return page.text if page else ""


def test_the_nights_reading_is_handed_the_people_new_that_day_never_the_users_chats(
    rpc: Rpc,
    browser: TestClient,
    fake_google: FakeGoogle,
    fake_openai: FakeOpenAI,
    clock: MovableClock,
) -> None:
    config.save_rep_timezone("UTC")
    connect_google(rpc, browser, fake_google, "dana@example.com")
    wait_until(lambda: rpc.call("rolodex.pages")["first_fill"]["done"] is True)
    with closing(connect()) as database:
        create_session(
            database, "chat-priya", source="chat", model="m", now=clock().timestamp() + 60
        )
        create_session(
            database,
            "reading-own",
            source="job",
            model="m",
            now=clock().timestamp() + 60,
            surface="rolodex",
        )
    mail_from_priya(fake_google, datetime(2026, 10, 9, 12, 0, tzinfo=UTC))
    fake_openai.reply(READ_PRIYA)
    fake_openai.reply(
        ToolCall(
            "UpdateRolodex",
            {
                "action": "write",
                "files": [{"path": "people/priya-shah.md", "text": PRIYA_PAGE}],
                "why": "reading",
            },
        )
    )
    fake_openai.reply("Read tonight.")

    clock.now = datetime(2026, 10, 9, 21, 0, tzinfo=UTC)

    wait_until(lambda: to_read() == [("priya@northwind.com", "kept", 0, 0)])
    night = readings(fake_openai)[-1]
    assert "The day's reading" in night and "### Priya Shah <priya@northwind.com>" in night
    # The user's chats are the memory upkeep's to read (test_memory_rolodex_handovers_chat.py).
    assert "chat-priya" not in night and "reading-own" not in night
    assert ended("first_fill") == []


def test_an_older_not_kept_heading_settles_no_one_a_later_reading_left_undecided(
    rpc: Rpc, browser: TestClient, fake_google: FakeGoogle, fake_openai: FakeOpenAI
) -> None:
    ensure_folder()
    rolodex_log.add("not kept", "priya@northwind.com: a vendor", at="2026-09-01 10:00")
    mail_from_priya(fake_google)
    fake_openai.reply(READ_PRIYA)
    fake_openai.reply("Read Priya but decided nothing.")

    connect_google(rpc, browser, fake_google, "dana@example.com")

    wait_until(lambda: to_read() == [("priya@northwind.com", None, 1, 0)])
