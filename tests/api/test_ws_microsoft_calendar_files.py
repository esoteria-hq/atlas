"""Microsoft calendar, files and contacts in chat: the same tools and cards as Google's, spanning
both providers together."""

import base64
import json
from contextlib import closing
from datetime import UTC, datetime
from typing import Any

import pytest
from fastapi.testclient import TestClient

from atlas import config
from atlas.store.db import connect as open_database
from tests.api.google_accounts import connect_google, connect_microsoft
from tests.api.rpc import Rpc
from tests.api.tool_results import result_item
from tests.fakes.documents import docx_with, pdf_with
from tests.fakes.fake_google import FakeGoogle
from tests.fakes.fake_microsoft import FakeMicrosoft, MsPerson, OneDriveFile
from tests.fakes.fake_openai import FakeOpenAI, ToolCall
from tests.fakes.google_calendar import Event
from tests.fakes.outlook_calendar import OutlookEvent

type Json = dict[str, Any]

OUTLOOK = "rowan@contoso.com"


def utc(day: int, hour: int, minute: int = 0) -> datetime:
    return datetime(2026, 10, day, hour, minute, tzinfo=UTC)


@pytest.fixture(autouse=True)
def connected(rpc: Rpc, browser: TestClient, fake_microsoft: FakeMicrosoft) -> str:
    config.save_rep_timezone("America/New_York")
    return connect_microsoft(rpc, browser, fake_microsoft, OUTLOOK)


def run_tool(
    fake_openai: FakeOpenAI, rpc: Rpc, name: str, arguments: Json
) -> tuple[Json, list[Json]]:
    fake_openai.reply(ToolCall(name, arguments, call_id="call-1"))
    fake_openai.reply("Done.")
    session_id = rpc.call("session.create")["session_id"]
    events = rpc.submit(session_id, "Check Outlook")
    item = result_item(fake_openai, "call-1")
    result = json.loads(item["output"])
    if "approval_id" in result:
        from tests.api.action_decisions import commit
        from tests.api.action_decisions import result as reviewed_result

        result = reviewed_result(commit(fake_openai, rpc, events))
    return result, events


def card_of(events: list[Json]) -> Json:
    return next(e for e in events if e["type"] == "approval.request")["payload"]["card"]


def approve(rpc: Rpc, card: Json) -> Json:
    rpc.call("approval.decide", {"approval_id": card["id"], "decision": "approve"})
    while True:
        event = rpc.event()
        status = event["payload"].get("card", {}).get("status")
        if event["type"] == "approval.update" and status not in ("pending", "sending"):
            return event["payload"]["card"]


def acme_call() -> OutlookEvent:
    return OutlookEvent(
        "ev-1",
        "Acme call",
        utc(9, 18),
        utc(9, 18, 30),
        attendees=[(OUTLOOK, "organizer"), ("raj@acme.com", "accepted")],
        organizer=OUTLOOK,
        location="Teams",
        join_url="https://teams.microsoft.com/l/meetup-join/1",
    )


def test_outlook_events_and_google_events_list_together_in_the_reps_timezone(
    fake_openai: FakeOpenAI,
    rpc: Rpc,
    browser: TestClient,
    fake_google: FakeGoogle,
    fake_microsoft: FakeMicrosoft,
) -> None:
    connect_google(rpc, browser, fake_google, "rowan@example.com")
    fake_microsoft.calendar(OUTLOOK).add(acme_call())
    fake_google.calendar("rowan@example.com").add(
        Event("g1", "Standup", utc(9, 14), utc(9, 14, 15))
    )

    result, _ = run_tool(
        fake_openai, rpc, "ListCalendarEvents", {"start": "2026-10-09", "end": "2026-10-10"}
    )

    assert [(e["account"], e["title"]) for e in result["events"]] == [
        ("rowan@example.com", "Standup"),
        (OUTLOOK, "Acme call"),
    ]
    outlook = result["events"][1]
    assert (outlook["start"], outlook["end"]) == (
        "2026-10-09T14:00:00-04:00",
        "2026-10-09T14:30:00-04:00",
    )
    assert outlook["meeting_link"] == "https://teams.microsoft.com/l/meetup-join/1"
    assert outlook["attendees"] == [
        {"email": OUTLOOK, "response": "accepted"},
        {"email": "raj@acme.com", "response": "accepted"},
    ]


def test_an_outlook_calendar_with_more_events_than_atlas_lists_says_some_are_missing(
    fake_openai: FakeOpenAI, rpc: Rpc, fake_microsoft: FakeMicrosoft
) -> None:
    fake_microsoft.calendar(OUTLOOK).add(
        *(OutlookEvent(f"ev-{n}", "Slot", utc(9, 18, n % 60), utc(9, 19)) for n in range(251))
    )

    fake_openai.reply(
        ToolCall("ListCalendarEvents", {"start": "2026-10-09", "end": "2026-10-10"}, call_id="list")
    )
    fake_openai.reply("Done.")
    rpc.submit(rpc.call("session.create")["session_id"], "What's on Friday?")

    with closing(open_database()) as database:
        (stored,) = database.execute(
            "SELECT content FROM messages WHERE tool_call_id='list'"
        ).fetchone()
    result = json.loads(stored)

    assert len(result["events"]) == 250
    assert result["note"].startswith(f"{OUTLOOK} had more events in this window")


def test_outlook_free_time_uses_microsofts_free_busy(
    fake_openai: FakeOpenAI, rpc: Rpc, fake_microsoft: FakeMicrosoft
) -> None:
    fake_microsoft.calendar(OUTLOOK).add(acme_call())
    fake_microsoft.busy("raj@acme.com", [(utc(9, 19), utc(9, 20))])

    result, _ = run_tool(
        fake_openai,
        rpc,
        "FindFreeTime",
        {
            "start": "2026-10-09T13:00:00",
            "end": "2026-10-09T17:00:00",
            "attendees": ["raj@acme.com", "hidden@acme.com"],
        },
    )

    assert result["free"] == [
        {"start": "2026-10-09T13:00:00-04:00", "end": "2026-10-09T14:00:00-04:00"},
        {"start": "2026-10-09T14:30:00-04:00", "end": "2026-10-09T15:00:00-04:00"},
        {"start": "2026-10-09T16:00:00-04:00", "end": "2026-10-09T17:00:00-04:00"},
    ]
    assert result["not_visible"] == ["hidden@acme.com"]


def test_outlook_free_time_counts_working_elsewhere_as_free(
    fake_openai: FakeOpenAI, rpc: Rpc, fake_microsoft: FakeMicrosoft
) -> None:
    fake_microsoft.busy("raj@acme.com", [(utc(9, 17), utc(9, 19))], status="workingElsewhere")
    fake_microsoft.busy("raj@acme.com", [(utc(9, 19), utc(9, 20))], status="tentative")

    result, _ = run_tool(
        fake_openai,
        rpc,
        "FindFreeTime",
        {
            "start": "2026-10-09T13:00:00",
            "end": "2026-10-09T17:00:00",
            "attendees": ["raj@acme.com"],
        },
    )

    assert result["free"] == [
        {"start": "2026-10-09T13:00:00-04:00", "end": "2026-10-09T15:00:00-04:00"},
        {"start": "2026-10-09T16:00:00-04:00", "end": "2026-10-09T17:00:00-04:00"},
    ]


def test_outlook_free_time_for_many_guests_over_months_is_asked_in_parts(
    fake_openai: FakeOpenAI, rpc: Rpc, fake_microsoft: FakeMicrosoft
) -> None:
    guests = [f"guest{n}@acme.com" for n in range(25)]
    for guest in guests[1:-1]:
        fake_microsoft.busy(guest, [])
    fake_microsoft.busy(guests[0], [(utc(12, 0), datetime(2026, 12, 30, 15, tzinfo=UTC))])
    fake_microsoft.busy(
        guests[-1], [(datetime(2026, 12, 30, 16, tzinfo=UTC), datetime(2027, 1, 1, tzinfo=UTC))]
    )

    result, _ = run_tool(
        fake_openai,
        rpc,
        "FindFreeTime",
        {
            "start": "2026-10-12T00:00:00",
            "end": "2026-12-31T00:00:00",
            "attendees": guests,
            "working_hours": False,
        },
    )

    assert result["free"] == [
        {"start": "2026-12-30T10:00:00-05:00", "end": "2026-12-30T11:00:00-05:00"}
    ]
    assert "not_visible" not in result


def test_a_guest_whose_schedule_fails_in_one_part_of_the_window_is_not_visible(
    fake_openai: FakeOpenAI, rpc: Rpc, fake_microsoft: FakeMicrosoft
) -> None:
    fake_microsoft.busy("raj@acme.com", [(utc(12, 14), utc(12, 15))])
    fake_microsoft.schedule_fails("raj@acme.com", times=1)

    result, _ = run_tool(
        fake_openai,
        rpc,
        "FindFreeTime",
        {
            "start": "2026-10-12T00:00:00",
            "end": "2026-12-31T00:00:00",
            "attendees": ["raj@acme.com"],
            "working_hours": False,
        },
    )

    assert result["not_visible"] == ["raj@acme.com"]
    assert result["free"][0] == {
        "start": "2026-10-12T00:00:00-04:00",
        "end": "2026-12-31T00:00:00-05:00",
    }


def test_free_time_names_the_reps_own_outlook_schedule_when_it_fails(
    fake_openai: FakeOpenAI, rpc: Rpc, fake_microsoft: FakeMicrosoft
) -> None:
    fake_microsoft.calendar(OUTLOOK).add(acme_call())
    fake_microsoft.schedule_fails(OUTLOOK, times=1)

    result, _ = run_tool(
        fake_openai,
        rpc,
        "FindFreeTime",
        {"start": "2026-10-09T13:00:00", "end": "2026-10-09T17:00:00"},
    )

    assert result["problems"] == [
        f"{OUTLOOK}: your calendar: Microsoft couldn't say when it is busy, so these free times"
        " may overlap its events."
    ]


def test_an_outlook_invite_executes_when_requested_then_is_sent(
    fake_openai: FakeOpenAI, rpc: Rpc, fake_microsoft: FakeMicrosoft
) -> None:
    _, _events = run_tool(
        fake_openai,
        rpc,
        "EditCalendarEvent",
        {
            "action": "create",
            "title": "Renewal",
            "start": "2026-10-13T15:00:00",
            "end": "2026-10-13T15:30:00",
            "attendees": ["raj@acme.com"],
            "add_meet": True,
        },
    )

    [(how, _, body)] = fake_microsoft.calendar(OUTLOOK).changes
    assert how == "POST"
    assert body["subject"] == "Renewal"
    assert body["start"] == {"dateTime": "2026-10-13T15:00:00", "timeZone": "America/New_York"}
    assert body["attendees"] == [{"emailAddress": {"address": "raj@acme.com"}, "type": "required"}]
    assert body["onlineMeetingProvider"] == "teamsForBusiness"


def test_an_outlook_event_is_made_in_a_zone_microsoft_takes_that_keeps_the_reps_clock(
    fake_openai: FakeOpenAI, rpc: Rpc, fake_microsoft: FakeMicrosoft
) -> None:
    # Microsoft names no Madrid; Berlin keeps its clock in winter and summer.
    config.save_rep_timezone("Europe/Madrid")

    run_tool(
        fake_openai,
        rpc,
        "EditCalendarEvent",
        {
            "action": "create",
            "title": "Focus",
            "start": "2026-10-13T15:00:00",
            "end": "2026-10-13T16:00:00",
        },
    )

    [(_, _, body)] = fake_microsoft.calendar(OUTLOOK).changes
    assert body["start"] == {"dateTime": "2026-10-13T15:00:00", "timeZone": "Europe/Berlin"}


def test_an_outlook_event_is_made_in_utc_where_no_zone_microsoft_takes_keeps_the_reps_clock(
    fake_openai: FakeOpenAI, rpc: Rpc, fake_microsoft: FakeMicrosoft
) -> None:
    config.save_rep_timezone("Australia/Lord_Howe")

    run_tool(
        fake_openai,
        rpc,
        "EditCalendarEvent",
        {
            "action": "create",
            "title": "Focus",
            "start": "2026-10-13T15:00:00",
            "end": "2026-10-13T16:00:00",
        },
    )

    [(_, _, body)] = fake_microsoft.calendar(OUTLOOK).changes
    assert body["start"] == {"dateTime": "2026-10-13T04:00:00", "timeZone": "UTC"}


def test_outlook_private_time_is_applied_without_an_approval_card(
    fake_openai: FakeOpenAI, rpc: Rpc, fake_microsoft: FakeMicrosoft
) -> None:
    result, events = run_tool(
        fake_openai,
        rpc,
        "EditCalendarEvent",
        {
            "action": "create",
            "title": "Focus",
            "start": "2026-10-13T09:00:00",
            "end": "2026-10-13T10:00:00",
        },
    )

    assert "approval.request" not in [e["type"] for e in events]
    assert result["message"].startswith("Completed: Add Focus")
    assert [how for how, _, _ in fake_microsoft.calendar(OUTLOOK).changes] == ["POST"]


def test_moving_and_cancelling_an_outlook_meeting_execute_when_requested(
    fake_openai: FakeOpenAI, rpc: Rpc, fake_microsoft: FakeMicrosoft
) -> None:
    fake_microsoft.calendar(OUTLOOK).add(acme_call())

    _, _moved = run_tool(
        fake_openai,
        rpc,
        "EditCalendarEvent",
        {
            "action": "update",
            "event_id": "ev-1",
            "start": "2026-10-12T10:00:00",
            "end": "2026-10-12T10:30:00",
        },
    )
    _, _cancelled = run_tool(
        fake_openai, rpc, "EditCalendarEvent", {"action": "cancel", "event_id": "ev-1"}
    )

    changes = fake_microsoft.calendar(OUTLOOK).changes
    assert [(how, event_id) for how, event_id, _ in changes] == [
        ("PATCH", "ev-1"),
        ("cancel", "ev-1"),
    ]
    assert changes[0][2]["start"] == {
        "dateTime": "2026-10-12T10:00:00",
        "timeZone": "America/New_York",
    }
    assert "attendees" not in changes[0][2]


def test_cancelling_an_outlook_meeting_someone_else_organized_declines_it(
    fake_openai: FakeOpenAI, rpc: Rpc, fake_microsoft: FakeMicrosoft
) -> None:
    invite = acme_call()
    invite.organizer = "raj@acme.com"
    invite.attendees = [("raj@acme.com", "organizer"), (OUTLOOK, "accepted")]
    fake_microsoft.calendar(OUTLOOK).add(invite)

    result, _ = run_tool(
        fake_openai, rpc, "EditCalendarEvent", {"action": "cancel", "event_id": "ev-1"}
    )

    assert result["message"] == "Done: Decline Acme call, Fri Oct 9, 2:00 PM EDT, from raj@acme.com"
    assert fake_microsoft.calendar(OUTLOOK).changes == [("decline", "ev-1", {"sendResponse": True})]


def test_moving_an_outlook_meeting_by_its_start_alone_keeps_its_length(
    fake_openai: FakeOpenAI, rpc: Rpc, fake_microsoft: FakeMicrosoft
) -> None:
    fake_microsoft.calendar(OUTLOOK).add(acme_call())

    run_tool(
        fake_openai,
        rpc,
        "EditCalendarEvent",
        {"action": "update", "event_id": "ev-1", "start": "2026-10-12T10:00:00"},
    )

    [(how, _, body)] = fake_microsoft.calendar(OUTLOOK).changes
    assert how == "PATCH"
    assert body["start"] == {"dateTime": "2026-10-12T10:00:00", "timeZone": "America/New_York"}
    assert body["end"] == {"dateTime": "2026-10-12T10:30:00", "timeZone": "America/New_York"}


def test_answering_an_outlook_invite_executes_when_requested(
    fake_openai: FakeOpenAI, rpc: Rpc, fake_microsoft: FakeMicrosoft
) -> None:
    invite = acme_call()
    invite.organizer = "raj@acme.com"
    invite.attendees = [("raj@acme.com", "organizer"), (OUTLOOK, "notResponded")]
    fake_microsoft.calendar(OUTLOOK).add(invite)

    _, _events = run_tool(
        fake_openai,
        rpc,
        "EditCalendarEvent",
        {"action": "respond", "event_id": "ev-1", "response": "tentative"},
    )

    assert fake_microsoft.calendar(OUTLOOK).changes == [
        ("tentativelyAccept", "ev-1", {"sendResponse": True})
    ]


def test_onedrive_and_sharepoint_files_are_found_and_read(
    fake_openai: FakeOpenAI, rpc: Rpc, fake_microsoft: FakeMicrosoft
) -> None:
    fake_microsoft.drive(OUTLOOK).add(
        OneDriveFile("i1", "Renewal terms.docx", docx_with("Renewal at $38 per seat")),
        OneDriveFile("i2", "Notes.pdf", pdf_with("Notes"), modified="2026-10-01T00:00:00Z"),
    )

    found, _ = run_tool(
        fake_openai,
        rpc,
        "SearchConnectedFiles",
        {"words": "renewal", "name": "terms", "type": "document"},
    )
    read, _ = run_tool(
        fake_openai,
        rpc,
        "ReadConnectedFile",
        {"account": OUTLOOK, "file_id": found["files"][0]["file_id"]},
    )

    assert fake_microsoft.drive(OUTLOOK).queries == [
        'renewal filename:"terms" (filetype:docx OR filetype:doc)'
    ]
    assert [(f["name"], f["type"], f["file_id"]) for f in found["files"]] == [
        ("Renewal terms.docx", "Word", "drive-1/i1")
    ]
    assert "Renewal at $38 per seat" in read["text"]


def test_a_onedrive_search_by_kind_finds_matches_past_the_first_best(
    fake_openai: FakeOpenAI, rpc: Rpc, fake_microsoft: FakeMicrosoft
) -> None:
    fake_microsoft.drive(OUTLOOK).add(
        *(OneDriveFile(f"w{n}", f"Renewal {n}.docx") for n in range(30)),
        OneDriveFile("p1", "Renewal quote.pdf"),
    )

    found, _ = run_tool(
        fake_openai, rpc, "SearchConnectedFiles", {"words": "renewal", "type": "pdf"}
    )

    assert [f["name"] for f in found["files"]] == ["Renewal quote.pdf"]


def test_onedrive_files_without_words_are_the_newest(
    fake_openai: FakeOpenAI, rpc: Rpc, fake_microsoft: FakeMicrosoft
) -> None:
    fake_microsoft.drive(OUTLOOK).add(
        *(
            OneDriveFile(f"w{n}", f"Old {n}.docx", modified="2026-01-01T00:00:00Z")
            for n in range(30)
        ),
        OneDriveFile("new", "Newest.docx", modified="2026-10-11T00:00:00Z"),
    )

    found, _ = run_tool(fake_openai, rpc, "SearchConnectedFiles", {"type": "document"})

    assert found["files"][0]["name"] == "Newest.docx"


def test_onedrive_folders_are_found_as_folders(
    fake_openai: FakeOpenAI, rpc: Rpc, fake_microsoft: FakeMicrosoft
) -> None:
    fake_microsoft.drive(OUTLOOK).add(
        OneDriveFile("f1", "Acme deals", folder=True), OneDriveFile("i1", "Acme deals.docx")
    )

    found, _ = run_tool(
        fake_openai, rpc, "SearchConnectedFiles", {"name": "Acme", "type": "folder"}
    )

    assert [(f["name"], f["type"]) for f in found["files"]] == [("Acme deals", "folder")]


def test_an_outlook_email_can_carry_a_onedrive_file(
    fake_openai: FakeOpenAI, rpc: Rpc, fake_microsoft: FakeMicrosoft
) -> None:
    terms = pdf_with("Terms")
    fake_microsoft.drive(OUTLOOK).add(OneDriveFile("i1", "Terms.pdf", terms))

    _result, _events = run_tool(
        fake_openai,
        rpc,
        "email_send",
        {
            "account": OUTLOOK,
            "to": ["raj@acme.com"],
            "subject": "Terms",
            "body": "Attached.",
            "attachments": [{"file_id": "drive-1/i1"}],
        },
    )

    [sent] = fake_microsoft.mailbox(OUTLOOK).sent
    [attached] = sent.attachments
    assert attached["name"] == "Terms.pdf"
    assert attached["contentType"] == "application/pdf"


def email_raj_a_file(fake_openai: FakeOpenAI, rpc: Rpc) -> Json:
    result, _events = run_tool(
        fake_openai,
        rpc,
        "email_send",
        {
            "account": OUTLOOK,
            "to": ["raj@acme.com"],
            "subject": "Deck",
            "body": "Attached.",
            "attachments": [{"file_id": "drive-1/i1"}],
        },
    )
    return {
        "status": result.get("status", "failed" if result.get("error") else "sent"),
        "problem": result.get("error"),
    }


def test_a_file_over_3_mb_goes_out_through_outlook_in_pieces(
    fake_openai: FakeOpenAI, rpc: Rpc, fake_microsoft: FakeMicrosoft
) -> None:
    deck = bytes(range(256)) * (5 * 1024 * 4)
    fake_microsoft.drive(OUTLOOK).add(OneDriveFile("i1", "Deck.pptx", deck))

    settled = email_raj_a_file(fake_openai, rpc)

    assert settled["status"] == "sent"
    [sent] = fake_microsoft.mailbox(OUTLOOK).sent
    [attached] = sent.attachments
    assert attached["name"] == "Deck.pptx"
    assert base64.b64decode(attached["contentBytes"]) == deck
    pieces = [r for r in fake_microsoft.requests if r.method == "PUT"]
    assert len(pieces) == 2


def test_an_upload_address_off_microsofts_hosts_is_never_sent_the_file(
    fake_openai: FakeOpenAI, rpc: Rpc, fake_microsoft: FakeMicrosoft
) -> None:
    fake_microsoft.drive(OUTLOOK).add(OneDriveFile("i1", "Deck.pptx", b"x" * (4 * 1024 * 1024)))
    fake_microsoft.upload_host = "uploads.example.net"

    settled = email_raj_a_file(fake_openai, rpc)

    assert settled == {
        "status": "failed",
        "problem": "Microsoft gave Atlas an upload address it doesn't trust.",
    }
    assert [r for r in fake_microsoft.requests if r.method == "PUT"] == []


def test_attachments_over_one_emails_limit_are_refused_before_any_card(
    fake_openai: FakeOpenAI, rpc: Rpc, fake_microsoft: FakeMicrosoft
) -> None:
    fake_microsoft.drive(OUTLOOK).add(OneDriveFile("i1", "Video.mp4", b"x" * (25 * 1024 * 1024)))

    settled = email_raj_a_file(fake_openai, rpc)

    assert settled == {
        "status": "failed",
        "problem": "Video.mp4 is 25 MB, too big for one email (24 MB at most in all). Offer to"
        " put it in the user's Drive with UploadFile and send the link in the email"
        " instead.",
    }
    assert fake_microsoft.mailbox(OUTLOOK).drafts == {}
    assert not any(r.url.path.endswith("/content") for r in fake_microsoft.requests)


def test_contacts_find_uses_microsofts_people(
    fake_openai: FakeOpenAI, rpc: Rpc, fake_microsoft: FakeMicrosoft
) -> None:
    fake_microsoft.people(OUTLOOK).extend(
        [
            MsPerson("Raj Mehta", ["raj@acme.com"], ["+1 555 0101"], "Acme", "VP Sales"),
            MsPerson("Raj Iyer", ["raj@contoso.com"], subclass="OrganizationUser"),
            MsPerson("Priya", ["priya@acme.com"]),
        ]
    )

    result, _ = run_tool(fake_openai, rpc, "FindContacts", {"query": "raj"})

    assert [(c["name"], c["source"], c["organization"]) for c in result["contacts"]] == [
        ("Raj Mehta", "contacts", "Acme"),
        ("Raj Iyer", "directory", ""),
    ]


def test_responding_to_an_event_without_an_organizer_does_not_notify_or_trail_from(
    fake_openai: FakeOpenAI, rpc: Rpc, fake_microsoft: FakeMicrosoft
) -> None:
    from atlas.store.approvals import cards_of_call
    from atlas.store.db import connect

    fake_microsoft.calendar(OUTLOOK).add(
        OutlookEvent(
            "e-blank-org",
            "Team sync",
            utc(9, 18),
            utc(9, 18, 30),
            organizer="",
            attendees=[(OUTLOOK, "notResponded")],
        )
    )
    fake_openai.reply(
        ToolCall(
            "EditCalendarEvent",
            {"action": "respond", "event_id": "e-blank-org", "response": "accepted"},
            call_id="call-1",
        )
    )
    fake_openai.reply("Done.")
    session_id = rpc.call("session.create")["session_id"]

    rpc.submit(session_id, "Accept Team sync")

    with connect() as database:
        [card] = cards_of_call(database, session_id, "call-1")
    assert card.payload["notify"] is False
    assert card.summary == "Accept Team sync"
