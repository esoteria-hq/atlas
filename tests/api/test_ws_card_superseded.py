"""WebSocket integration tests for atomic `superseded` redrafts across chat draft kinds."""

import json
from contextlib import closing
from typing import Any

from fastapi.testclient import TestClient

from atlas import config
from atlas.store import approvals
from atlas.store.db import connect
from tests.api.google_accounts import connect_google
from tests.api.rpc import Rpc
from tests.api.slack_cards import connect_esoteria
from tests.fakes.fake_google import FakeGoogle
from tests.fakes.fake_openai import FakeOpenAI, ToolCall, conversation
from tests.fakes.fake_slack import FakeSlack
from tests.fakes.reviewer import hold_what_reaches_people

type Json = dict[str, Any]

ACCOUNT = "rowan@example.com"


def _proposed(events: list[Json]) -> Json:
    return next(e for e in events if e["type"] == "approval.request")["payload"]["card"]


def _updates_for(events: list[Json], card_id: str) -> list[Json]:
    return [
        e["payload"]["card"]
        for e in events
        if e["type"] == "approval.update" and e["payload"]["card"]["id"] == card_id
    ]


def test_new_email_redraft_emits_superseded_outcome_and_reports_to_model(
    rpc: Rpc, browser: TestClient, fake_google: FakeGoogle, fake_openai: FakeOpenAI
) -> None:
    connect_google(rpc, browser, fake_google, ACCOUNT, name="Rowan Holland")
    session_id = rpc.call("session.create")["session_id"]

    fake_openai.reply(
        ToolCall(
            "email_send",
            {"to": ["priya@brightwater.com"], "subject": "Q2 Plan", "body": "Draft one."},
            call_id="c1",
        )
    )
    fake_openai.reply("Drafted the first email.")
    first = _proposed(rpc.submit(session_id, "Draft an email to Priya about Q2 Plan."))

    fake_openai.reply(
        ToolCall(
            "email_send",
            {"to": ["priya@brightwater.com"], "subject": "Q2 Plan", "body": "Draft two, shorter."},
            call_id="c2",
        )
    )
    fake_openai.reply("Updated the email draft.")
    events = rpc.submit(session_id, "Make it shorter.")
    second = _proposed(events)

    waiting = rpc.call("approval.list")["cards"]
    assert [card["id"] for card in waiting] == [second["id"]]

    updates = _updates_for([*events, *rpc.received()], first["id"])
    assert updates
    superseded = updates[-1]
    assert superseded["status"] == "dismissed"
    assert superseded["lifecycle"]["problem"] == f"Superseded by a newer draft ({second['id']})."
    assert superseded["outcome"]["state"] == "superseded"
    assert superseded["outcome"]["word"] == "Superseded"
    assert superseded["outcome"]["reason"] == {"kind": "superseded", "by_card_id": second["id"]}

    fake_openai.reply("Sure, only the second draft is waiting.")
    rpc.submit(session_id, "What happened to the first draft?")
    transcript = json.dumps(conversation(fake_openai.requests[-1]))
    expected = f"superseded by card {second['id']} (withdrawn; only the newer draft waits)"
    assert expected in transcript


def test_slack_channel_redraft_supersedes_earlier_pending_draft(
    rpc: Rpc, browser: TestClient, fake_slack: FakeSlack, fake_openai: FakeOpenAI
) -> None:
    connect_esoteria(rpc, browser, fake_slack)
    session_id = rpc.call("session.create")["session_id"]

    fake_openai.reply(
        ToolCall("slack_send", {"channel": "#acme-deal", "text": "Draft v1"}, call_id="s1")
    )
    fake_openai.reply("Drafted Slack message.")
    first = _proposed(rpc.submit(session_id, "Draft a message in #acme-deal."))

    fake_openai.reply(
        ToolCall("slack_send", {"channel": "#acme-deal", "text": "Draft v2"}, call_id="s2")
    )
    fake_openai.reply("Redrafted Slack message.")
    events = rpc.submit(session_id, "Update that Slack draft to v2.")
    second = _proposed(events)

    waiting = rpc.call("approval.list")["cards"]
    assert [card["id"] for card in waiting] == [second["id"]]
    updates = _updates_for([*events, *rpc.received()], first["id"])
    assert updates[-1]["outcome"]["state"] == "superseded"
    assert updates[-1]["outcome"]["word"] == "Superseded"
    assert updates[-1]["outcome"]["reason"] == {"kind": "superseded", "by_card_id": second["id"]}


def test_calendar_redraft_supersedes_and_respects_user_edits(
    rpc: Rpc, browser: TestClient, fake_google: FakeGoogle, fake_openai: FakeOpenAI
) -> None:
    config.save_rep_timezone("America/New_York")
    connect_google(rpc, browser, fake_google, ACCOUNT, name="Rowan Holland")
    hold_what_reaches_people(fake_openai)
    session_id = rpc.call("session.create")["session_id"]

    fake_openai.reply(
        ToolCall(
            "EditCalendarEvent",
            {
                "action": "create",
                "title": "Acme Kickoff",
                "start": "2026-10-12T10:00:00",
                "end": "2026-10-12T10:30:00",
                "attendees": ["priya@brightwater.com"],
            },
            call_id="cal-1",
        )
    )
    fake_openai.reply("Proposed the kickoff invite.")
    first = _proposed(rpc.submit(session_id, "Schedule Acme Kickoff with Priya at 10am."))

    fake_openai.reply(
        ToolCall(
            "EditCalendarEvent",
            {
                "action": "create",
                "title": "Acme Kickoff",
                "start": "2026-10-12T14:00:00",
                "end": "2026-10-12T14:30:00",
                "attendees": ["priya@brightwater.com"],
            },
            call_id="cal-2",
        )
    )
    fake_openai.reply("Moved the proposed invite to 2pm.")
    events = rpc.submit(session_id, "Actually make it 2pm instead.")
    second = _proposed(events)

    assert [card["id"] for card in rpc.call("approval.list")["cards"]] == [second["id"]]
    updates = _updates_for([*events, *rpc.received()], first["id"])
    assert updates[-1]["outcome"]["state"] == "superseded"
    assert updates[-1]["outcome"]["reason"] == {"kind": "superseded", "by_card_id": second["id"]}

    with closing(connect()) as database:
        second_card = approvals.find_card(database, second["id"])
        assert second_card is not None
        updated = {**second_card.payload, "description": "Bring Q4 deck"}
        approvals.revise(database, second["id"], updated)

    fake_openai.reply(
        ToolCall(
            "EditCalendarEvent",
            {
                "action": "create",
                "title": "Acme Kickoff",
                "start": "2026-10-12T16:00:00",
                "end": "2026-10-12T16:30:00",
                "attendees": ["priya@brightwater.com"],
            },
            call_id="cal-3",
        )
    )
    fake_openai.reply("Kept your edited invite.")
    rpc.submit(session_id, "Try 4pm.")

    assert [card["id"] for card in rpc.call("approval.list")["cards"]] == [second["id"]]
