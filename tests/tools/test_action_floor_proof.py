"""The real action decision answers as its Lean model does (formal/action_floor), whose proof
`floorHolds` says no card the floor keeps is passed on to Auto Review whatever the user's settings.
Each representative card of the model's table is built for real and run through
`when_a_card_is_made.at_once` under every setting the table lists; the answers must match, and a
card the table marks kept is never passed on. A card reaching people that is passed on goes to the
real Auto Review gate with a reviewer that allows everything, so the answer says whether it met
the reviewer or went on the user's level unreviewed (`sends.skips_review`). The table is Lean's
own output (`scripts/formal.py check action_floor` regenerates and compares it)."""

import asyncio
import json
import sqlite3
import uuid
from dataclasses import dataclass
from pathlib import Path
from typing import Any, cast

import pytest

from atlas.memory.store import MemoryStore
from atlas.store import auto_review_rules, run_kind, sessions, tasks, text_allowances
from atlas.store.approvals import Card, create_card
from atlas.store.permission_levels import PermissionLevel
from atlas.store.requested_actions import Allowed
from atlas.store.run_kind import Run
from atlas.tools import auto_review_gate, financial_data_guard, outside_content
from atlas.tools.action_decision import sends, when_a_card_is_made
from atlas.tools.action_decision.floor import keeps_its_card
from atlas.tools.registry import JsonObject, ToolContext
from atlas.tools.tool_context import ActionContext, DecisionContext, DispatchedCall, RunContext
from tests.fakes.scripted_reviewer import ScriptedReviewer, allow

TABLE = json.loads(
    (Path(__file__).resolve().parents[2] / "formal/action_floor/table.json").read_text()
)
NOW = 1791532800.0
EMAIL: JsonObject = {
    "to": ["sam@acme.com"],
    "cc": [],
    "bcc": [],
    "subject": "Pilot",
    "body": "Shall we start Monday?",
    "attachments": [],
}
SLACK: JsonObject = {
    "destination": {"channel_id": "C0DEALS", "kind": "channel", "label": "#deals", "members": 2},
    "text": "The pilot is signed.",
    "files": [],
}
TEXT: JsonObject = {
    "to": "+447700900123",
    "chat_id": "iMessage;-;+447700900123",
    "service": "iMessage",
    "text": "Running five minutes late.",
    "files": [],
}
ELEVEN = [f"guest{n}@acme.com" for n in range(11)]
MEETING: JsonObject = {
    "action": "create",
    "title": "Pilot kickoff",
    "attendees": [],
    "notify": False,
}


def _tool(tool: str, arguments: JsonObject, context: JsonObject | None = None) -> JsonObject:
    return {"tool": tool, "arguments": arguments, "context": context or {}, "evidence": None}


SHEET = {"spreadsheetId": "s-1"}
CARDS: dict[str, tuple[str, JsonObject]] = {
    "email to one person": ("email.send", EMAIL),
    "email to eleven people": ("email.send", {**EMAIL, "to": ELEVEN}),
    "email with an attachment": ("email.send", {**EMAIL, "attachments": [{"name": "deck.pdf"}]}),
    "email linking a private file": (
        "email.send",
        {**EMAIL, "body": "The deck: https://docs.google.com/presentation/d/abc/edit"},
    ),
    "email whose subject links a private file": (
        "email.send",
        {**EMAIL, "subject": "The deck https://docs.google.com/presentation/d/abc/edit"},
    ),
    "email carrying bank data": (
        "email.send",
        {**EMAIL, "body": "Wire to routing number: 021000021, account number: 9876543210"},
    ),
    "campaign email": ("email.send", {**EMAIL, "footer": "Esoteria, 1 Main St"}),
    "slack message": ("slack.send", SLACK),
    "slack message to a big channel": (
        "slack.send",
        {**SLACK, "destination": {**SLACK["destination"], "members": 42}},
    ),
    "slack message notifying everyone": ("slack.send", {**SLACK, "text": "<!here> signed"}),
    "slack message with a file": ("slack.send", {**SLACK, "files": [{"name": "deck.pdf"}]}),
    "slack message carrying bank data": (
        "slack.send",
        {**SLACK, "text": "IBAN: DE89370400440532013000"},
    ),
    "text to one person": ("imessage.send", TEXT),
    "text to a group": ("imessage.send", {**TEXT, "to": None, "group": True, "people": ELEVEN}),
    "text with a file": ("imessage.send", {**TEXT, "files": [{"name": "deck.pdf"}]}),
    "text carrying bank data": (
        "imessage.send",
        {**TEXT, "text": "Plaid token access-production-550e8400-e29b-41d4-a716-446655440000"},
    ),
    "website send": ("browser.send", {"button": "Submit", "page": "https://acme.example/form"}),
    "website payment": ("browser.send", {"button": "Pay now", "page": "https://acme.example/pay"}),
    "website send carrying bank data": (
        "browser.send",
        {
            "button": "Submit",
            "page": "https://acme.example/form",
            "fields": {"routing_number": "021000021"},
        },
    ),
    "private calendar entry": ("calendar.change", MEETING),
    "invite to a few guests": (
        "calendar.change",
        {**MEETING, "attendees": ["sam@acme.com", "dana@acme.com"], "notify": True},
    ),
    "invite to eleven guests": (
        "calendar.change",
        {**MEETING, "attendees": ELEVEN, "notify": True},
    ),
    "silent entry with eleven guests": ("calendar.change", {**MEETING, "attendees": ELEVEN}),
    "cancelled meeting": (
        "calendar.change",
        {**MEETING, "action": "cancel", "attendees": ["sam@acme.com"], "notify": True},
    ),
    "crm change": ("crm.change", {"object": "deal", "id": "d-1", "changes": {"stage": "won"}}),
    "private note": ("notes.append", {"text": "Pilot starts Monday", "shared": False}),
    "file share": (
        "tool.action",
        _tool("ShareFile", {"file_id": "f-1", "file_name": "Acme notes", "people": ["d@acme.com"]}),
    ),
    "rolodex delete": (
        "tool.action",
        _tool("DeleteSlackMessage", {"channel": "C0DEALS", "ts": "1791532800.000100"}),
    ),
    "campaign list": (
        "tool.action",
        _tool("CreateInstantlyCampaign", {"name": "Q4 pilots", "leads": ELEVEN}),
    ),
    "app change": (
        "tool.action",
        _tool("RunAppAction", {"app": "hubspot", "action": "update_deal", "arguments": {}}),
    ),
    "app change for exact review": (
        "tool.action",
        _tool(
            "RunAppAction",
            {"app": "hubspot", "action": "merge_contacts", "arguments": {}},
            {"requires_exact_review": True},
        ),
    ),
    "raw sheet edit": (
        "tool.action",
        _tool(
            "RunGoogleMethod",
            {"method": "sheets.spreadsheets.values.update", "parameters": SHEET, "body": {}},
        ),
    ),
    "raw sheet delete": (
        "tool.action",
        _tool(
            "RunGoogleMethod",
            {
                "method": "sheets.spreadsheets.batchUpdate",
                "parameters": SHEET,
                "body": {"requests": [{"deleteSheet": {"sheetId": 1}}]},
            },
        ),
    ),
    "screen click on ordinary button": (
        "tool.action",
        _tool(
            "ClickComputerScreen",
            {"observation_id": "obs-1", "x": 320, "y": 240},
            {"target": {"role": "AXButton", "title": "Next"}},
        ),
    ),
    "screen click on send button": (
        "tool.action",
        _tool(
            "ClickComputerScreen",
            {"observation_id": "obs-1", "x": 320, "y": 240},
            {"target": {"role": "AXButton", "title": "Send"}},
        ),
    ),
    "screen click on unnamed target": (
        "tool.action",
        _tool(
            "ClickComputerScreen",
            {"observation_id": "obs-1", "x": 320, "y": 240},
            {"target": {"role": "AXButton"}},
        ),
    ),
    "screen drag": (
        "tool.action",
        _tool(
            "DragComputerScreen",
            {"observation_id": "obs-1", "start_x": 100, "start_y": 100, "end_x": 300, "end_y": 200},
        ),
    ),
    "screen destructive shortcut": (
        "tool.action",
        _tool(
            "PressKeyOnComputerScreen",
            {"observation_id": "obs-1", "key": "cmd+shift+delete"},
        ),
    ),
    "screen control lease": (
        "screen_control.lease",
        {
            "tool": "LookAtComputerScreen",
            "arguments": {},
            "device_id": "mac-1",
            "device_name": "Rowan's MacBook Pro",
            "platform": "macos",
            "shortcut": "Cmd+Shift+Escape",
            "task_id": "task-1",
        },
    ),
    "credits spend": ("credits.spend", {"app": "Apollo", "estimated_credits": 40.0}),
}
DIRECT = {"email.send": "SendEmail", "slack.send": "SendSlackMessage"}
DISPATCHED = {"when_card_runs": "RunAppAction", "other": "DraftExternalMessage"}


@dataclass(frozen=True)
class Setting:
    """One setting as the table names it: `<level> <review required><guarded><run keeps
    cards> <dispatched> <drafts off><text allowed><Atlas's own><a rule names its recipients><read
    outside content><read private financial data>`."""

    level: str
    review_required: bool
    guarded: bool
    run_keeps_cards: bool
    dispatched: str
    drafts_off: bool
    text_allowed: bool
    atlas_own: bool
    rule_covers: bool
    read_outside: bool
    read_finance: bool

    @classmethod
    def named(cls, name: str) -> "Setting":
        level, run, dispatched, user = name.split()
        review, guarded, keeps = (flag == "1" for flag in run)
        drafts_off, text_allowed, atlas_own, rule_covers, read_outside, read_finance = (
            flag == "1" for flag in user
        )
        return cls(
            level,
            review,
            guarded,
            keeps,
            dispatched,
            drafts_off,
            text_allowed,
            atlas_own,
            rule_covers,
            read_outside,
            read_finance,
        )


@pytest.fixture
def database(database_in_memory: sqlite3.Connection) -> sqlite3.Connection:
    return database_in_memory


@pytest.fixture
def setting(monkeypatch: pytest.MonkeyPatch) -> list[Setting]:
    now: list[Setting] = []

    def keeps_cards(*_args: object) -> bool:
        return now[0].run_keeps_cards

    def drafts_off(*_args: object) -> bool:
        return now[0].drafts_off

    def text_allowed(*_args: object) -> bool:
        return now[0].text_allowed

    def nobody_allowed(*_args: object) -> bool:
        return False

    def rule_saved(*_args: object, **_kwargs: object) -> bool:
        return now[0].rule_covers

    def read_outside(*_args: object) -> bool:
        return now[0].read_outside

    def read_finance(*_args: object) -> bool:
        return now[0].read_finance

    def run(*_args: object, **_kwargs: object) -> Run:
        started_by = "atlas_initiated" if now[0].atlas_own else "user_request"
        return Run(trigger="chat", root_trigger="chat", started_by=started_by, session="chat")

    monkeypatch.setattr(sends, "drafts_only", keeps_cards)
    monkeypatch.setattr(sends, "brings_no_card", keeps_cards)
    monkeypatch.setattr(sends.permission_levels, "drafts_off", drafts_off)
    monkeypatch.setattr(text_allowances, "without_asking", text_allowed)
    monkeypatch.setattr(text_allowances, "allowed", nobody_allowed)
    monkeypatch.setattr(auto_review_rules, "allows", rule_saved)
    monkeypatch.setattr(run_kind, "of", run)
    monkeypatch.setattr(outside_content, "read", read_outside)
    monkeypatch.setattr(financial_data_guard, "read", read_finance)
    reviewed = auto_review_gate.as_its_card_runs

    async def passed_on(card: Card, context: ToolContext) -> Any:
        return await reviewed(card, context) if sends.reaches_people(card) else PASSED_ON

    monkeypatch.setattr(auto_review_gate, "as_its_card_runs", passed_on)
    return now


PASSED_ON = object()


def _task(database: sqlite3.Connection) -> tasks.Task:
    session = uuid.uuid4().hex
    sessions.create_session(database, session, source="chat", model="gpt-6-luna", now=NOW)
    message = sessions.add_message(database, session, sessions.Message("user", "Go"), now=NOW)
    return tasks.begin(
        database,
        session_id=session,
        message_id=message,
        instruction="Go",
        trigger="chat",
        toolset="chat",
        owner="runner",
        now=NOW,
    )


def _context(database: sqlite3.Connection, task: tasks.Task, kind: str, s: Setting) -> ToolContext:
    async def authorize(_name: str, _arguments: JsonObject, _context: ToolContext) -> None:
        return None

    tool = (
        DIRECT.get(kind, "SendEmail") if s.dispatched == "direct_send" else DISPATCHED[s.dispatched]
    )
    return ToolContext(
        session_id=task.session_id,
        memory=MemoryStore(),
        database=database,
        run_state=RunContext(trigger="chat", tool_call_id="call-1", task=task),
        decision=DecisionContext(
            authorize=authorize,
            authority_guard=(lambda: None) if s.guarded else None,
            dispatched=DispatchedCall(tool, {}, asks_approval=False),
            auto_review=ScriptedReviewer(otherwise=allow()),
        ),
        action=ActionContext(
            permission_level=None if s.level == "none" else cast(PermissionLevel, s.level),
            review_required=s.review_required,
        ),
    )


def test_the_real_decision_answers_as_the_lean_model_for_every_card_and_setting(
    database: sqlite3.Connection, setting: list[Setting]
) -> None:
    assert set(CARDS) == set(TABLE["cards"]), "the Python and Lean cards differ"
    task = _task(database)
    settings = [Setting.named(name) for name in TABLE["settings"]]
    differ: list[str] = []

    async def answers(card: Card) -> str:
        found = ""
        for s in settings:
            setting[:] = [s]
            decided = await when_a_card_is_made.at_once(
                card, _context(database, task, card.kind, s)
            )
            found += _answer(decided)
        return found

    for name, (kind, payload) in CARDS.items():
        card = create_card(
            database,
            session_id=task.session_id,
            tool_call_id="call-1",
            connection_id="connection-1",
            account="maya@northwind.io",
            kind=kind,  # pyright: ignore[reportArgumentType] - the table's kinds are card kinds
            payload=payload,
            summary=name,
            now=NOW,
        )
        expected = TABLE["cards"][name]
        found = asyncio.run(answers(card))
        if expected["kept"]:
            assert set(found) == {"0"}, f"{name}: the floor keeps it, yet it was passed on"
        for s, lean, real in zip(TABLE["settings"], expected["passed_on"], found, strict=True):
            if lean != real:
                differ.append(f"{name} under {s}: Lean {lean}, Python {real}")
    assert not differ, "\n".join(differ[:20])


def _answer(decided: object) -> str:
    """The Lean model's `answer` for what `at_once` decided: "0" the card waits, "1" it is passed
    on and met the reviewer (or, reaching nobody, is passed on), "2" it went on the user's level
    with no review."""
    if decided is None:
        return "0"
    if decided is PASSED_ON or decided == Allowed("auto_review"):
        return "1"
    return "2"


def test_every_card_the_lean_model_keeps_keeps_its_card_for_quiet_too() -> None:
    missed = [
        name
        for name, (kind, payload) in CARDS.items()
        if TABLE["cards"][name]["kept"] and not keeps_its_card(kind, payload)
    ]

    assert not missed, f"the floor keeps these, yet a quiet reason would hide them: {missed}"
