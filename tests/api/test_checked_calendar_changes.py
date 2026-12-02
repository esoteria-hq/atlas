"""An approved calendar update, cancel or answer whose answer was lost is checked by reading the
meeting back and comparing it with both what the card asked and the meeting as it stood before
the card's first try: as asked, the card shows done; still as it stood once the change could no
longer land, it shows not done with Try again; changed any other way (someone else changed it,
or it is gone after an update), or when the calendar can't say, the user is asked, and a Try
again never overwrites someone else's change (`atlas/approvals/checked_sends.py`). Each change
tells the meeting's guests: held by Auto Review, it waits on its card; allowed, it goes at once
and is checked the same way, the step reading done once Atlas found it."""

import json
import time
from collections.abc import Callable
from datetime import UTC, datetime, timedelta
from typing import Any

from fastapi.testclient import TestClient

from atlas import config
from atlas.store.approvals import Card, cards_of_call, find_card
from atlas.store.db import connect
from tests.api.google_accounts import connect_google, connect_microsoft
from tests.api.rpc import Rpc
from tests.api.test_ws_approvals import card_of, decide, tool_output, updates_until_settled
from tests.fakes.clock import MovableClock
from tests.fakes.fake_google import FakeGoogle
from tests.fakes.fake_microsoft import FakeMicrosoft
from tests.fakes.fake_openai import FakeOpenAI, ToolCall
from tests.fakes.google_calendar import Event
from tests.fakes.outlook_calendar import OutlookEvent
from tests.fakes.reviewer import hold_what_reaches_people
from tests.waits import HANG_GUARD

type Json = dict[str, Any]

GMAIL = "vivek@esoteria.ai"
OUTLOOK = "rep@northwind.io"
MOVE = {
    "action": "update",
    "event_id": "e1",
    "start": "2026-10-12T11:00:00",
    "end": "2026-10-12T11:30:00",
}
CHANGE_FOUND = "Atlas checked: Atlas found the change on the meeting."
CHANGE_NOT_THERE = "Atlas looked at the meeting and the change isn't there, so it wasn't made."
OFF_FOUND = "Atlas checked: The meeting is off your calendar."
DECLINE_FOUND = "Atlas checked: Atlas found the meeting declined on your calendar."
CHANGED_SINCE = (
    "Someone changed the meeting since Atlas's last try, so Atlas changed nothing this time: look"
    " at it, then ask Atlas again."
)
UNKNOWN_CHANGE = "Atlas can't tell whether it was done: check before trying again."
ANSWER_FOUND = "Atlas checked: Atlas found your answer on the meeting."


def utc(day: int, hour: int, minute: int = 0) -> datetime:
    return datetime(2026, 10, day, hour, minute, tzinfo=UTC)


def _proposed(rpc: Rpc, fake_openai: FakeOpenAI, arguments: Json) -> tuple[str, Json]:
    """A calendar card the model proposed, which Auto Review held for the user (as it would one
    nobody asked for): its session and the card."""
    hold_what_reaches_people(fake_openai)
    fake_openai.reply(ToolCall("EditCalendarEvent", arguments, call_id="call-1"))
    fake_openai.reply("Ready for your yes.")
    session = rpc.call("session.create")["session_id"]
    events = rpc.submit(session, "Do this, as asked: " + json.dumps(arguments))
    return session, card_of(events)


def _stored(card: Json) -> Card:
    found = find_card(connect(), card["id"])
    assert found is not None
    return found


def _wait_for(done: Callable[[], bool]) -> None:
    deadline = time.monotonic() + HANG_GUARD
    while not done():
        assert time.monotonic() < deadline, "the engine never got there"
        time.sleep(0.02)


def _google(rpc: Rpc, browser: TestClient, fake_google: FakeGoogle, **changes: Any) -> None:
    """The user's Google calendar holding the Acme call, which they organize unless `changes`
    say otherwise."""
    config.save_rep_timezone("America/New_York")
    connect_google(rpc, browser, fake_google, GMAIL)
    event = Event(
        "e1",
        "Acme call",
        utc(9, 18),
        utc(9, 18, 30),
        attendees=[(GMAIL, "accepted"), ("priya@acme.com", "accepted")],
        location="Zoom",
    )
    for name, value in changes.items():
        setattr(event, name, value)
    fake_google.calendar(GMAIL).add(event)


def _outlook(rpc: Rpc, browser: TestClient, fake_microsoft: FakeMicrosoft, **changes: Any) -> None:
    config.save_rep_timezone("America/New_York")
    connect_microsoft(rpc, browser, fake_microsoft, OUTLOOK)
    event = OutlookEvent(
        "e1",
        "Acme call",
        utc(9, 18),
        utc(9, 18, 30),
        attendees=[(OUTLOOK, "organizer"), ("raj@acme.com", "accepted")],
        organizer=OUTLOOK,
        location="Teams",
    )
    for name, value in changes.items():
        setattr(event, name, value)
    fake_microsoft.calendar(OUTLOOK).add(event)


def test_a_google_move_whose_answer_was_lost_reads_back_moved_and_shows_done(
    rpc: Rpc, browser: TestClient, fake_openai: FakeOpenAI, fake_google: FakeGoogle
) -> None:
    _google(rpc, browser, fake_google)
    session, card = _proposed(rpc, fake_openai, MOVE)
    fake_google.lose_event_response = True

    decide(rpc, card, "approve")

    settled = updates_until_settled(rpc)[-1]
    assert (settled["status"], settled["result_id"]) == ("sent", "e1")
    assert _stored(card).outcome == {"said": CHANGE_FOUND}
    assert [c.method for c in fake_google.calendar(GMAIL).changes] == ["PATCH"]
    # The turn that drafted it, and the one Send woke (`api/chat_wakes.py`): neither asks.
    tasks = rpc.call("task.list", {"session_id": session})["tasks"]
    assert all(task["wait_reason"] != "reconciliation" for task in tasks)


def test_a_google_cancel_whose_answer_was_lost_reads_back_gone_and_shows_done(
    rpc: Rpc, browser: TestClient, fake_openai: FakeOpenAI, fake_google: FakeGoogle
) -> None:
    _google(rpc, browser, fake_google)
    _, card = _proposed(rpc, fake_openai, {"action": "cancel", "event_id": "e1"})
    fake_google.lose_event_response = True

    decide(rpc, card, "approve")

    assert updates_until_settled(rpc)[-1]["status"] == "sent"
    assert _stored(card).outcome == {"said": OFF_FOUND}
    assert [c.method for c in fake_google.calendar(GMAIL).changes] == ["DELETE"]


def test_a_google_decline_whose_answer_was_lost_reads_back_declined(
    rpc: Rpc, browser: TestClient, fake_openai: FakeOpenAI, fake_google: FakeGoogle
) -> None:
    _google(
        rpc,
        browser,
        fake_google,
        organizer="priya@acme.com",
        attendees=[("priya@acme.com", "accepted"), (GMAIL, "accepted")],
    )
    _, card = _proposed(rpc, fake_openai, {"action": "cancel", "event_id": "e1"})
    fake_google.lose_event_response = True

    decide(rpc, card, "approve")

    assert updates_until_settled(rpc)[-1]["status"] == "sent"
    assert _stored(card).outcome == {"said": DECLINE_FOUND}


def test_a_google_answer_whose_reply_was_lost_reads_back_answered(
    rpc: Rpc, browser: TestClient, fake_openai: FakeOpenAI, fake_google: FakeGoogle
) -> None:
    _google(
        rpc,
        browser,
        fake_google,
        organizer="priya@acme.com",
        attendees=[(GMAIL, "needsAction"), ("priya@acme.com", "accepted")],
    )
    arguments = {"action": "respond", "event_id": "e1", "response": "accepted"}
    _, card = _proposed(rpc, fake_openai, arguments)
    fake_google.lose_event_response = True

    decide(rpc, card, "approve")

    assert updates_until_settled(rpc)[-1]["status"] == "sent"
    assert _stored(card).outcome == {"said": ANSWER_FOUND}


def test_a_move_google_never_made_shows_not_done_once_it_could_no_longer_land(
    rpc: Rpc,
    browser: TestClient,
    fake_openai: FakeOpenAI,
    fake_google: FakeGoogle,
    clock: MovableClock,
) -> None:
    _google(rpc, browser, fake_google)
    _, card = _proposed(rpc, fake_openai, MOVE)
    fake_google.drop_event_changes = True

    decide(rpc, card, "approve")
    _wait_for(lambda: _stored(card).status == "unknown")
    clock.now += timedelta(minutes=3)

    settled = updates_until_settled(rpc)[-1]
    assert (settled["status"], settled["problem"]) == ("failed", CHANGE_NOT_THERE)
    assert fake_google.calendar(GMAIL).changes == []

    fake_google.drop_event_changes = False
    decide(rpc, card, "try_again")
    assert updates_until_settled(rpc)[-1]["status"] == "sent"
    [moved] = fake_google.calendar(GMAIL).changes
    assert (moved.method, moved.event_id) == ("PATCH", "e1")


def test_a_lost_google_answer_the_calendar_then_cant_say_about_still_asks_the_user(
    rpc: Rpc, browser: TestClient, fake_openai: FakeOpenAI, fake_google: FakeGoogle
) -> None:
    _google(rpc, browser, fake_google)
    session, card = _proposed(rpc, fake_openai, MOVE)
    fake_google.lose_event_response = True
    fake_google.calendar(GMAIL).refuse_reads = 503

    decide(rpc, card, "approve")

    settled = updates_until_settled(rpc)[-1]
    assert (settled["status"], settled["problem"]) == ("unknown", UNKNOWN_CHANGE)
    [task] = rpc.call("task.list", {"session_id": session})["tasks"]
    assert (task["status"], task["wait_reason"]) == ("waiting", "reconciliation")


def test_an_outlook_move_whose_answer_was_lost_reads_back_moved(
    rpc: Rpc, browser: TestClient, fake_openai: FakeOpenAI, fake_microsoft: FakeMicrosoft
) -> None:
    _outlook(rpc, browser, fake_microsoft)
    _, card = _proposed(rpc, fake_openai, MOVE)
    fake_microsoft.lose_event_response = True

    decide(rpc, card, "approve")

    assert updates_until_settled(rpc)[-1]["status"] == "sent"
    assert _stored(card).outcome == {"said": CHANGE_FOUND}
    assert [how for how, _, _ in fake_microsoft.calendar(OUTLOOK).changes] == ["PATCH"]


def test_an_outlook_cancel_whose_answer_was_lost_reads_back_gone(
    rpc: Rpc, browser: TestClient, fake_openai: FakeOpenAI, fake_microsoft: FakeMicrosoft
) -> None:
    _outlook(rpc, browser, fake_microsoft)
    _, card = _proposed(rpc, fake_openai, {"action": "cancel", "event_id": "e1"})
    fake_microsoft.lose_event_response = True

    decide(rpc, card, "approve")

    assert updates_until_settled(rpc)[-1]["status"] == "sent"
    assert _stored(card).outcome == {"said": OFF_FOUND}
    assert [how for how, _, _ in fake_microsoft.calendar(OUTLOOK).changes] == ["cancel"]


def test_an_outlook_answer_whose_reply_was_lost_reads_back_answered(
    rpc: Rpc, browser: TestClient, fake_openai: FakeOpenAI, fake_microsoft: FakeMicrosoft
) -> None:
    _outlook(
        rpc,
        browser,
        fake_microsoft,
        organizer="raj@acme.com",
        attendees=[("raj@acme.com", "organizer"), (OUTLOOK, "notResponded")],
    )
    arguments = {"action": "respond", "event_id": "e1", "response": "tentative"}
    _, card = _proposed(rpc, fake_openai, arguments)
    fake_microsoft.lose_event_response = True

    decide(rpc, card, "approve")

    assert updates_until_settled(rpc)[-1]["status"] == "sent"
    assert _stored(card).outcome == {"said": ANSWER_FOUND}


def test_a_move_someone_else_changed_meanwhile_asks_the_user(
    rpc: Rpc,
    browser: TestClient,
    fake_openai: FakeOpenAI,
    fake_google: FakeGoogle,
    clock: MovableClock,
) -> None:
    _google(rpc, browser, fake_google)
    session, card = _proposed(rpc, fake_openai, MOVE)
    fake_google.drop_event_changes = True

    decide(rpc, card, "approve")
    _wait_for(lambda: _stored(card).status == "unknown")
    # Neither the card's time nor the one it had: Atlas can't tell who moved it.
    fake_google.calendar(GMAIL).move("e1", utc(12, 20), utc(12, 20, 30))
    clock.now += timedelta(minutes=3)

    settled = updates_until_settled(rpc)[-1]
    assert (settled["status"], settled["problem"]) == ("unknown", UNKNOWN_CHANGE)
    [task] = rpc.call("task.list", {"session_id": session})["tasks"]
    assert (task["status"], task["wait_reason"]) == ("waiting", "reconciliation")


def test_a_meeting_gone_after_an_update_asks_the_user(
    rpc: Rpc,
    browser: TestClient,
    fake_openai: FakeOpenAI,
    fake_microsoft: FakeMicrosoft,
    clock: MovableClock,
) -> None:
    _outlook(rpc, browser, fake_microsoft)
    _, card = _proposed(rpc, fake_openai, MOVE)
    fake_microsoft.drop_event_changes = True

    decide(rpc, card, "approve")
    _wait_for(lambda: _stored(card).status == "unknown")
    outlook = fake_microsoft.calendar(OUTLOOK)
    outlook.events = [event for event in outlook.events if event.event_id != "e1"]
    clock.now += timedelta(minutes=3)

    settled = updates_until_settled(rpc)[-1]
    assert (settled["status"], settled["problem"]) == ("unknown", UNKNOWN_CHANGE)


def test_try_again_never_overwrites_a_change_someone_else_made_since(
    rpc: Rpc,
    browser: TestClient,
    fake_openai: FakeOpenAI,
    fake_google: FakeGoogle,
    clock: MovableClock,
) -> None:
    _google(rpc, browser, fake_google)
    _, card = _proposed(rpc, fake_openai, MOVE)
    fake_google.drop_event_changes = True
    decide(rpc, card, "approve")
    _wait_for(lambda: _stored(card).status == "unknown")
    clock.now += timedelta(minutes=3)
    assert updates_until_settled(rpc)[-1]["status"] == "failed"
    fake_google.drop_event_changes = False
    # Someone moves the meeting before the user tries again.
    fake_google.calendar(GMAIL).move("e1", utc(12, 20), utc(12, 20, 30))
    clock.now += timedelta(minutes=3)

    decide(rpc, card, "try_again")

    settled = updates_until_settled(rpc)[-1]
    assert (settled["status"], settled["problem"]) == ("failed", CHANGED_SINCE)
    assert fake_google.calendar(GMAIL).changes == []


def test_a_cancelled_meeting_off_the_calendar_shows_done_however_it_went(
    rpc: Rpc,
    browser: TestClient,
    fake_openai: FakeOpenAI,
    fake_google: FakeGoogle,
    clock: MovableClock,
) -> None:
    _google(rpc, browser, fake_google)
    _, card = _proposed(rpc, fake_openai, {"action": "cancel", "event_id": "e1"})
    fake_google.drop_event_changes = True

    decide(rpc, card, "approve")
    _wait_for(lambda: _stored(card).status == "unknown")
    fake_google.calendar(GMAIL).cancel("e1")
    clock.now += timedelta(minutes=3)

    assert updates_until_settled(rpc)[-1]["status"] == "sent"
    assert _stored(card).outcome == {"said": OFF_FOUND}


def test_an_outlook_decline_that_took_the_meeting_off_the_calendar_shows_done(
    rpc: Rpc,
    browser: TestClient,
    fake_openai: FakeOpenAI,
    fake_microsoft: FakeMicrosoft,
    clock: MovableClock,
) -> None:
    _outlook(
        rpc,
        browser,
        fake_microsoft,
        organizer="raj@acme.com",
        attendees=[("raj@acme.com", "organizer"), (OUTLOOK, "notResponded")],
    )
    arguments = {"action": "respond", "event_id": "e1", "response": "declined"}
    _, card = _proposed(rpc, fake_openai, arguments)
    fake_microsoft.drop_event_changes = True

    decide(rpc, card, "approve")
    _wait_for(lambda: _stored(card).status == "unknown")
    # Outlook usually takes a declined meeting off the calendar.
    outlook = fake_microsoft.calendar(OUTLOOK)
    outlook.events = [event for event in outlook.events if event.event_id != "e1"]
    clock.now += timedelta(minutes=3)

    assert updates_until_settled(rpc)[-1]["status"] == "sent"
    assert _stored(card).outcome == {"said": OFF_FOUND}


def _gone_at_once(rpc: Rpc, fake_openai: FakeOpenAI, arguments: Json) -> tuple[str, Card]:
    """A calendar change Auto Review allowed, carried out at once: its session and its card."""
    fake_openai.reply(ToolCall("EditCalendarEvent", arguments, call_id="call-1"))
    fake_openai.reply("Done.")
    session = rpc.call("session.create")["session_id"]
    rpc.submit(session, "Move the Acme call: " + json.dumps(arguments))
    [card] = cards_of_call(connect(), session, "call-1")
    return session, card


def test_a_move_gone_at_once_whose_answer_was_lost_reads_back_moved(
    rpc: Rpc, browser: TestClient, fake_openai: FakeOpenAI, fake_google: FakeGoogle
) -> None:
    _google(rpc, browser, fake_google)
    fake_google.lose_event_response = True

    session, card = _gone_at_once(rpc, fake_openai, MOVE)

    assert (card.status, card.outcome) == ("sent", {"said": CHANGE_FOUND})
    assert [c.method for c in fake_google.calendar(GMAIL).changes] == ["PATCH"]
    assert tool_output(fake_openai)["status"] == "sent"
    # The turn that drafted it, and the one Send woke (`api/chat_wakes.py`): neither asks.
    tasks = rpc.call("task.list", {"session_id": session})["tasks"]
    assert all(task["wait_reason"] != "reconciliation" for task in tasks)


def test_a_move_gone_at_once_google_never_made_shows_not_done_once_it_could_no_longer_land(
    rpc: Rpc,
    browser: TestClient,
    fake_openai: FakeOpenAI,
    fake_google: FakeGoogle,
    clock: MovableClock,
) -> None:
    _google(rpc, browser, fake_google)
    fake_google.drop_event_changes = True

    _, card = _gone_at_once(rpc, fake_openai, MOVE)
    assert card.status == "unknown"
    clock.now += timedelta(minutes=3)

    _wait_for(lambda: _stored({"id": card.id}).status == "failed")
    assert _stored({"id": card.id}).problem == CHANGE_NOT_THERE
