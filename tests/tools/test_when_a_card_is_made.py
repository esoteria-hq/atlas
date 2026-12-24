"""The action decision when a call's card is made, asked at its interface (`decide_card`,
`typed_yes`), one test per rule."""

import asyncio
import json
import sqlite3
import uuid
from collections.abc import Callable
from dataclasses import replace
from datetime import UTC, datetime

import pytest

from atlas.authority import AuthorityChanged
from atlas.card_kinds import AUTO_REVIEW_CARD
from atlas.memory.store import MemoryStore
from atlas.store import action_reviews, permission_levels, sessions, tasks, text_allowances
from atlas.store.approvals import Card, create_card, find_card
from atlas.store.auto_review_rules import add_rule
from atlas.store.connections import save_connection
from atlas.store.permission_levels import PermissionLevel
from atlas.store.requested_actions import ASKED, Allowed
from atlas.store.task_directions import add_authority
from atlas.tools import typed_yes
from atlas.tools.action_decision.carry_out import carry_out
from atlas.tools.action_decision.decision import (
    AsksInChat,
    CardDecision,
    GoesNow,
    LeftToCheck,
    Refused,
    Review,
    Stacked,
    WaitsInParentChat,
    WaitsOnCard,
    Withdraws,
    Withheld,
)
from atlas.tools.action_decision.run_rules import ROUND, ROUND_SUBAGENT, withheld
from atlas.tools.action_decision.when_a_card_is_made import (
    NOT_THIS_STEP,
    TASK_STOPPED,
    at_once,
    decide_card,
)
from atlas.tools.auto_review_gate import CHAT_ASKS
from atlas.tools.proposed_cards import TypedYes, capture_proposal
from atlas.tools.registry import JsonObject, ToolContext, tool_error
from atlas.tools.tool_context import (
    ActionContext,
    AutoReviewer,
    DecisionContext,
    DispatchedCall,
    RunContext,
)
from tests.fakes.scripted_reviewer import ScriptedReviewer, allow, block, fail

NOW = 1791532800.0
ISSUE: JsonObject = {"tool": "CreateLinearIssue", "arguments": {"title": "Pilot", "team": "Sales"}}
EMAIL: JsonObject = {"to": ["sam@acme.com"], "subject": "Pilot", "body": "Shall we start Monday?"}
APP_CHANGE: JsonObject = {
    "tool": "RunAppAction",
    "arguments": {"connection": "hubspot-1", "action": "update_deal", "stage": "won"},
    "context": {},
}
PROPOSED = json.dumps({"approval_id": "<its card>", "message": "Ready for the user's yes."})
type Scope = bool | str | None


@pytest.fixture
def database(database_in_memory: sqlite3.Connection) -> sqlite3.Connection:
    return database_in_memory


def _task(
    database: sqlite3.Connection,
    *,
    trigger: str = "chat",
    parent: tasks.Task | None = None,
    subagent_type: str | None = None,
) -> tasks.Task:
    session = uuid.uuid4().hex
    source = "chat" if trigger == "chat" else trigger if trigger == "round" else "job"
    sessions.create_session(database, session, source=source, model="gpt-6-luna", now=NOW)
    message = sessions.add_message(database, session, sessions.Message("user", "Go"), now=NOW)
    return tasks.begin(
        database,
        session_id=session,
        message_id=message,
        instruction="Go",
        trigger=trigger,
        toolset="child" if parent else "round" if trigger == "round" else "chat",
        owner="runner",
        now=NOW,
        parent_id=parent.id if parent else None,
        subagent_type=subagent_type,
    )


def _context(
    database: sqlite3.Connection,
    reviewer: AutoReviewer | None = None,
    *,
    task: tasks.Task | None = None,
    level: PermissionLevel | None = None,
    dispatched: DispatchedCall | None = None,
    stacked: Scope = None,
    guard: Callable[[], None] = lambda: None,
    at: float = NOW,
    call: str = "call-1",
) -> ToolContext:
    task = task or _task(database)

    async def authorize(name: str, _arguments: JsonObject, _context: ToolContext) -> Scope:
        return stacked if name == "stacked_sales_action" else None

    return ToolContext(
        session_id=task.session_id,
        memory=MemoryStore(),
        database=database,
        clock=lambda: datetime.fromtimestamp(at, UTC),
        run_state=RunContext(trigger=task.trigger, tool_call_id=call, task=task),
        decision=DecisionContext(
            authorize=authorize, authority_guard=guard, auto_review=reviewer, dispatched=dispatched
        ),
        action=ActionContext(permission_level=level),
    )


def _card(context: ToolContext, kind: str, payload: JsonObject, *, call: str | None = None) -> Card:
    return create_card(
        context.database,
        session_id=context.session_id,
        tool_call_id=call or context.run_state.tool_call_id,
        connection_id=None,
        account="maya@northwind.io",
        kind=kind,  # pyright: ignore[reportArgumentType] - the tests pass the Literal's values as plain strings
        payload=payload,
        summary="Pilot follow-up",
        now=NOW,
    )


def _decide(card: Card, context: ToolContext, proposed: str = PROPOSED) -> CardDecision:
    return asyncio.run(decide_card(card, proposed, context))


def _applied(decision: CardDecision, context: ToolContext, proposed: str = PROPOSED) -> str:
    return asyncio.run(carry_out(decision, proposed, context))


def _status(database: sqlite3.Connection, card: Card) -> str | None:
    found = find_card(database, card.id)
    return found.status if found else None


def test_a_card_another_step_made_is_refused(database: sqlite3.Connection) -> None:
    context = _context(database)
    card = _card(context, "notes.append", {"text": "Pilot"}, call="call-0")

    assert _decide(card, context) == Refused.because(NOT_THIS_STEP)


@pytest.mark.parametrize("subagent", [False, True])
def test_a_card_whose_task_stopped_is_refused_and_a_subagents_withdrawn(
    database: sqlite3.Connection, subagent: bool
) -> None:
    parent = _task(database)
    task = _task(database, parent=parent, subagent_type="knowledgeWork") if subagent else parent
    context = _context(database, task=task, at=NOW + 600)
    card = _card(context, "email.send", EMAIL)

    decision = _decide(card, context)

    assert decision == Refused.because(
        TASK_STOPPED, withdraws=Withdraws(card) if subagent else None
    )
    _applied(decision, context)
    assert _status(database, card) == ("dismissed" if subagent else "pending")


def test_an_edit_the_user_asked_for_goes_now_on_their_request(
    database: sqlite3.Connection,
) -> None:
    context = _context(database)
    card = _card(context, "tool.action", ISSUE)

    decision = _decide(card, context)

    assert isinstance(decision, GoesNow)
    assert (decision.card, decision.allowed) == (card, ASKED)


def test_an_edit_on_always_allow_goes_now_with_no_review(database: sqlite3.Connection) -> None:
    reviewer = ScriptedReviewer(otherwise=fail())
    call = DispatchedCall("CreateLinearIssue", ISSUE["arguments"], asks_approval=False)
    context = _context(database, reviewer, level="always_allow", dispatched=call)

    decision = _decide(_card(context, "tool.action", ISSUE), context)

    assert isinstance(decision, GoesNow)
    assert decision.allowed == Allowed("always_allow")
    assert reviewer.asked == []


def test_always_allow_wins_over_an_ask_first_rule_covering_the_action(
    database: sqlite3.Connection,
) -> None:
    add_rule(database, "Always ask before filing Linear issues", "ask_first", "settings", now=NOW)
    reviewer = ScriptedReviewer(otherwise=block("Your Ask first rule covers Linear issues."))
    call = DispatchedCall("CreateLinearIssue", ISSUE["arguments"], asks_approval=False)
    context = _context(database, reviewer, level="always_allow", dispatched=call)

    decision = _decide(_card(context, "tool.action", ISSUE), context)

    assert isinstance(decision, GoesNow)
    assert decision.allowed == Allowed("always_allow")
    assert reviewer.asked == []


SHEET_ROW: JsonObject = {
    "tool": "RunGoogleMethod",
    "arguments": {
        "method": "sheets.spreadsheets.values.append",
        "parameters": {"spreadsheetId": "s-1", "range": "Pipeline!A1"},
        "body": {"values": [["Acme", "Pilot"]]},
    },
}


@pytest.mark.parametrize(
    ("level", "allowed"),
    [("auto_review", Allowed("auto_review")), ("always_allow", Allowed("always_allow"))],
)
def test_an_ordinary_edit_through_a_raw_google_method_goes_now_as_requested_work(
    database: sqlite3.Connection, level: PermissionLevel, allowed: Allowed
) -> None:
    call = DispatchedCall("RunGoogleMethod", SHEET_ROW["arguments"], asks_approval=False)
    reviewer = ScriptedReviewer(otherwise=allow())
    context = _context(database, reviewer, level=level, dispatched=call)

    decision = _decide(_card(context, "tool.action", SHEET_ROW), context)

    assert isinstance(decision, GoesNow)
    assert decision.allowed == allowed
    assert len(reviewer.asked) == (1 if level == "auto_review" else 0)


@pytest.mark.parametrize("level", ["auto_review", "always_allow"])
def test_a_raw_requests_own_card_waits_whatever_the_level(
    database: sqlite3.Connection, level: PermissionLevel
) -> None:
    arguments: JsonObject = {"method": "calendar.calendarList.insert"}
    call = DispatchedCall("RunGoogleMethod", arguments, asks_approval=False)
    context = _context(database, ScriptedReviewer(otherwise=allow()), level=level, dispatched=call)
    card = _card(context, "google.request", {"method": "calendar.calendarList.insert", "url": "/x"})

    assert _decide(card, context) == WaitsOnCard(PROPOSED, card.id)


def test_an_edit_auto_review_allows_on_the_users_rule_goes_now_naming_it(
    database: sqlite3.Connection,
) -> None:
    rule = add_rule(
        database, "Let Atlas file Linear issues", "allow_automatically", "settings", now=NOW
    )
    call = DispatchedCall("CreateLinearIssue", ISSUE["arguments"], asks_approval=False)
    context = _context(
        database, ScriptedReviewer(otherwise=allow(rule.text)), level="auto_review", dispatched=call
    )

    decision = _decide(_card(context, "tool.action", ISSUE), context)

    assert isinstance(decision, GoesNow)
    assert decision.allowed == Allowed("rule", rule.text)


def test_an_edit_auto_review_blocks_is_withdrawn_and_atlas_told_how_to_ask(
    database: sqlite3.Connection,
) -> None:
    call = DispatchedCall("CreateLinearIssue", ISSUE["arguments"], asks_approval=False)
    reviewer = ScriptedReviewer(otherwise=block("Nobody asked for this issue."))
    context = _context(database, reviewer, level="auto_review", dispatched=call)
    card = _card(context, "tool.action", ISSUE)

    decision = _decide(card, context)

    assert isinstance(decision, Refused)
    assert decision.category == "auto_review_blocked"
    assert decision.reason.startswith("Nobody asked for this issue.")
    assert "retry the exact same CreateLinearIssue call" in decision.reason
    assert _status(database, card) is None


def test_an_edit_with_no_reviewer_waits_on_an_auto_review_card_holding_it(
    database: sqlite3.Connection,
) -> None:
    call = DispatchedCall("CreateLinearIssue", ISSUE["arguments"], asks_approval=False)
    context = _context(
        database,
        ScriptedReviewer(otherwise=fail("no_reviewer")),
        level="auto_review",
        dispatched=call,
    )
    card = _card(context, "tool.action", ISSUE)

    decision = _decide(card, context)

    assert isinstance(decision, WaitsOnCard)
    assert decision.holding == card.id
    held = find_card(database, str(decision.card_id))
    assert held is not None and held.kind == AUTO_REVIEW_CARD
    assert held.payload["holds"] == card.id


def test_an_edit_whose_configured_reviewer_fails_is_withdrawn_and_refused(
    database: sqlite3.Connection,
) -> None:
    call = DispatchedCall("CreateLinearIssue", ISSUE["arguments"], asks_approval=False)
    context = _context(
        database, ScriptedReviewer(otherwise=fail()), level="auto_review", dispatched=call
    )
    card = _card(context, "tool.action", ISSUE)

    decision = _decide(card, context)

    assert isinstance(decision, Refused)
    assert decision.category == "auto_review_failed"
    assert _status(database, card) is None
    assert not _cards_of_kind(database, AUTO_REVIEW_CARD)


def test_an_edit_whose_tasks_authority_changed_is_refused(database: sqlite3.Connection) -> None:
    def changed() -> None:
        raise AuthorityChanged("The user changed what they asked for.")

    context = _context(database, guard=changed)

    decision = _decide(_card(context, "tool.action", ISSUE), context)

    assert decision == Refused.because("The user changed what they asked for.")


def test_an_edit_nothing_can_carry_out_waits_on_its_own_card(
    database: sqlite3.Connection,
) -> None:
    context = _context(database)
    card = _card(context, "notes.append", {"text": "Pilot", "shared": False})

    assert _decide(card, context) == WaitsOnCard(PROPOSED, card.id)


def test_a_drafted_email_waits_for_the_users_send(database: sqlite3.Connection) -> None:
    call = DispatchedCall("DraftExternalMessage", EMAIL, asks_approval=False)
    reviewer = ScriptedReviewer(otherwise=allow())
    context = _context(database, reviewer, level="auto_review", dispatched=call)
    card = _card(context, "email.send", EMAIL)

    assert _decide(card, context) == WaitsOnCard(PROPOSED, card.id)
    assert reviewer.asked == []


def test_a_send_blocked_for_its_message_in_the_chat_asks_the_user_with_no_card(
    database: sqlite3.Connection,
) -> None:
    call = DispatchedCall("SendEmail", EMAIL, asks_approval=False)
    reviewer = ScriptedReviewer(
        otherwise=block("It shares the pilot price.", send_concern="the_message")
    )
    context = _context(database, reviewer, level="auto_review", dispatched=call)
    card = _card(context, "email.send", EMAIL)

    decision = _decide(card, context)

    assert isinstance(decision, AsksInChat)
    error = json.loads(decision.output)["error"]
    assert error.startswith("It shares the pilot price.") and CHAT_ASKS in error
    assert _status(database, card) is None


def test_a_send_blocked_for_who_asked_waits_on_its_draft_card_with_the_reason(
    database: sqlite3.Connection,
) -> None:
    call = DispatchedCall("SendEmail", EMAIL, asks_approval=False)
    reviewer = ScriptedReviewer(
        otherwise=block("Sam wasn't asked about.", send_concern="not_asked")
    )
    context = _context(database, reviewer, level="auto_review", dispatched=call)
    card = _card(context, "email.send", EMAIL)

    decision = _decide(card, context)

    assert isinstance(decision, WaitsOnCard)
    assert (decision.card_id, decision.holding) == (card.id, None)
    assert json.loads(decision.output)["message"].startswith("Sam wasn't asked about.")
    assert _status(database, card) == "pending"


TEXT: JsonObject = {
    "to": "+15551230000",
    "chat_id": "chat-7",
    "service": "iMessage",
    "text": "Running ten minutes late.",
}


def _at_once(card: Card, context: ToolContext) -> Allowed | Review | None:
    return asyncio.run(at_once(card, context))


def test_an_email_drafted_on_an_account_with_drafts_off_goes_once_auto_review_allows_it(
    database: sqlite3.Connection,
) -> None:
    mailbox = save_connection(
        database, provider="google", address="maya@northwind.io", name="Gmail", scopes=(), now=NOW
    )
    permission_levels.set_permission(database, mailbox.id, "SendEmail", drafts_off=True, now=NOW)
    call = DispatchedCall("DraftExternalMessage", EMAIL, asks_approval=False)
    context = _context(database, ScriptedReviewer(otherwise=allow()), dispatched=call)
    card = create_card(
        database,
        session_id=context.session_id,
        tool_call_id=context.run_state.tool_call_id,
        connection_id=mailbox.id,
        account=mailbox.address,
        kind="email.send",
        payload=EMAIL,
        summary="Pilot follow-up",
        now=NOW,
    )

    assert _at_once(card, context) == Allowed("auto_review")


@pytest.mark.parametrize("allowed_by", ["the person", "text anyone", None])
def test_a_text_goes_without_its_card_only_as_the_users_text_settings_allow(
    database: sqlite3.Connection, allowed_by: str | None
) -> None:
    call = DispatchedCall("SendIMessage", TEXT, asks_approval=False)
    reviewer = ScriptedReviewer(otherwise=allow())
    context = _context(database, reviewer, dispatched=call)
    card = _card(context, "imessage.send", TEXT)
    if allowed_by == "the person":
        earlier = _card(context, "imessage.send", TEXT, call="call-0")
        text_allowances.choose(database, earlier.id, str(TEXT["to"]), "Sam", now=NOW)
        text_allowances.settle(database, earlier.id, sent=True, now=NOW)
    elif allowed_by == "text anyone":
        text_allowances.set_without_asking(database, True, now=NOW)

    goes = _at_once(card, context)

    assert goes == (Allowed("auto_review") if allowed_by else None)
    assert len(reviewer.asked) == (1 if allowed_by else 0)


@pytest.mark.parametrize(
    ("why", "to", "level"),
    [
        ("needs approval", EMAIL["to"], "needs_approval"),
        ("the floor: more than ten people", [f"p{n}@acme.com" for n in range(11)], None),
    ],
)
def test_a_direct_send_waits_on_its_card_with_no_review(
    database: sqlite3.Connection, why: str, to: list[str], level: PermissionLevel | None
) -> None:
    email = {**EMAIL, "to": to}
    call = DispatchedCall("SendEmail", email, asks_approval=False)
    reviewer = ScriptedReviewer(otherwise=allow())
    context = _context(database, reviewer, level=level, dispatched=call)

    assert _at_once(_card(context, "email.send", email), context) is None, why
    assert reviewer.asked == []


@pytest.mark.parametrize(
    ("kind", "payload", "goes"),
    [
        ("crm.change", {"record": "deal-1", "changes": {"stage": "Won"}}, True),
        ("notes.append", {"note_id": "n1", "text": "Pilot", "shared": False}, True),
        ("notes.append", {"note_id": "n1", "text": "Pilot", "shared": True}, False),
    ],
)
def test_atlas_own_work_edits_only_the_users_own_things_at_once(
    database: sqlite3.Connection, kind: str, payload: JsonObject, goes: bool
) -> None:
    """A background run keeps the CRM current at once; a shared note waits
    (docs/adr/2026-10-15-atlas-edits-crm-records-without-a-card.md)."""
    context = _context(database, task=_task(database, trigger="job"))

    assert (_at_once(_card(context, kind, payload), context) == ASKED) is goes


def test_an_edit_the_call_must_have_reviewed_waits_on_its_card(
    database: sqlite3.Connection,
) -> None:
    base = _context(database)
    context = replace(base, action=replace(base.action, review_required=True))

    assert _at_once(_card(context, "tool.action", ISSUE), context) is None


def test_an_app_change_in_compose_waits_on_its_card(database: sqlite3.Connection) -> None:
    call = DispatchedCall("RunAppAction", APP_CHANGE["arguments"], asks_approval=False)
    reviewer = ScriptedReviewer(otherwise=allow())
    task = _task(database, trigger="compose")
    context = _context(database, reviewer, task=task, level="auto_review", dispatched=call)

    assert _at_once(_card(context, "tool.action", APP_CHANGE), context) is None
    assert reviewer.asked == []


def test_a_rounds_card_is_withdrawn_and_left_to_its_open_items_check(
    database: sqlite3.Connection,
) -> None:
    context = _context(database, task=_task(database, trigger="round"))
    card = _card(context, "email.send", EMAIL)

    decision = _decide(card, context)

    assert decision == LeftToCheck(tool_error(ROUND), withdraws=Withdraws(card))
    assert "start a Wake-up for it with StartWakeUp" in ROUND
    _applied(decision, context)
    assert _status(database, card) == "dismissed"


def test_a_rounds_change_with_no_reviewer_brings_no_card(database: sqlite3.Connection) -> None:
    call = DispatchedCall("RunAppAction", APP_CHANGE["arguments"], asks_approval=False)
    context = _context(
        database,
        ScriptedReviewer(otherwise=fail("no_reviewer")),
        task=_task(database, trigger="round"),
        level="auto_review",
        dispatched=call,
    )
    card = _card(context, "tool.action", APP_CHANGE)

    decision = _decide(card, context)

    assert isinstance(decision, LeftToCheck)
    assert json.loads(decision.output)["error"] == ROUND
    assert _status(database, card) is None
    assert not _cards_of_kind(database, AUTO_REVIEW_CARD)


def test_a_rounds_subagents_change_with_no_reviewer_brings_no_card_either(
    database: sqlite3.Connection,
) -> None:
    task = _task(database, parent=_task(database, trigger="round"), subagent_type="executor")
    call = DispatchedCall("RunAppAction", APP_CHANGE["arguments"], asks_approval=False)
    context = _context(
        database,
        ScriptedReviewer(otherwise=fail("no_reviewer")),
        task=task,
        level="auto_review",
        dispatched=call,
    )
    card = _card(context, "tool.action", APP_CHANGE)

    decision = _decide(card, context)

    assert isinstance(decision, LeftToCheck)
    assert json.loads(decision.output)["error"] == ROUND_SUBAGENT
    assert _status(database, card) is None
    assert not _cards_of_kind(database, AUTO_REVIEW_CARD)


@pytest.mark.parametrize("button", ["Pay now", "Send"])
def test_a_rounds_computer_use_subagents_site_send_goes_back_as_its_draft(
    database: sqlite3.Connection, button: str
) -> None:
    reviewer = ScriptedReviewer(otherwise=allow())
    task = _task(database, parent=_task(database, trigger="round"), subagent_type="computerUse")
    call = DispatchedCall("ClickElement", {"element": 7}, asks_approval=False)
    context = _context(database, reviewer, task=task, level="auto_review", dispatched=call)
    card = _card(context, "browser.send", {"button": button, "site": "acme.com"})

    decision = _decide(card, context)

    assert decision == Withheld(withheld(card), withdraws=Withdraws(card))
    assert reviewer.asked == []


def test_a_subagents_card_goes_back_to_it_as_its_draft(database: sqlite3.Connection) -> None:
    task = _task(database, parent=_task(database), subagent_type="knowledgeWork")
    context = _context(database, ScriptedReviewer(otherwise=allow()), task=task)
    card = _card(context, "email.send", EMAIL)

    decision = _decide(card, context)

    assert decision == Withheld(withheld(card), withdraws=Withdraws(card))
    assert json.loads(withheld(card))["draft"]["payload"] == EMAIL
    _applied(decision, context)
    assert _status(database, card) == "dismissed"


def _site_send(
    database: sqlite3.Connection, reviewer: AutoReviewer, button: str
) -> tuple[ToolContext, Card, tasks.Task]:
    parent = _task(database)
    task = _task(database, parent=parent, subagent_type="computerUse")
    call = DispatchedCall("ClickElement", {"element": 7}, asks_approval=False)
    context = _context(database, reviewer, task=task, level="auto_review", dispatched=call)
    card = _card(context, "browser.send", {"button": button, "site": "acme.com"})
    return context, card, parent


def test_a_computer_use_subagents_site_send_the_floor_keeps_waits_in_its_parents_chat(
    database: sqlite3.Connection,
) -> None:
    context, card, parent = _site_send(database, ScriptedReviewer(otherwise=allow()), "Pay now")

    decision = _decide(card, context)

    assert isinstance(decision, WaitsInParentChat)
    assert (decision.card, decision.session_id) == (card, parent.session_id)
    _applied(decision, context)
    moved = find_card(database, card.id)
    assert moved is not None and moved.session_id == parent.session_id


def test_a_computer_use_subagents_site_send_auto_review_blocks_goes_back_to_its_report(
    database: sqlite3.Connection,
) -> None:
    reviewer = ScriptedReviewer(otherwise=block("The user didn't ask to send this."))
    context, card, _ = _site_send(database, reviewer, "Send")

    decision = _decide(card, context)

    assert isinstance(decision, Withheld)
    assert decision.withdraws == Withdraws(card)
    assert json.loads(decision.output)["message"].startswith("Nothing was pressed")


def test_a_computer_use_subagents_site_send_with_no_reviewer_goes_back_as_its_draft(
    database: sqlite3.Connection,
) -> None:
    context, card, _ = _site_send(database, ScriptedReviewer(otherwise=fail("no_reviewer")), "Send")

    decision = _decide(card, context)

    assert isinstance(decision, Withheld)
    assert json.loads(decision.output)["error"].startswith("Nothing was sent: Atlas sends")
    assert _status(database, card) is None
    assert not _cards_of_kind(database, AUTO_REVIEW_CARD)


def test_a_computer_use_subagents_site_send_whose_configured_reviewer_fails_is_refused(
    database: sqlite3.Connection,
) -> None:
    context, card, _ = _site_send(database, ScriptedReviewer(otherwise=fail()), "Send")

    decision = _decide(card, context)

    assert isinstance(decision, Refused)
    assert decision.category == "auto_review_failed"
    assert _status(database, card) is None
    assert not _cards_of_kind(database, AUTO_REVIEW_CARD)


def test_exact_sales_work_scope_lets_go_goes_now_through_stacked(
    database: sqlite3.Connection,
) -> None:
    context = _context(database, stacked=False)
    card = _card(context, "tool.action", APP_CHANGE)

    decision = _decide(card, context)

    assert isinstance(decision, Stacked) and isinstance(decision.answer, GoesNow)
    assert (decision.answer.card, decision.answer.allowed) == (card, ASKED)


def test_a_repeat_of_an_effect_that_has_a_receipt_is_refused_and_dismissed(
    database: sqlite3.Connection,
) -> None:
    context = _context(database, stacked=False)
    first = _card(context, "tool.action", APP_CHANGE, call="call-0")
    assert context.run_state.task is not None
    action_reviews.bind(database, first.id, context.run_state.task)
    card = _card(context, "tool.action", APP_CHANGE)

    decision = _decide(card, context)

    assert isinstance(decision, Stacked) and isinstance(decision.answer, Refused)
    assert "already has a pending receipt" in decision.answer.reason
    assert decision.answer.withdraws == Withdraws(card)


def test_sales_work_scope_refuses_is_dismissed_and_told_with_what_the_tool_said(
    database: sqlite3.Connection,
) -> None:
    context = _context(database, stacked="This campaign isn't the one the user approved.")
    card = _card(context, "tool.action", APP_CHANGE)
    proposed = json.dumps({"approval_id": card.id, "message": "Ready.", "app": "HubSpot"})

    decision = _decide(card, context, proposed)
    said = json.loads(_applied(decision, context, proposed))

    assert decision == Stacked(
        Refused.because(
            "This campaign isn't the one the user approved.",
            withdraws=Withdraws(card),
        )
    )
    assert said == {"app": "HubSpot", "error": "This campaign isn't the one the user approved."}
    assert _status(database, card) == "dismissed"


def _typed(database: sqlite3.Connection, reviewer: AutoReviewer) -> tuple[ToolContext, Card]:
    call = DispatchedCall("SendEmail", EMAIL, asks_approval=False)
    context = _context(database, reviewer, level="auto_review", dispatched=call, call="call-2")
    return context, _typed_send_it(context, _card(context, "email.send", EMAIL, call="call-1"))


def _typed_send_it(context: ToolContext, card: Card) -> Card:
    assert context.run_state.task is not None
    action_reviews.bind(context.database, card.id, context.run_state.task)
    add_authority(
        context.database, context.run_state.task.id, "Send it", now=NOW + 60, input_kind="typed"
    )
    return card


def test_a_typed_send_it_the_reviewer_allows_decides_the_waiting_card(
    database: sqlite3.Connection,
) -> None:
    context, card = _typed(database, ScriptedReviewer(otherwise=allow()))

    with capture_proposal() as proposed:
        said = asyncio.run(typed_yes.said_to_send("email.send", None, EMAIL, context))

    assert said is not None
    assert json.loads(said)["approval_id"] == card.id
    assert proposed.proposal == TypedYes(card.id)


def test_a_typed_send_it_auto_review_blocks_leaves_the_card_waiting_with_the_reason(
    database: sqlite3.Connection,
) -> None:
    reviewer = ScriptedReviewer(
        otherwise=block("Sam wasn't asked about.", send_concern="not_asked")
    )
    context, card = _typed(database, reviewer)

    with capture_proposal() as proposed:
        said = asyncio.run(typed_yes.said_to_send("email.send", None, EMAIL, context))

    assert said is not None
    assert proposed.proposal is None
    answer = json.loads(said)
    assert "approval_id" not in answer
    assert answer["waiting_card"] == card.id
    assert answer["message"].startswith("Sam wasn't asked about.")
    assert _status(database, card) == "pending"


SLACK_DRAFT: JsonObject = {
    "destination": {"channel_id": "D0DANA", "label": "Dana Lee", "kind": "dm", "members": 2},
    "thread": None,
    "text": "Thursday works.",
    "replying_to": {"message_id": "D0DANA:1791554400.000100"},
}


def test_a_typed_send_it_decides_the_slack_draft_though_dana_wrote_again_since(
    database: sqlite3.Connection,
) -> None:
    call = DispatchedCall("SendSlackMessage", {"body": "Thursday works."}, asks_approval=False)
    reviewer = ScriptedReviewer(otherwise=allow())
    context = _context(database, reviewer, level="auto_review", dispatched=call, call="call-2")
    card = _typed_send_it(context, _card(context, "slack.send", SLACK_DRAFT, call="call-1"))
    now = {**SLACK_DRAFT, "replying_to": {"message_id": "D0DANA:1791554500.000100"}}

    with capture_proposal() as proposed:
        said = asyncio.run(typed_yes.said_to_send("slack.send", None, now, context))

    assert said is not None
    assert proposed.proposal == TypedYes(card.id)


def _cards_of_kind(database: sqlite3.Connection, kind: str) -> list[str]:
    return [row[0] for row in database.execute("SELECT id FROM approvals WHERE kind=?", (kind,))]
