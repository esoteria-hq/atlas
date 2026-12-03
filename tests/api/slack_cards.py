"""The user's Slack for the Slack draft card's tests: Rowan in Esoteria's workspace, a team channel,
a
channel shared with Acme holding Priya's question, and a chat run in which the model calls
DraftExternalMessage once for Slack, with the approval card it proposed and what became of
it."""

import json
from typing import Any

from fastapi.testclient import TestClient

from tests.api.rpc import Rpc
from tests.api.slack_chat import connect_slack
from tests.fakes.fake_openai import FakeOpenAI, ToolCall, conversation
from tests.fakes.fake_slack import FakeSlack, SlackMember, SlackWorkspace
from tests.fakes.slack_content import SlackChannel, SlackPost

type Json = dict[str, Any]

ESOTERIA = SlackWorkspace("T0ESO", "Esoteria", "esoteria")
ROWAN = SlackMember("U0ROWAN", "rowan@example.com", real_name="Rowan Holland", handle="rowan")
PRIYA = SlackMember("U0PRIYA", "priya@acme.com", real_name="Priya Rao", handle="priya")
SAM = SlackMember("U0SAM", "sam@example.com", real_name="Sam Lee", handle="sam")
# 2026-10-09 14:00 UTC, an hour before the test clock, and a reply to it a minute later.
ASKED = "1791554400.000100"
ANSWERED = "1791554460.000100"
TEAM = (
    PRIYA,
    SAM,
    SlackChannel("C0DEALS", "deals", members=("U0ROWAN", "U0SAM")),
    SlackChannel("C0ACME", "acme-deal", shared=True, members=("U0ROWAN", "U0PRIYA"), people=42),
    SlackPost("C0ACME", "U0PRIYA", ASKED, "Can we meet <@U0ROWAN> on Thursday?"),
    SlackPost("C0ACME", "U0ROWAN", ANSWERED, "Let me check", thread_ts=ASKED),
)
ASKED_LINK = "https://esoteria.slack.com/archives/C0ACME/p1791554400000100"
ANSWERED_LINK = (
    "https://esoteria.slack.com/archives/C0ACME/p1791554460000100"
    "?thread_ts=1791554400.000100&cid=C0ACME"
)


def connect_esoteria(rpc: Rpc, browser: TestClient, fake_slack: FakeSlack) -> None:
    """Rowan connects Esoteria's workspace, which holds TEAM."""
    connect_slack(rpc, browser, fake_slack, ESOTERIA, ROWAN)
    fake_slack.content(ESOTERIA).add(*TEAM)


def propose(fake_openai: FakeOpenAI, rpc: Rpc, arguments: Json) -> tuple[str, list[Json]]:
    """A chat run in which the model drafts a Slack message once (DraftExternalMessage, its
    words as `text` and files as `files` here, as the card shows them); the session and the run's
    events."""
    renamed = {"text": "body", "files": "attachments"}
    drafted = {"platform": "slack", **{renamed.get(k, k): v for k, v in arguments.items()}}
    fake_openai.reply(ToolCall("DraftExternalMessage", drafted, call_id="call-1"))
    fake_openai.reply("Done.")
    session_id = rpc.call("session.create")["session_id"]
    events = rpc.submit(session_id, "Send this requested Slack message: " + json.dumps(arguments))
    if any(e["type"] == "approval.request" for e in events):
        from tests.api.action_decisions import commit

        done = commit(fake_openai, rpc, events)
        events.append({"type": "approval.update", "payload": {"card": done}})
    return session_id, events


def card_of(events: list[Json]) -> Json:
    return next(e for e in events if e["type"] == "approval.request")["payload"]["card"]


def decide(rpc: Rpc, card: Json, decision: str, edits: Json | None = None) -> Json:
    params: Json = {
        "approval_id": card["id"],
        "decision": decision,
        "expected_revision": card.get("content_revision", 1),
    }
    if edits is not None:
        params["edits"] = edits
    return rpc.call("approval.decide", params)["card"]


def updates_until_settled(rpc: Rpc) -> list[Json]:
    """The approval.update events up to the one with a final status."""
    updates: list[Json] = []
    while not updates or updates[-1]["status"] in ("pending", "sending"):
        event = rpc.event()
        if event["type"] == "approval.update":
            updates.append(event["payload"]["card"])
    return updates


def tool_output(fake_openai: FakeOpenAI) -> Json:
    item = next(
        item
        for item in conversation(fake_openai.requests[1])
        if item.get("call_id") == "call-1" and item["type"] == "function_call_output"
    )
    return json.loads(item["output"])


def action_outcome(events: list[Json]) -> Json:
    """The exact card's recorded provider outcome after the conformance test's Send click."""
    return next(e["payload"]["card"] for e in reversed(events) if e["type"] == "approval.update")
