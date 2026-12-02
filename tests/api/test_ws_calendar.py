"""Google Calendar in chat: what's on, free time, and changes; a change telling anyone besides the
user goes once Auto Review lets it, and waits on its card when it holds it."""

import json
import re
from contextlib import closing
from datetime import UTC, datetime
from typing import Any

import pytest
from fastapi.testclient import TestClient

from atlas import config
from atlas.integrations.google import PRODUCTS
from atlas.store.db import connect
from tests.api.google_accounts import connect_google, sign_in
from tests.api.rpc import Rpc
from tests.api.tool_results import result_item
from tests.fakes.fake_google import FakeGoogle
from tests.fakes.fake_openai import FakeOpenAI, ToolCall
from tests.fakes.google_calendar import Event
from tests.fakes.reviewer import hold_what_reaches_people
from tests.left_out_pages import left_out

type Json = dict[str, Any]

REP = "vivek@esoteria.ai"


def utc(day: int, hour: int, minute: int = 0) -> datetime:
    return datetime(2026, 10, day, hour, minute, tzinfo=UTC)


@pytest.fixture(autouse=True)
def connected(rpc: Rpc, browser: TestClient, fake_google: FakeGoogle) -> str:
    config.save_rep_timezone("America/New_York")
    return connect_google(rpc, browser, fake_google, REP)


def run_tool(
    fake_openai: FakeOpenAI, rpc: Rpc, name: str, arguments: Json
) -> tuple[Json, list[Json]]:
    """A chat run in which the model calls `name` once: its output and the run's events."""
    fake_openai.reply(ToolCall(name, arguments, call_id="call-1"))
    fake_openai.reply("Done.")
    session_id = rpc.call("session.create")["session_id"]
    events = rpc.submit(session_id, "Check my calendar")
    item = result_item(fake_openai, "call-1")
    result = json.loads(item["output"])
    if "approval_id" in result:
        from tests.api.action_decisions import commit
        from tests.api.action_decisions import result as reviewed_result

        result = reviewed_result(commit(fake_openai, rpc, events))
    return result, events


def approve(rpc: Rpc, card: Json, edits: Json | None = None) -> Json:
    params: Json = {"approval_id": card["id"], "decision": "approve"}
    if edits:
        params["edits"] = edits
    rpc.call("approval.decide", params)
    while True:
        event = rpc.event()
        if event["type"] == "approval.update" and event["payload"]["card"]["status"] not in (
            "pending",
            "sending",
        ):
            return event["payload"]["card"]


def card_of(events: list[Json]) -> Json | None:
    return next((e["payload"]["card"] for e in events if e["type"] == "approval.request"), None)


def acme_call(**changes: Any) -> Event:
    event = Event(
        "e1",
        "Acme call",
        utc(9, 18),
        utc(9, 18, 30),
        attendees=[(REP, "accepted"), ("priya@acme.com", "accepted")],
        location="Zoom",
        meet_link="https://meet.google.com/abc",
    )
    for name, value in changes.items():
        setattr(event, name, value)
    return event


def test_calendar_events_lists_the_days_events_in_the_reps_timezone(
    fake_openai: FakeOpenAI, rpc: Rpc, fake_google: FakeGoogle
) -> None:
    fake_google.calendar(REP).add(acme_call(), Event("e2", "Next week", utc(16, 14), utc(16, 15)))

    result, _ = run_tool(
        fake_openai, rpc, "ListCalendarEvents", {"start": "2026-10-09", "end": "2026-10-10"}
    )

    assert result["events"] == [
        {
            "account": REP,
            "calendar_id": REP,
            "event_id": "e1",
            "title": "Acme call",
            "start": "2026-10-09T14:00:00-04:00",
            "end": "2026-10-09T14:30:00-04:00",
            "all_day": False,
            "location": "Zoom",
            "meeting_link": "https://meet.google.com/abc",
            "organizer": REP,
            "attendees": [
                {"email": REP, "response": "accepted"},
                {"email": "priya@acme.com", "response": "accepted"},
            ],
        }
    ]
    assert result["message"] == "Found 1 event."
    # Each day named with its weekday, so the model never works one out (ESO-282).
    assert result["weekdays"] == {"2026-10-09": "Friday"}


def test_a_long_listing_reaches_the_model_as_its_start_and_where_the_whole_is_saved(
    fake_openai: FakeOpenAI, rpc: Rpc, fake_google: FakeGoogle
) -> None:
    # Grok Bot writes a connector result over 40,000 bytes to a file and sends its path, size and
    # lines (sand-eval-runner.cjs:414909-414938); live 2026-11-05..10 listings up to 79K went
    # whole and were sent again every step.
    fake_google.calendar(REP).add(  # allow-word: rep - the file's account constant
        *(
            Event(
                f"e{n}",
                "Board review" if n == 75 else "Slot",
                utc(9, 10 + n // 60, n % 60),
                utc(9, 23),
            )
            for n in range(150)
        )
    )
    session_id = rpc.call("session.create")["session_id"]
    fake_openai.reply(
        ToolCall("ListCalendarEvents", {"start": "2026-10-09", "end": "2026-10-10"}, call_id="list")
    )
    fake_openai.reply("Done.")
    rpc.submit(session_id, "What's on Friday?")

    with closing(connect()) as database:
        (whole,) = database.execute(
            "SELECT content FROM messages WHERE session_id=? AND tool_call_id='list'", (session_id,)
        ).fetchone()
    sent = result_item(fake_openai, "list")["output"]
    assert 40_000 < len(whole.encode()) < 80_000
    assert len(sent.encode()) <= 40_000
    assert sent.startswith("[Saved result") and "Board review" not in sent
    header = sent.split("]")[0]
    assert " lines." in header and "Read with offset " in header
    path = re.search(r"saved/[a-z0-9-]+\.txt", header)
    assert path is not None

    fake_openai.reply(
        ToolCall("SearchFiles", {"pattern": "Board review", "path": path[0]}, call_id="find")
    )
    fake_openai.reply("Done.")
    rpc.submit(session_id, "Is the board review in there?")
    assert "Board review" in result_item(fake_openai, "find")["output"]


def test_a_calendar_with_more_events_than_atlas_lists_says_some_are_missing(
    fake_openai: FakeOpenAI, rpc: Rpc, fake_google: FakeGoogle
) -> None:
    fake_google.calendar(REP).add(
        *(Event(f"e{n}", "Slot", utc(9, 14, n % 60), utc(9, 15)) for n in range(251))
    )
    fake_openai.reply(
        ToolCall("ListCalendarEvents", {"start": "2026-10-09", "end": "2026-10-10"}, call_id="list")
    )
    fake_openai.reply("Done.")
    rpc.submit(rpc.call("session.create")["session_id"], "What's on Friday?")

    # Over 40,000 bytes, the model gets its start and where the whole is saved; the whole says it.
    with closing(connect()) as database:
        (stored,) = database.execute(
            "SELECT content FROM messages WHERE tool_call_id='list'"
        ).fetchone()
    result = json.loads(stored)

    assert len(result["events"]) == 250
    assert result["note"] == (
        "vivek@esoteria.ai had more events in this window than Atlas lists at once (250 a"
        " calendar), so some are missing: ask for a shorter window to see them all."
    )


def test_with_no_range_calendar_events_shows_the_rest_of_today(
    fake_openai: FakeOpenAI, rpc: Rpc, fake_google: FakeGoogle
) -> None:
    fake_google.calendar(REP).add(acme_call(), Event("e2", "Tomorrow", utc(10, 14), utc(10, 15)))

    result, _ = run_tool(fake_openai, rpc, "ListCalendarEvents", {})

    assert [event["title"] for event in result["events"]] == ["Acme call"]


TEAM = "team@group.calendar.google.com"


def lists_others_calendars(fake_google: FakeGoogle) -> None:
    """The rep's list holds a coworker's calendar they may only read, then their team's, which
    they write to and Google gives on the list's second page."""
    fake_google.calendar(REP).lists("dana@esoteria.ai", "Dana", "reader")
    fake_google.calendar(REP).lists(TEAM, "Team", "writer")
    fake_google.calendar("dana@esoteria.ai").add(Event("d1", "Dana's 1:1", utc(9, 17), utc(9, 18)))
    fake_google.calendar(TEAM).add(Event("t1", "Team planning", utc(9, 19), utc(9, 20)))


def test_events_come_from_the_calendars_the_rep_owns_or_writes_to(
    fake_openai: FakeOpenAI, rpc: Rpc, fake_google: FakeGoogle
) -> None:
    fake_google.calendar(REP).add(acme_call())
    lists_others_calendars(fake_google)

    result, _ = run_tool(
        fake_openai, rpc, "ListCalendarEvents", {"start": "2026-10-09", "end": "2026-10-10"}
    )

    shown = [(event["calendar_id"], event["title"]) for event in result["events"]]
    assert shown == [(REP, "Acme call"), (TEAM, "Team planning")]


def test_free_time_leaves_out_only_the_reps_own_busy_times(
    fake_openai: FakeOpenAI, rpc: Rpc, fake_google: FakeGoogle
) -> None:
    lists_others_calendars(fake_google)

    result, _ = run_tool(
        fake_openai,
        rpc,
        "FindFreeTime",
        {"start": "2026-10-09T12:00:00", "end": "2026-10-09T17:00:00"},
    )

    assert result["free"] == [
        {"start": "2026-10-09T12:00:00-04:00", "end": "2026-10-09T15:00:00-04:00"},
        {"start": "2026-10-09T16:00:00-04:00", "end": "2026-10-09T17:00:00-04:00"},
    ]
    assert result["weekdays"] == {"2026-10-09": "Friday"}


def test_a_calendar_that_fails_is_named_and_the_others_still_answer(
    fake_openai: FakeOpenAI, rpc: Rpc, fake_google: FakeGoogle
) -> None:
    fake_google.calendar(REP).add(acme_call())
    fake_google.calendar(REP).lists(TEAM, "Team", "writer", refused=500)

    result, _ = run_tool(
        fake_openai, rpc, "ListCalendarEvents", {"start": "2026-10-09", "end": "2026-10-10"}
    )

    assert [event["title"] for event in result["events"]] == ["Acme call"]
    assert result["problems"] == [f"{REP}: the calendar Team: Google answered with an error (500)."]


def test_free_time_names_a_calendar_whose_busy_times_google_couldnt_give(
    fake_openai: FakeOpenAI, rpc: Rpc, fake_google: FakeGoogle
) -> None:
    fake_google.calendar(REP).add(Event("e1", "Busy", utc(9, 17), utc(9, 18)))
    fake_google.calendar(REP).lists(TEAM, "Team", "writer", refused=500)
    fake_google.calendar(TEAM).add(Event("t1", "Team planning", utc(9, 19), utc(9, 20)))

    result, _ = run_tool(
        fake_openai,
        rpc,
        "FindFreeTime",
        {"start": "2026-10-09T12:00:00", "end": "2026-10-09T17:00:00"},
    )

    assert result["free"] == [
        {"start": "2026-10-09T12:00:00-04:00", "end": "2026-10-09T13:00:00-04:00"},
        {"start": "2026-10-09T14:00:00-04:00", "end": "2026-10-09T17:00:00-04:00"},
    ]
    assert result["problems"] == [
        f"{REP}: the calendar Team: Google couldn't say when it is busy (internalError), so these"
        " free times may overlap its events."
    ]


def test_free_time_leaves_out_the_reps_and_the_guests_busy_times(
    fake_openai: FakeOpenAI, rpc: Rpc, fake_google: FakeGoogle
) -> None:
    fake_google.calendar(REP).add(Event("e1", "Busy", utc(9, 17), utc(9, 18)))
    fake_google.busy("priya@acme.com", [(utc(9, 19), utc(9, 20))])

    result, _ = run_tool(
        fake_openai,
        rpc,
        "FindFreeTime",
        {
            "start": "2026-10-09T12:00:00",
            "end": "2026-10-09T17:00:00",
            "duration_minutes": 30,
            "attendees": ["priya@acme.com", "raj@acme.com"],
        },
    )

    assert result["free"] == [
        {"start": "2026-10-09T12:00:00-04:00", "end": "2026-10-09T13:00:00-04:00"},
        {"start": "2026-10-09T14:00:00-04:00", "end": "2026-10-09T15:00:00-04:00"},
        {"start": "2026-10-09T16:00:00-04:00", "end": "2026-10-09T17:00:00-04:00"},
    ]
    assert result["not_visible"] == ["raj@acme.com"]


def test_free_time_spans_the_whole_window_as_google_gives_no_working_hours(
    fake_openai: FakeOpenAI, rpc: Rpc
) -> None:
    result, _ = run_tool(
        fake_openai,
        rpc,
        "FindFreeTime",
        {"start": "2026-10-09T17:00:00", "end": "2026-10-10T10:00:00", "duration_minutes": 60},
    )

    # No fixed working day is guessed: the window asked for is the window searched.
    assert result["free"] == [
        {"start": "2026-10-09T17:00:00-04:00", "end": "2026-10-10T10:00:00-04:00"}
    ]
    assert result["note"] == (
        "The calendar gives no working hours, so these free times span the whole window asked"
        " for, nights and weekends included."
    )


def test_a_meeting_with_guests_nobody_asked_for_is_proposed_as_a_card_and_booked_on_approve(
    fake_openai: FakeOpenAI, rpc: Rpc, fake_google: FakeGoogle
) -> None:
    # Auto Review holds it (`test_ws_sends_now.py`: one the user asked for goes after review).
    hold_what_reaches_people(fake_openai)
    _result, events = run_tool(
        fake_openai,
        rpc,
        "EditCalendarEvent",
        {
            "action": "create",
            "title": "Acme pricing",
            "start": "2026-10-13T15:00:00",
            "end": "2026-10-13T15:30:00",
            "attendees": ["priya@acme.com"],
            "add_meet": True,
        },
    )

    card = card_of(events)
    assert card is not None and card["yes_word"] == "Book"
    [change] = fake_google.calendar(REP).changes
    assert (change.method, change.send_updates) == ("POST", "all")
    assert change.body["attendees"] == [{"email": "priya@acme.com"}]
    assert change.body["start"] == {"dateTime": "2026-10-13T15:00:00-04:00"}
    assert "conferenceData" in change.body


def test_an_invite_to_someone_left_out_is_refused_before_any_card(
    fake_openai: FakeOpenAI, rpc: Rpc, fake_google: FakeGoogle
) -> None:
    left_out("priya@acme.com", by="user", why="She left Acme", name="Priya Shah")

    result, events = run_tool(
        fake_openai,
        rpc,
        "EditCalendarEvent",
        {
            "action": "create",
            "title": "Acme pricing",
            "start": "2026-10-13T15:00:00",
            "end": "2026-10-13T15:30:00",
            "attendees": ["priya@acme.com"],
        },
    )

    assert result == {
        "error": "Atlas leaves Priya Shah (priya@acme.com) out of every invite: the user asked it"
        " to (She left Acme). The user can lift it by telling Atlas to write to them again."
    }
    assert card_of(events) is None
    assert fake_google.calendar(REP).changes == []


def test_time_only_for_the_rep_is_applied_without_notifying_guests(
    fake_openai: FakeOpenAI, rpc: Rpc, fake_google: FakeGoogle
) -> None:
    result, _events = run_tool(
        fake_openai,
        rpc,
        "EditCalendarEvent",
        {
            "action": "create",
            "title": "Focus: Acme deck",
            "start": "2026-10-13T09:00:00",
            "end": "2026-10-13T11:00:00",
        },
    )

    assert result["message"].startswith("Completed: Add Focus: Acme deck")
    assert card_of(_events) is None
    [change] = fake_google.calendar(REP).changes
    assert (change.method, change.send_updates) == ("POST", "none")


def test_moving_a_meeting_with_guests_executes_when_requested_and_the_rep_may_change_the_time(
    fake_openai: FakeOpenAI, rpc: Rpc, fake_google: FakeGoogle
) -> None:
    fake_google.calendar(REP).add(acme_call())
    _, _events = run_tool(
        fake_openai,
        rpc,
        "EditCalendarEvent",
        {
            "action": "update",
            "event_id": "e1",
            "start": "2026-10-12T11:00:00",
            "end": "2026-10-12T11:30:00",
        },
    )

    [change] = fake_google.calendar(REP).changes
    assert (change.method, change.event_id, change.send_updates) == ("PATCH", "e1", "all")
    assert change.body["start"] == {"dateTime": "2026-10-12T11:00:00-04:00", "date": None}
    assert fake_google.calendar(REP).find("e1").start == utc(12, 15)  # pyright: ignore[reportOptionalMemberAccess] - the event was placed above (allow-word: rep, the old constant)


def test_moving_a_meeting_by_its_start_alone_keeps_its_length(
    fake_openai: FakeOpenAI, rpc: Rpc, fake_google: FakeGoogle
) -> None:
    fake_google.calendar(REP).add(acme_call())

    result, _ = run_tool(
        fake_openai,
        rpc,
        "EditCalendarEvent",
        {"action": "update", "event_id": "e1", "start": "2026-10-12T11:00:00"},
    )

    assert "error" not in result
    moved = fake_google.calendar(REP).find("e1")
    assert moved is not None
    assert (moved.start, moved.end) == (utc(12, 15), utc(12, 15, 30))


def test_an_all_day_event_moved_to_a_time_becomes_a_timed_one(
    fake_openai: FakeOpenAI, rpc: Rpc, fake_google: FakeGoogle
) -> None:
    fake_google.calendar(REP).add(Event("e2", "Offsite", utc(14, 0), utc(15, 0), all_day=True))

    result, _ = run_tool(
        fake_openai,
        rpc,
        "EditCalendarEvent",
        {
            "action": "update",
            "event_id": "e2",
            "start": "2026-10-14T09:00:00",
            "end": "2026-10-14T17:00:00",
        },
    )

    assert "error" not in result
    moved = fake_google.calendar(REP).find("e2")
    assert moved is not None
    assert (moved.all_day, moved.start, moved.end) == (False, utc(14, 13), utc(14, 21))


def test_cancelling_a_meeting_with_guests_executes_when_requested(
    fake_openai: FakeOpenAI, rpc: Rpc, fake_google: FakeGoogle
) -> None:
    fake_google.calendar(REP).add(acme_call())
    _, _events = run_tool(
        fake_openai, rpc, "EditCalendarEvent", {"action": "cancel", "event_id": "e1"}
    )

    [change] = fake_google.calendar(REP).changes
    assert (change.method, change.send_updates) == ("DELETE", "all")
    assert fake_google.calendar(REP).find("e1") is None


def test_cancelling_a_meeting_with_no_guests_names_nobody(
    fake_openai: FakeOpenAI, rpc: Rpc, fake_google: FakeGoogle
) -> None:
    # Live 2026-10-20 the card read "Cancel Atlas key test D, Tue Oct 20, 4:52 PM, for ".
    fake_google.calendar(REP).add(Event("e3", "Key test", utc(14, 10), utc(14, 11)))

    result, _ = run_tool(
        fake_openai, rpc, "EditCalendarEvent", {"action": "cancel", "event_id": "e3"}
    )

    assert result["message"].startswith("Done: Cancel Key test, ")
    assert ", for" not in result["message"]
    assert fake_google.calendar(REP).find("e3") is None


def test_cancelling_a_meeting_someone_else_organized_declines_it(
    fake_openai: FakeOpenAI, rpc: Rpc, fake_google: FakeGoogle
) -> None:
    late = {"optional": True, "comment": "May join late"}
    fake_google.calendar(REP).add(
        acme_call(
            organizer="priya@acme.com",
            attendees=[
                ("priya@acme.com", "accepted"),
                (REP, "accepted"),
                ("raj@acme.com", "needsAction"),
            ],
            guest_fields={"raj@acme.com": late},
        )
    )

    result, _ = run_tool(
        fake_openai, rpc, "EditCalendarEvent", {"action": "cancel", "event_id": "e1"}
    )

    assert (
        result["message"] == "Done: Decline Acme call, Fri Oct 9, 2:00 PM EDT, from priya@acme.com"
    )
    [change] = fake_google.calendar(REP).changes
    assert (change.method, change.send_updates) == ("PATCH", "all")
    assert change.body == {
        "attendees": [
            {"email": "priya@acme.com", "responseStatus": "accepted", "organizer": True},
            {"email": REP, "responseStatus": "declined", "self": True},
            {"email": "raj@acme.com", "responseStatus": "needsAction", **late},
        ]
    }
    assert fake_google.calendar(REP).find("e1") is not None


def test_answering_an_invite_tells_its_organizer_so_it_executes_when_requested(
    fake_openai: FakeOpenAI, rpc: Rpc, fake_google: FakeGoogle
) -> None:
    fake_google.calendar(REP).add(
        acme_call(
            organizer="priya@acme.com",
            attendees=[(REP, "needsAction"), ("priya@acme.com", "accepted")],
        )
    )
    _, _events = run_tool(
        fake_openai,
        rpc,
        "EditCalendarEvent",
        {"action": "respond", "event_id": "e1", "response": "accepted"},
    )

    [change] = fake_google.calendar(REP).changes
    assert change.method == "PATCH"
    answers = [(a["email"], a["responseStatus"]) for a in change.body["attendees"]]
    assert answers == [(REP, "accepted"), ("priya@acme.com", "accepted")]


def test_changing_the_guests_keeps_what_google_holds_on_each_one_kept(
    fake_openai: FakeOpenAI, rpc: Rpc, fake_google: FakeGoogle
) -> None:
    late = {"optional": True, "comment": "May join late", "additionalGuests": 1}
    fake_google.calendar(REP).add(acme_call(guest_fields={"priya@acme.com": late}))

    run_tool(
        fake_openai,
        rpc,
        "EditCalendarEvent",
        {
            "action": "update",
            "event_id": "e1",
            "attendees": [REP, "priya@acme.com", "raj@acme.com"],
        },
    )

    [change] = fake_google.calendar(REP).changes
    priya, raj = change.body["attendees"][1:]
    assert priya == {
        "email": "priya@acme.com",
        "responseStatus": "accepted",
        "optional": True,
        "comment": "May join late",
        "additionalGuests": 1,
    }
    assert raj == {"email": "raj@acme.com"}


def test_answering_an_invite_answers_as_the_guest_google_marks_as_the_rep(
    fake_openai: FakeOpenAI, rpc: Rpc, fake_google: FakeGoogle
) -> None:
    fake_google.calendar(REP).add(
        acme_call(
            organizer="priya@acme.com",
            attendees=[("priya@acme.com", "accepted"), ("vivek.k@esoteria.ai", "needsAction")],
            own="vivek.k@esoteria.ai",
        )
    )

    run_tool(
        fake_openai,
        rpc,
        "EditCalendarEvent",
        {"action": "respond", "event_id": "e1", "response": "accepted"},
    )

    [change] = fake_google.calendar(REP).changes
    answers = [(a["email"], a["responseStatus"]) for a in change.body["attendees"]]
    assert answers == [("priya@acme.com", "accepted"), ("vivek.k@esoteria.ai", "accepted")]


def test_an_account_that_didnt_allow_calendar_is_told_so(
    fake_openai: FakeOpenAI, rpc: Rpc, browser: TestClient, fake_google: FakeGoogle, connected: str
) -> None:
    rpc.call("connection.remove", {"connection_id": connected})
    gmail_only = [scope for product, scope in PRODUCTS if product == "Gmail"]
    fake_google.accept_code("code-x", REP, scopes=gmail_only)
    sign_in(rpc, browser, "code-x")

    result, _ = run_tool(fake_openai, rpc, "ListCalendarEvents", {})

    assert result == {
        "error": "vivek@esoteria.ai didn't allow Atlas to use Calendar. Ask the user to press"
        " Connect Google in Settings again and tick Calendar."
    }


def test_free_time_counts_the_reps_busy_times_in_every_connected_calendar(
    fake_openai: FakeOpenAI, rpc: Rpc, browser: TestClient, fake_google: FakeGoogle
) -> None:
    connect_google(rpc, browser, fake_google, "vivek.k@gmail.com")
    fake_google.calendar(REP).add(Event("e1", "Work", utc(9, 17), utc(9, 18)))
    fake_google.calendar("vivek.k@gmail.com").add(Event("e2", "Dentist", utc(9, 19), utc(9, 20)))

    result, _ = run_tool(
        fake_openai,
        rpc,
        "FindFreeTime",
        {"start": "2026-10-09T12:00:00", "end": "2026-10-09T17:00:00"},
    )

    assert result["free"] == [
        {"start": "2026-10-09T12:00:00-04:00", "end": "2026-10-09T13:00:00-04:00"},
        {"start": "2026-10-09T14:00:00-04:00", "end": "2026-10-09T15:00:00-04:00"},
        {"start": "2026-10-09T16:00:00-04:00", "end": "2026-10-09T17:00:00-04:00"},
    ]


def test_taking_every_guest_off_a_meeting_executes_when_requested(
    fake_openai: FakeOpenAI, rpc: Rpc, fake_google: FakeGoogle
) -> None:
    fake_google.calendar(REP).add(acme_call())

    _, events = run_tool(
        fake_openai,
        rpc,
        "EditCalendarEvent",
        {"action": "update", "event_id": "e1", "attendees": [REP]},
    )

    assert card_of(events) is None
    [change] = fake_google.calendar(REP).changes
    assert (change.method, change.event_id) == ("PATCH", "e1")
    assert [a.get("email") for a in change.body["attendees"]] == [REP]


def test_an_invite_card_shows_the_users_day_around_the_meeting(
    fake_openai: FakeOpenAI, rpc: Rpc, fake_google: FakeGoogle
) -> None:
    """Grok Bot's calendar invite, "drafted with the user's day around it"
    (`.scratch/chat-cards/issues/15-grok-bot-draft-details.md`): the day's other meetings, in the
    user's zone; none of another day."""
    fake_google.calendar(REP).add(
        Event("e1", "Pipeline review", utc(13, 14), utc(13, 14, 30)),
        Event("e2", "Northwind demo", utc(13, 20), utc(13, 21)),
        Event("e3", "Yesterday's sync", utc(12, 15), utc(12, 16)),
    )
    hold_what_reaches_people(fake_openai)
    fake_openai.reply(
        ToolCall(
            "EditCalendarEvent",
            {
                "action": "create",
                "title": "Acme pricing",
                "start": "2026-10-13T15:00:00",
                "end": "2026-10-13T15:30:00",
                "attendees": ["priya@acme.com"],
            },
            call_id="call-1",
        )
    )
    fake_openai.reply("It waits for your Book.")
    session_id = rpc.call("session.create")["session_id"]

    card = card_of(rpc.submit(session_id, "Book Acme pricing with Priya on Tuesday at 3"))

    assert card is not None
    assert card["calendar"]["day"] == [
        {
            "title": "Pipeline review",
            "start": "2026-10-13T10:00:00-04:00",
            "end": "2026-10-13T10:30:00-04:00",
            "all_day": False,
        },
        {
            "title": "Northwind demo",
            "start": "2026-10-13T16:00:00-04:00",
            "end": "2026-10-13T17:00:00-04:00",
            "all_day": False,
        },
    ]
