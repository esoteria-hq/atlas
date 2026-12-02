"""A draft of Atlas's own work whose every recipient the user's Allow automatically rule names
goes as its direct send would, through Auto Review (`action_decision.send_rules.covered`, read by
`sends.goes_now`), asked at `when_a_card_is_made.at_once` with an in-memory database and a
scripted reviewer: the rule a draft card's menu or a Lessons offer's yes saves covers exactly
those people, or each person alone; the floor still keeps the card for a file or a private link;
and a chat's draft keeps its card ("Email, Slack and texts: a draft card unless ... a rule covers
it", AGENTS.md; docs/adr/2026-10-29-auto-review-checks-actions-under-a-code-floor.md, Amended
2026-11-20)."""

import asyncio
import sqlite3
import uuid
from collections.abc import Iterator
from contextlib import closing
from datetime import UTC, datetime

import pytest

from atlas.memory.store import MemoryStore
from atlas.store import sessions, tasks
from atlas.store.approvals import Card, create_card
from atlas.store.auto_review_rules import add_rule
from atlas.store.db import migrate
from atlas.store.requested_actions import Allowed
from atlas.tools.action_decision.decision import Review
from atlas.tools.action_decision.when_a_card_is_made import at_once
from atlas.tools.auto_review_calls import DispatchedCall
from atlas.tools.registry import JsonObject, ToolContext
from tests.fakes.scripted_reviewer import ScriptedReviewer, allow

NOW = 1791532800.0
TO_DANA = "Send emails from maya@northwind.io to dana@northwind.io without a draft card"
TO_RAJ = "Send emails from maya@northwind.io to raj@globex.com without a draft card"
TO_DEALS = "Send Slack messages from maya@northwind.io to #deals without a draft card"
TO_PRIYA = "Send Slack messages from maya@northwind.io to Priya Rao without a draft card"
DANA: JsonObject = {
    "to": ["dana@northwind.io"],
    "subject": "Re: Order form",
    "body": "Signed it in DocuSign.",
}
DEALS: JsonObject = {
    "destination": {"channel_id": "C0DEALS", "kind": "channel", "label": "#deals", "members": 4},
    "text": "The Northwind pilot is signed.",
}
# A rule: its words, or its words and the Slack conversation its draft card went to.
type Rule = str | tuple[str, str]


def _dm_with_priya(
    channel_id: str | None, *, shared: bool = False, member: str | None = None
) -> JsonObject:
    """A DM with a Priya Rao: the user's colleague's (D_OURS), another company's Priya Rao in
    Slack Connect (D_THEIRS, shared), or one not yet opened (None), kept to open with her member
    id; an open one with `member`, the one it is with, as a card proposed now keeps it."""
    destination = {
        "channel_id": channel_id,
        "kind": "dm",
        "label": "DM with Priya Rao",
        "shared": shared,
        "members": 2,
    }
    people = {"dm_members": [member]} if member else {}
    unopened = {} if channel_id else {"open_with": ["U_PRIYA"]}
    return {
        "destination": destination,
        "text": "Pricing is in the deck notes.",
        **people,
        **unopened,
    }


@pytest.fixture
def database() -> Iterator[sqlite3.Connection]:
    with closing(sqlite3.connect(":memory:", isolation_level=None)) as connection:
        connection.execute("PRAGMA foreign_keys=ON")
        migrate(connection)
        yield connection


def _draft(
    database: sqlite3.Connection,
    kind: str,
    payload: JsonObject,
    *,
    rules: tuple[Rule, ...],
    trigger: str,
    called_with: JsonObject | None = None,
) -> tuple[Allowed | Review | None, ScriptedReviewer, ToolContext]:
    """What `at_once` says of a DraftExternalMessage card of a run started by `trigger` ("event"
    for a Wake-up, "chat" for the user's chat) with the user's `rules`."""
    for rule in rules:
        words, conversation = (rule, None) if isinstance(rule, str) else rule
        add_rule(database, words, "allow_automatically", "card", now=NOW, conversation=conversation)
    session = uuid.uuid4().hex
    source = "chat" if trigger == "chat" else "job"
    sessions.create_session(database, session, source=source, model="gpt-6-luna", now=NOW)
    message = sessions.add_message(database, session, sessions.Message("user", "Go"), now=NOW)
    task = tasks.begin(
        database,
        session_id=session,
        message_id=message,
        instruction="Go",
        trigger=trigger,
        toolset="chat",
        owner="runner",
        now=NOW,
    )

    async def authorize(_name: str, _arguments: JsonObject, _context: ToolContext) -> None:
        return None

    reviewer = ScriptedReviewer(otherwise=allow())
    context = ToolContext(
        session_id=session,
        memory=MemoryStore(),
        database=database,
        trigger=trigger,
        clock=lambda: datetime.fromtimestamp(NOW, UTC),
        tool_call_id="call-1",
        task=task,
        authorize=authorize,
        authority_guard=lambda: None,
        permission_level="auto_review",
        auto_review=reviewer,
        dispatched=DispatchedCall(
            "DraftExternalMessage",
            payload if called_with is None else called_with,
            asks_approval=False,
        ),
    )
    card: Card = create_card(
        database,
        session_id=session,
        tool_call_id="call-1",
        connection_id=None,
        account="maya@northwind.io",
        kind=kind,  # pyright: ignore[reportArgumentType] - the tests pass the Literal's values as plain strings
        payload=payload,
        summary="Pilot follow-up",
        now=NOW,
    )
    return asyncio.run(at_once(card, context)), reviewer, context


@pytest.mark.parametrize(
    ("why", "kind", "payload", "rules", "goes"),
    [
        ("the person a rule names", "email.send", DANA, (TO_DANA,), True),
        (
            "the person a rule names, their address written in capitals",
            "email.send",
            {**DANA, "to": ["Dana@Northwind.io"]},
            (TO_DANA,),
            True,
        ),
        (
            "each person by their own rule",
            "email.send",
            {**DANA, "cc": ["raj@globex.com"]},
            (TO_DANA, TO_RAJ),
            True,
        ),
        ("the channel a rule names", "slack.send", DEALS, ((TO_DEALS, "C0DEALS"),), True),
        (
            "a channel's name a rule saved with no conversation names",
            "slack.send",
            DEALS,
            (TO_DEALS,),
            False,
        ),
        (
            "the DM a rule names",
            "slack.send",
            _dm_with_priya("D_OURS"),
            ((TO_PRIYA, "D_OURS"),),
            True,
        ),
        (
            "another person of the same name, in a DM no rule names",
            "slack.send",
            _dm_with_priya("D_THEIRS", shared=True),
            ((TO_PRIYA, "D_OURS"),),
            False,
        ),
        (
            "the person a rule names, in a DM not yet opened",
            "slack.send",
            _dm_with_priya(None),
            ((TO_PRIYA, "U_PRIYA"),),
            True,
        ),
        (
            "the person a rule names, in the DM the rule's first message opened",
            "slack.send",
            _dm_with_priya("D_OURS", member="U_PRIYA"),
            ((TO_PRIYA, "U_PRIYA"),),
            True,
        ),
        (
            "another person of the same name, whose DM is open",
            "slack.send",
            _dm_with_priya("D_THEIRS", shared=True, member="U_PRIYA_ACME"),
            ((TO_PRIYA, "U_PRIYA"),),
            False,
        ),
        (
            "a person no rule names",
            "email.send",
            {**DANA, "to": ["raj@globex.com"]},
            (TO_DANA,),
            False,
        ),
        (
            "that person and another",
            "email.send",
            {**DANA, "cc": ["raj@globex.com"]},
            (TO_DANA,),
            False,
        ),
        (
            "that person and a name that isn't an address, which the send still carries",
            "email.send",
            {**DANA, "to": ["dana@northwind.io", "sales-team"]},
            (TO_DANA,),
            False,
        ),
        ("no rule", "email.send", DANA, (), False),
        (
            "an attachment",
            "email.send",
            {**DANA, "attachments": [{"name": "form.pdf"}]},
            (TO_DANA,),
            False,
        ),
        (
            "a private file's link",
            "email.send",
            {**DANA, "body": "The form: https://docs.google.com/document/d/abc123/edit"},
            (TO_DANA,),
            False,
        ),
        (
            "a private file's link in the subject",
            "email.send",
            {**DANA, "subject": "Pricing https://docs.google.com/spreadsheets/d/abc/edit"},
            (TO_DANA,),
            False,
        ),
        (
            "a private file's link in the user's signature",
            "email.send",
            {**DANA, "signature": '<a href="https://drive.google.com/file/d/x/view">Prices</a>'},
            (TO_DANA,),
            False,
        ),
        (
            "a private file's link written with no scheme",
            "email.send",
            {**DANA, "body": "The form: docs.google.com/document/d/abc123/edit"},
            (TO_DANA,),
            False,
        ),
        (
            "a shortened link, which may lead to a private file",
            "email.send",
            {**DANA, "body": "The form: bit.ly/3xYzAb"},
            (TO_DANA,),
            False,
        ),
    ],
)
def test_a_wake_ups_draft_goes_through_auto_review_only_to_people_the_users_rules_cover(
    database: sqlite3.Connection,
    why: str,
    kind: str,
    payload: JsonObject,
    rules: tuple[Rule, ...],
    goes: bool,
) -> None:
    answer, reviewer, context = _draft(database, kind, payload, rules=rules, trigger="event")

    assert context.run.atlas_own
    assert answer == (Allowed("auto_review") if goes else None), why
    assert len(reviewer.asked) == int(goes), why


def test_a_chats_draft_to_the_person_a_rule_covers_still_waits_for_the_users_send(
    database: sqlite3.Connection,
) -> None:
    """In a chat the draft card is what the user asked to see; a send the rule covers is the
    model's SendEmail, as Grok Bot's chat does it (DraftExternalMessage's description)."""
    answer, reviewer, context = _draft(
        database, "email.send", DANA, rules=(TO_DANA,), trigger="chat"
    )

    assert not context.run.atlas_own
    assert answer is None
    assert reviewer.asked == []


def test_the_reviewer_sees_who_a_thread_reply_goes_to_though_its_call_named_nobody(
    database: sqlite3.Connection,
) -> None:
    """A reply on a thread names no `to`: the engine finds its recipients, and the reviewer
    judging it under the user's rule reads them, not only the call's words."""
    reply = {"thread_id": "t-1", "body": "Signed it in DocuSign."}

    answer, reviewer, _ = _draft(
        database, "email.send", DANA, rules=(TO_DANA,), trigger="event", called_with=reply
    )

    assert answer == Allowed("auto_review")
    [call] = reviewer.asked
    assert call.arguments["recipients"] == ["dana@northwind.io"]
    assert call.arguments["body"] == "Signed it in DocuSign."
