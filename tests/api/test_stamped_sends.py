"""An approved email or meeting carries its card stamp, so when Atlas can't tell whether it went
(the answer was lost, the engine stopped) it looks in Sent or on the calendar first and settles
the card itself, asking the user only when it still can't tell; and a Try again never sends
twice (`atlas/approvals/checked_sends.py`)."""

import json
import time
from collections.abc import Callable
from datetime import timedelta
from typing import Any

import pytest
from fastapi.testclient import TestClient

from atlas.api.app import create_app
from atlas.integrations.providers import Providers
from atlas.store.approvals import Card, find_card
from atlas.store.db import connect
from tests.api.google_accounts import connect_google, connect_microsoft
from tests.api.rep_client import rep_client
from tests.api.rpc import Rpc, RpcError
from tests.api.test_ws_approvals import card_of, decide, updates_until_settled
from tests.fakes.clock import MovableClock
from tests.fakes.fake_google import FakeGoogle
from tests.fakes.fake_microsoft import FakeMicrosoft
from tests.fakes.fake_openai import FakeOpenAI, Hold, ToolCall
from tests.fakes.google_data import Mail
from tests.fakes.reviewer import hold_what_reaches_people
from tests.waits import HANG_GUARD, quiet_for, until

type Json = dict[str, Any]

GMAIL = "rep@acme.com"
TO_PRIYA = {"to": ["priya@acme.com"], "subject": "Contract", "body": "Hi Priya,\n\nThursday."}
# The engine's clock in these tests (`tests/api/conftest.py`), in Unix seconds.
NOW = 1791558000
OUTLOOK = "rep@northwind.io"
MEETING = {
    "action": "create",
    "title": "Acme pricing",
    "start": "2026-10-13T15:00:00",
    "end": "2026-10-13T15:30:00",
    "attendees": ["priya@acme.com"],
}
FOUND_IN_SENT = "Atlas checked: Atlas found it in your Sent folder."
FOUND_ON_CALENDAR = "Atlas checked: Atlas found the meeting on your calendar."
# Past when a Gmail send could still land and Gmail's search still not list it.
PAST_GMAILS_LAG = timedelta(minutes=5)


@pytest.fixture(autouse=True)
def nobody_asked(fake_openai: FakeOpenAI) -> None:
    """Auto Review holds each invitation and comment here on its card, which these tests read
    (`test_ws_sends_now.py`: one the user asked for goes after review)."""
    hold_what_reaches_people(fake_openai)


def _proposed(rpc: Rpc, fake_openai: FakeOpenAI, tool: str, arguments: Json) -> tuple[str, Json]:
    """A chat card the model proposed with `tool`: its session and the card."""
    fake_openai.reply(ToolCall(tool, arguments, call_id="call-1"))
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


def _shown(rpc: Rpc, session: str, card: Json) -> Json:
    """The card as its chat shows it now."""
    history = rpc.call("session.history", {"session_id": session})
    return next(
        part["card"]
        for message in history["messages"]
        for part in message.get("parts", [])
        if part.get("kind") == "approval" and part["card"]["id"] == card["id"]
    )


def _shown_when(rpc: Rpc, session: str, card: Json, done: Callable[[Json], bool]) -> Json:
    deadline = time.monotonic() + HANG_GUARD
    while not done(shown := _shown(rpc, session, card)):
        assert time.monotonic() < deadline, f"the card never got there: {shown}"
        time.sleep(0.02)
    return shown


def _scans(fake_google: FakeGoogle) -> int:
    """How many times the engine read the list of mail sent around a try."""
    return sum("in:sent" in r.url.params.get("q", "") for r in fake_google.gmail_reads(GMAIL))


def test_a_gmail_send_whose_answer_was_lost_is_found_in_sent_and_shows_sent(
    rpc: Rpc, browser: TestClient, fake_openai: FakeOpenAI, fake_google: FakeGoogle
) -> None:
    connect_google(rpc, browser, fake_google, GMAIL)
    session, card = _proposed(rpc, fake_openai, "email_send", {"account": GMAIL, **TO_PRIYA})
    fake_google.lose_send_response = True
    asked = rpc.call("task.list", {"session_id": session, "latest": True})["tasks"][0]

    decide(rpc, card, "approve")

    settled = updates_until_settled(rpc)[-1]
    assert settled["status"] == "sent"
    [sent] = fake_google.sent(GMAIL)
    assert sent.message["Message-ID"] == f"<{card['id']}@acme.com>"
    assert _stored(card).outcome == {"said": FOUND_IN_SENT}
    # Send then woke Atlas in a turn of its own (`api/chat_wakes.py`); the drafting turn's send
    # is settled.
    [task] = rpc.call("task.list", {"task_id": asked["id"]})["tasks"]
    assert task["wait_reason"] != "reconciliation"


def test_gmail_giving_the_email_its_own_message_id_still_finds_it_by_its_mark(
    rpc: Rpc, browser: TestClient, fake_openai: FakeOpenAI, fake_google: FakeGoogle
) -> None:
    connect_google(rpc, browser, fake_google, GMAIL)
    fake_google.mailbox(GMAIL).add(
        Mail("t-other", sender=GMAIL, subject="Other", received=NOW * 1000, labels=("SENT",))
    )
    _, card = _proposed(rpc, fake_openai, "email_send", {"account": GMAIL, **TO_PRIYA})
    fake_google.gmail_makes_message_ids = True
    fake_google.lose_send_response = True

    decide(rpc, card, "approve")

    assert updates_until_settled(rpc)[-1]["status"] == "sent"
    assert _stored(card).outcome == {"said": FOUND_IN_SENT}
    assert len(fake_google.sent(GMAIL)) == 1


def test_a_send_gmail_never_took_shows_not_sent_once_it_could_no_longer_land(
    rpc: Rpc,
    browser: TestClient,
    fake_openai: FakeOpenAI,
    fake_google: FakeGoogle,
    clock: MovableClock,
) -> None:
    connect_google(rpc, browser, fake_google, GMAIL)
    session, card = _proposed(rpc, fake_openai, "email_send", {"account": GMAIL, **TO_PRIYA})
    fake_google.drop_sends = True

    decide(rpc, card, "approve")
    _wait_for(lambda: _scans(fake_google) == 1)
    # Not there yet, but it could still land: the card says at once that Atlas is checking, and
    # the user isn't asked.
    updates = [e["payload"]["card"] for e in rpc.received() if e["type"] == "approval.update"]
    checking = updates[-1]
    assert (checking["status"], checking["checking"], checking["problem"]) == (
        "unknown",
        True,
        None,
    )
    [task] = rpc.call("task.list", {"session_id": session})["tasks"]
    assert task["wait_reason"] != "reconciliation"
    clock.now += PAST_GMAILS_LAG

    settled = updates_until_settled(rpc)[-1]
    assert (settled["status"], settled["problem"]) == (
        "failed",
        "Atlas looked in your Sent folder and it isn't there, so it didn't go.",
    )
    assert fake_google.sent(GMAIL) == []

    fake_google.drop_sends = False
    decide(rpc, card, "try_again")
    assert updates_until_settled(rpc)[-1]["status"] == "sent"
    [sent] = fake_google.sent(GMAIL)
    assert sent.message["Message-ID"] == f"<{card['id']}@acme.com>"


def test_try_again_on_a_send_that_landed_late_sends_nothing_more(
    rpc: Rpc,
    browser: TestClient,
    fake_openai: FakeOpenAI,
    fake_google: FakeGoogle,
    clock: MovableClock,
) -> None:
    connect_google(rpc, browser, fake_google, GMAIL)
    _, card = _proposed(rpc, fake_openai, "email_send", {"account": GMAIL, **TO_PRIYA})
    fake_google.drop_sends = True
    decide(rpc, card, "approve")
    _wait_for(lambda: _scans(fake_google) == 1)
    clock.now += PAST_GMAILS_LAG
    assert updates_until_settled(rpc)[-1]["status"] == "failed"
    # Gmail finished the send after all, later than it ever should.
    fake_google.mailbox(GMAIL).add(
        Mail(
            "t-late",
            sender=GMAIL,
            subject="Contract",
            received=NOW * 1000,
            rfc_id=f"<{card['id']}@acme.com>",
            labels=("SENT",),
        )
    )
    fake_google.drop_sends = False

    decide(rpc, card, "try_again")

    assert updates_until_settled(rpc)[-1]["status"] == "sent"
    assert _stored(card).outcome == {"said": FOUND_IN_SENT}
    assert fake_google.sent(GMAIL) == []


def test_try_again_soon_after_a_send_that_didnt_go_waits_until_the_last_try_could_land(
    rpc: Rpc,
    browser: TestClient,
    fake_openai: FakeOpenAI,
    fake_google: FakeGoogle,
    clock: MovableClock,
) -> None:
    connect_google(rpc, browser, fake_google, GMAIL)
    session, card = _proposed(rpc, fake_openai, "email_send", {"account": GMAIL, **TO_PRIYA})
    fake_google.refuse_gmail(GMAIL, 400)
    decide(rpc, card, "approve")
    assert updates_until_settled(rpc)[-1]["status"] == "failed"
    fake_google.heal_gmail(GMAIL)

    decide(rpc, card, "try_again")

    # Gmail may still list the last try: until it no longer could, Atlas only checks.
    checking = _shown_when(rpc, session, card, lambda shown: bool(shown.get("checking")))
    assert checking["status"] == "sending"
    assert fake_google.sent(GMAIL) == []
    # The last try went after all, and Gmail lists it only now.
    fake_google.mailbox(GMAIL).add(
        Mail(
            "t-late",
            sender=GMAIL,
            subject="Contract",
            received=NOW * 1000,
            rfc_id=f"<{card['id']}@acme.com>",
            labels=("SENT",),
        )
    )
    clock.now += PAST_GMAILS_LAG
    settled = _shown_when(rpc, session, card, lambda shown: shown["status"] != "sending")
    assert settled["status"] == "sent"
    assert _stored(card).outcome == {"said": FOUND_IN_SENT}
    assert fake_google.sent(GMAIL) == []


def _failed_after_a_dropped_send(
    rpc: Rpc, fake_openai: FakeOpenAI, fake_google: FakeGoogle, clock: MovableClock
) -> Json:
    """An email card whose send Gmail never took, settled failed once it could no longer land."""
    _, card = _proposed(rpc, fake_openai, "email_send", {"account": GMAIL, **TO_PRIYA})
    fake_google.drop_sends = True
    decide(rpc, card, "approve")
    _wait_for(lambda: _scans(fake_google) == 1)
    clock.now += PAST_GMAILS_LAG
    assert updates_until_settled(rpc)[-1]["status"] == "failed"
    fake_google.drop_sends = False
    return card


def test_try_again_when_gmail_cant_say_whether_the_last_try_went_sends_nothing(
    rpc: Rpc,
    browser: TestClient,
    fake_openai: FakeOpenAI,
    fake_google: FakeGoogle,
    clock: MovableClock,
) -> None:
    connect_google(rpc, browser, fake_google, GMAIL)
    card = _failed_after_a_dropped_send(rpc, fake_openai, fake_google, clock)
    fake_google.fail_gmail_after(GMAIL, 0, 503)

    decide(rpc, card, "try_again")

    settled = updates_until_settled(rpc)[-1]
    assert (settled["status"], settled["problem"]) == (
        "failed",
        "Atlas couldn't check whether the last try went, so it sent nothing this time. Try again"
        " in a moment.",
    )
    assert fake_google.sent(GMAIL) == []


def test_a_try_again_hours_later_looks_only_around_the_last_try(
    rpc: Rpc,
    browser: TestClient,
    fake_openai: FakeOpenAI,
    fake_google: FakeGoogle,
    clock: MovableClock,
) -> None:
    connect_google(rpc, browser, fake_google, GMAIL)
    fake_google.gmail_makes_message_ids = True
    card = _failed_after_a_dropped_send(rpc, fake_openai, fake_google, clock)
    clock.now += timedelta(hours=3)
    # The user has sent plenty since, more than Atlas reads through one by one.
    for each in range(60):
        later = (NOW + 3600 + each * 60) * 1000
        mailbox = fake_google.mailbox(GMAIL)
        mailbox.add(Mail(f"t-{each}", sender=GMAIL, subject="Hi", received=later, labels=("SENT",)))
    # And Gmail did send the card's email, late, under a Message-ID of its own.
    fake_google.mailbox(GMAIL).add(
        Mail(
            "t-late",
            sender=GMAIL,
            subject="Contract",
            received=NOW * 1000,
            headers={"X-Ref": card["id"]},
            labels=("SENT",),
        )
    )

    decide(rpc, card, "try_again")

    assert updates_until_settled(rpc)[-1]["status"] == "sent"
    assert _stored(card).outcome == {"said": FOUND_IN_SENT}
    assert fake_google.sent(GMAIL) == []


def test_a_lost_answer_gmail_then_cant_be_asked_about_still_asks_the_user(
    rpc: Rpc, browser: TestClient, fake_openai: FakeOpenAI, fake_google: FakeGoogle
) -> None:
    connect_google(rpc, browser, fake_google, GMAIL)
    session, card = _proposed(rpc, fake_openai, "email_send", {"account": GMAIL, **TO_PRIYA})
    fake_google.lose_send_response = True
    fake_google.fail_gmail_after(GMAIL, 0, 503)

    decide(rpc, card, "approve")

    settled = updates_until_settled(rpc)[-1]
    assert (settled["status"], settled["problem"]) == (
        "unknown",
        "Atlas can't tell whether it went: check your Sent folder.",
    )
    [task] = rpc.call("task.list", {"session_id": session})["tasks"]
    assert (task["status"], task["wait_reason"]) == ("waiting", "reconciliation")


def test_an_outlook_send_whose_answer_was_lost_is_found_in_sent_items(
    rpc: Rpc, browser: TestClient, fake_openai: FakeOpenAI, fake_microsoft: FakeMicrosoft
) -> None:
    connect_microsoft(rpc, browser, fake_microsoft, OUTLOOK)
    _, card = _proposed(rpc, fake_openai, "email_send", {"account": OUTLOOK, **TO_PRIYA})
    fake_microsoft.lose_send_response = True

    decide(rpc, card, "approve")

    settled = updates_until_settled(rpc)[-1]
    [sent] = fake_microsoft.mailbox(OUTLOOK).sent
    assert (settled["status"], settled["result_id"]) == ("sent", sent.draft_id)
    assert _stored(card).outcome == {"said": FOUND_IN_SENT}


def _still_checking(rpc: Rpc, session: str, card: Json) -> bool:
    """Whether the card's chat goes on showing Atlas checking (`unknown`, `checking`) while Atlas
    has time to glance at the moved clock."""

    def settled() -> bool:
        shown = _shown(rpc, session, card)
        return (shown["status"], shown["checking"]) != ("unknown", True)

    return quiet_for(1.5, settled)


def test_an_outlook_send_the_outbox_held_for_six_minutes_goes_once(
    rpc: Rpc,
    browser: TestClient,
    fake_openai: FakeOpenAI,
    fake_microsoft: FakeMicrosoft,
    clock: MovableClock,
) -> None:
    connect_microsoft(rpc, browser, fake_microsoft, OUTLOOK)
    session, card = _proposed(rpc, fake_openai, "email_send", {"account": OUTLOOK, **TO_PRIYA})
    fake_microsoft.lose_send_response = True
    fake_microsoft.holds_in_outbox = True
    decide(rpc, card, "approve")
    _wait_for(lambda: len(fake_microsoft.calls("/me/mailFolders/sentitems/messages")) == 1)

    # Past two minutes, the email is still in the Outbox: Atlas keeps checking, so the user
    # isn't told it didn't go, and has no Try again to send it twice.
    clock.now += timedelta(minutes=2, seconds=30)
    assert _still_checking(rpc, session, card)
    with pytest.raises(RpcError, match="Only a card that didn.t go can be tried again"):
        decide(rpc, card, "try_again")
    # Past Gmail's four minutes, Outlook's Outbox may still hold it: still checking.
    clock.now += timedelta(minutes=3, seconds=30)
    assert _still_checking(rpc, session, card)
    # Exchange sends it past six minutes.
    for mail in fake_microsoft.mailbox(OUTLOOK).mail:
        mail.folder = "sentitems" if mail.folder == "outbox" else mail.folder
    clock.now += timedelta(minutes=4, seconds=30)

    settled = _shown_when(rpc, session, card, lambda shown: shown["status"] != "unknown")
    assert settled["status"] == "sent"
    assert _stored(card).outcome == {"said": FOUND_IN_SENT}
    assert len(fake_microsoft.mailbox(OUTLOOK).sent) == 1


def test_a_gmail_send_its_search_lists_three_minutes_late_goes_once(
    rpc: Rpc,
    browser: TestClient,
    fake_openai: FakeOpenAI,
    fake_google: FakeGoogle,
    clock: MovableClock,
) -> None:
    connect_google(rpc, browser, fake_google, GMAIL)
    session, card = _proposed(rpc, fake_openai, "email_send", {"account": GMAIL, **TO_PRIYA})
    fake_google.lose_send_response = True
    fake_google.mailbox(GMAIL).searched_until = NOW * 1000 - 1
    decide(rpc, card, "approve")
    _wait_for(lambda: _scans(fake_google) == 1)

    clock.now += timedelta(minutes=2, seconds=30)
    assert _still_checking(rpc, session, card)
    # Gmail's search lists it at three minutes.
    fake_google.mailbox(GMAIL).searched_until = None
    clock.now += PAST_GMAILS_LAG

    settled = _shown_when(rpc, session, card, lambda shown: shown["status"] != "unknown")
    assert settled["status"] == "sent"
    assert _stored(card).outcome == {"said": FOUND_IN_SENT}
    assert len(fake_google.sent(GMAIL)) == 1


def test_try_again_after_outlook_refused_a_send_waits_only_until_a_cut_off_send_could_land(
    rpc: Rpc,
    browser: TestClient,
    fake_openai: FakeOpenAI,
    fake_microsoft: FakeMicrosoft,
    clock: MovableClock,
) -> None:
    connect_microsoft(rpc, browser, fake_microsoft, OUTLOOK)
    session, card = _proposed(rpc, fake_openai, "email_send", {"account": OUTLOOK, **TO_PRIYA})
    fake_microsoft.refuse_sends = True
    decide(rpc, card, "approve")
    assert updates_until_settled(rpc)[-1]["status"] == "failed"
    fake_microsoft.refuse_sends = False

    decide(rpc, card, "try_again")

    # Outlook refused the last try, so its Outbox holds nothing: Atlas checks only until a send
    # cut off in flight could have landed, not through Outlook's lag too.
    _shown_when(rpc, session, card, lambda shown: bool(shown.get("checking")))
    clock.now += timedelta(minutes=2, seconds=30)
    settled = _shown_when(rpc, session, card, lambda shown: shown["status"] != "sending")
    assert settled["status"] == "sent"
    assert len(fake_microsoft.mailbox(OUTLOOK).sent) == 1


def test_a_google_meeting_whose_answer_was_lost_is_found_by_its_event_id(
    rpc: Rpc, browser: TestClient, fake_openai: FakeOpenAI, fake_google: FakeGoogle
) -> None:
    connect_google(rpc, browser, fake_google, GMAIL)
    _, card = _proposed(rpc, fake_openai, "EditCalendarEvent", {"account": GMAIL, **MEETING})
    fake_google.lose_event_response = True

    decide(rpc, card, "approve")

    settled = updates_until_settled(rpc)[-1]
    assert (settled["status"], settled["result_id"]) == ("sent", card["id"])
    [made] = fake_google.calendar(GMAIL).changes
    assert (made.method, made.event_id) == ("POST", card["id"])
    assert _stored(card).outcome == {"said": FOUND_ON_CALENDAR}


def test_an_outlook_meeting_whose_answer_was_lost_is_found_by_its_mark(
    rpc: Rpc, browser: TestClient, fake_openai: FakeOpenAI, fake_microsoft: FakeMicrosoft
) -> None:
    connect_microsoft(rpc, browser, fake_microsoft, OUTLOOK)
    _, card = _proposed(rpc, fake_openai, "EditCalendarEvent", {"account": OUTLOOK, **MEETING})
    fake_microsoft.lose_event_response = True

    decide(rpc, card, "approve")

    settled = updates_until_settled(rpc)[-1]
    [(how, event_id, body)] = fake_microsoft.calendar(OUTLOOK).changes
    assert (how, body["transactionId"]) == ("POST", card["id"])
    assert (settled["status"], settled["result_id"]) == ("sent", event_id)
    assert _stored(card).outcome == {"said": FOUND_ON_CALENDAR}


def test_a_send_the_engine_stopped_during_is_found_after_it_starts_again(
    fake_openai: FakeOpenAI, fake_google: FakeGoogle, clock: MovableClock
) -> None:
    held = Hold()
    app = create_app(
        openai=fake_openai.client(), providers=Providers(fake_google.provider()), clock=clock
    )
    with rep_client(app) as client, client.websocket_connect("/ws") as socket:
        first = Rpc(socket)
        connect_google(first, client, fake_google, GMAIL)
        _, card = _proposed(first, fake_openai, "email_send", {"account": GMAIL, **TO_PRIYA})
        fake_google.send_hold = held
        decide(first, card, "approve")
        held.wait_reached()
    # Gmail sent it as the engine stopped.
    fake_google.send_hold = None
    fake_google.mailbox(GMAIL).add(
        Mail(
            "t-sent",
            sender=GMAIL,
            subject="Contract",
            received=NOW * 1000,
            rfc_id=f"<{card['id']}@acme.com>",
            labels=("SENT",),
        )
    )

    app = create_app(
        openai=fake_openai.client(), providers=Providers(fake_google.provider()), clock=clock
    )
    with rep_client(app) as restarted, restarted.websocket_connect("/ws"):
        _wait_for(lambda: _stored(card).status == "sent")
    assert _stored(card).outcome == {"said": FOUND_IN_SENT}
    assert fake_google.sent(GMAIL) == []


def test_a_send_found_after_the_engine_starts_again_wakes_atlas_in_its_chat(
    fake_openai: FakeOpenAI, fake_google: FakeGoogle, clock: MovableClock
) -> None:
    """formal/chat_cards found it (WokenWithItsOutcome): the look at start settled the card and
    published it, but never woke the chat, as `_execute`'s own look does."""
    held = Hold()
    app = create_app(
        openai=fake_openai.client(), providers=Providers(fake_google.provider()), clock=clock
    )
    with rep_client(app) as client, client.websocket_connect("/ws") as socket:
        first = Rpc(socket)
        connect_google(first, client, fake_google, GMAIL)
        _, card = _proposed(first, fake_openai, "email_send", {"account": GMAIL, **TO_PRIYA})
        fake_google.send_hold = held
        decide(first, card, "approve")
        held.wait_reached()
    fake_google.send_hold = None
    fake_google.mailbox(GMAIL).add(
        Mail(
            "t-sent",
            sender=GMAIL,
            subject="Contract",
            received=NOW * 1000,
            rfc_id=f"<{card['id']}@acme.com>",
            labels=("SENT",),
        )
    )
    asked = len(fake_openai.requests)
    fake_openai.reply(ToolCall("SendToUser", {"content": "It went.", "end_turn": True}))

    app = create_app(
        openai=fake_openai.client(), providers=Providers(fake_google.provider()), clock=clock
    )
    with rep_client(app) as restarted, restarted.websocket_connect("/ws"):
        _wait_for(lambda: _stored(card).status == "sent")
        told = until(
            lambda: [
                body
                for body in map(json.dumps, fake_openai.requests[asked:])
                if "pressed Send" in body
            ]
        )
    assert len(told) == 1
    assert fake_google.sent(GMAIL) == []


def test_a_send_the_engine_stopped_during_shows_atlas_checking_until_it_could_no_longer_land(
    fake_openai: FakeOpenAI, fake_google: FakeGoogle, clock: MovableClock
) -> None:
    held = Hold()
    app = create_app(
        openai=fake_openai.client(), providers=Providers(fake_google.provider()), clock=clock
    )
    with rep_client(app) as client, client.websocket_connect("/ws") as socket:
        first = Rpc(socket)
        connect_google(first, client, fake_google, GMAIL)
        session, card = _proposed(first, fake_openai, "email_send", {"account": GMAIL, **TO_PRIYA})
        fake_google.send_hold = held
        decide(first, card, "approve")
        held.wait_reached()
    fake_google.send_hold = None

    app = create_app(
        openai=fake_openai.client(), providers=Providers(fake_google.provider()), clock=clock
    )
    with rep_client(app) as restarted, restarted.websocket_connect("/ws") as socket:
        rpc = Rpc(socket)
        _wait_for(lambda: _scans(fake_google) == 1)
        shown = _shown(rpc, session, card)
        assert (shown["status"], shown["checking"], shown["problem"]) == ("unknown", True, None)
        [task] = rpc.call("task.list", {"session_id": session})["tasks"]
        assert task["wait_reason"] != "reconciliation"
        clock.now += PAST_GMAILS_LAG
        _wait_for(lambda: _stored(card).status == "failed")
    assert fake_google.sent(GMAIL) == []


def test_a_crash_settling_a_found_send_leaves_its_card_and_step_agreeing(
    rpc: Rpc,
    browser: TestClient,
    fake_openai: FakeOpenAI,
    fake_google: FakeGoogle,
    clock: MovableClock,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    connect_google(rpc, browser, fake_google, GMAIL)
    session, card = _proposed(rpc, fake_openai, "email_send", {"account": GMAIL, **TO_PRIYA})
    fake_google.lose_send_response = True
    fake_google.fail_gmail_after(GMAIL, 0, 503)
    decide(rpc, card, "approve")
    assert updates_until_settled(rpc)[-1]["status"] == "unknown"
    [asked] = rpc.call("task.list", {"session_id": session})["tasks"]
    assert asked["wait_reason"] == "reconciliation"

    def crashes(*_args: object, **_kwargs: object) -> None:
        raise RuntimeError("the engine stopped here")

    # The engine stops after Atlas found the email, part way through recording it.
    monkeypatch.setattr("atlas.store.approvals.settle_unknown", crashes)
    fake_google.heal_gmail(GMAIL)
    fake_google.mailbox(GMAIL).add(
        Mail(
            "t-sent",
            sender=GMAIL,
            subject="Contract",
            received=NOW * 1000,
            rfc_id=f"<{card['id']}@acme.com>",
            labels=("SENT",),
        )
    )
    app = create_app(
        openai=fake_openai.client(), providers=Providers(fake_google.provider()), clock=clock
    )
    with rep_client(app) as restarted, restarted.websocket_connect("/ws") as socket:
        _wait_for(lambda: _looked_up(fake_google) > 1)
        time.sleep(0.2)
        [task] = Rpc(socket).call("task.list", {"session_id": session})["tasks"]

    assert _stored(card).status == "unknown"
    [step] = [step for step in task["steps"] if step["call_id"] == "call-1"]
    assert step["status"] == "uncertain"


def _looked_up(fake_google: FakeGoogle) -> int:
    """How many times the engine looked for a sent email by its Message-ID."""
    return sum("rfc822msgid" in r.url.params.get("q", "") for r in fake_google.gmail_reads(GMAIL))
