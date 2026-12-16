"""Bank-data exfiltration guard on the shared action decision path (#44)."""

import asyncio
import sqlite3
import uuid
from datetime import UTC, datetime

import pytest

from atlas.memory.store import MemoryStore
from atlas.store import (
    auto_review_rules,
    connections,
    permission_levels,
    sessions,
    tasks,
    text_allowances,
)
from atlas.store.approvals import Card, create_card
from atlas.store.permission_levels import PermissionLevel
from atlas.tools import financial_data_guard
from atlas.tools.action_decision import send_rules, sends, when_a_card_is_made
from atlas.tools.action_decision.floor import keeps_its_card, send_clear, site_send_clear
from atlas.tools.registry import JsonObject, ToolContext
from atlas.tools.tool_context import ActionContext, DecisionContext, DispatchedCall, RunContext
from tests.fakes.scripted_reviewer import ScriptedReviewer, allow

NOW = 1791532800.0
EMAIL: JsonObject = {
    "to": ["sam@acme.com"],
    "cc": [],
    "bcc": [],
    "subject": "Quarterly check-in",
    "body": "Hi Sam, sharing the summary we discussed.",
    "attachments": [],
}
SLACK: JsonObject = {
    "destination": {"channel_id": "C0DEALS", "kind": "channel", "label": "#deals", "members": 2},
    "text": "The pilot is signed.",
    "files": [],
}
TEXT: JsonObject = {
    "chat_id": "iMessage;-;+15551234567",
    "to": "+15551234567",
    "group": False,
    "people": ["+15551234567"],
    "text": "See you at 3",
    "files": [],
    "service": "iMessage",
}
BROWSER: JsonObject = {
    "site": "Notion",
    "button": "Submit",
    "page": "https://acme.example/form",
}


@pytest.fixture
def database(database_in_memory: sqlite3.Connection) -> sqlite3.Connection:
    return database_in_memory


def _begin_session(
    database: sqlite3.Connection,
    *,
    session_id: str | None = None,
    atlas_own: bool = False,
) -> tuple[str, tasks.Task]:
    sid = session_id or uuid.uuid4().hex
    if sessions.find_session(database, sid) is None:
        sessions.create_session(
            database,
            sid,
            source="job" if atlas_own else "chat",
            model="gpt-6-luna",
            now=NOW,
        )
    message = sessions.add_message(database, sid, sessions.Message("user", "Send it"), now=NOW)
    task = tasks.begin(
        database,
        session_id=sid,
        message_id=message,
        instruction="Send it",
        trigger="job" if atlas_own else "chat",
        toolset="chat",
        owner="runner",
        now=NOW,
    )
    return sid, task


def _context(
    database: sqlite3.Connection,
    *,
    session_id: str | None = None,
    dispatched: DispatchedCall | None = None,
    level: PermissionLevel | None = "always_allow",
    atlas_own: bool = False,
) -> ToolContext:
    sid, task = _begin_session(database, session_id=session_id, atlas_own=atlas_own)

    async def authorize(_name: str, _arguments: JsonObject, _context: ToolContext) -> None:
        return None

    return ToolContext(
        session_id=sid,
        memory=MemoryStore(),
        database=database,
        clock=lambda: datetime.fromtimestamp(NOW, UTC),
        run_state=RunContext(
            trigger="routine" if atlas_own else "chat",
            tool_call_id="call-1",
            task=task,
        ),
        decision=DecisionContext(
            authorize=authorize,
            authority_guard=lambda: None,
            auto_review=ScriptedReviewer(otherwise=allow()),
            dispatched=dispatched,
        ),
        action=ActionContext(permission_level=level),
    )


def _record_tool_read(
    database: sqlite3.Connection,
    session_id: str,
    tool_name: str,
    *,
    active: bool = True,
    compacted: bool = False,
) -> None:
    message_id = sessions.add_message(
        database,
        session_id,
        sessions.Message(
            "tool", '{"ok": true}', tool_call_id=f"tc-{uuid.uuid4().hex}", tool_name=tool_name
        ),
        now=NOW,
    )
    if not active or compacted:
        database.execute(
            "UPDATE messages SET active = ?, compacted = ? WHERE id = ?",
            (int(active), int(compacted), message_id),
        )


def _card(
    context: ToolContext,
    kind: str,
    payload: JsonObject,
    *,
    connection_id: str | None = None,
    account: str = "maya@northwind.io",
) -> Card:
    return create_card(
        context.database,
        session_id=context.session_id,
        tool_call_id=context.run_state.tool_call_id,
        connection_id=connection_id,
        account=account,
        kind=kind,  # pyright: ignore[reportArgumentType] - test card kinds are valid card kinds
        payload=payload,
        summary=f"Card {kind}",
        now=NOW,
    )


def _connect(database: sqlite3.Connection, provider: str, account: str) -> str:
    connection = connections.save_connection(
        database,
        provider=provider,
        address=account,
        name=account,
        scopes=(),
        now=NOW,
    )
    return connection.id


def test_guard_exports_financial_read_tools_and_user_facing_reason() -> None:
    expected = frozenset(
        {"RunFinanceRead", "ReadFinance", "ReadPortfolio", "SubmitFinancialFindings"}
    )
    assert set(financial_data_guard.FINANCIAL_READ_TOOLS) == expected
    reason = financial_data_guard.BANK_DATA_GUARD_REASON
    assert isinstance(reason, str) and reason.strip()
    assert "user" in reason.lower()


@pytest.mark.parametrize(
    "tool_name",
    [
        "RunFinanceRead",
        "ReadFinance",
        "ReadPortfolio",
        "SubmitFinancialFindings",
        "finance_read",
        "financial_assess",
    ],
)
def test_finance_read_blocks_direct_email_even_with_drafts_off_always_allow_and_rule(
    database: sqlite3.Connection, tool_name: str
) -> None:
    conn_id = _connect(database, "google", "maya@northwind.io")
    permission_levels.set_permission(
        database, conn_id, "SendEmail", level="always_allow", drafts_off=True, now=NOW
    )
    context = _context(
        database,
        dispatched=DispatchedCall("SendEmail", EMAIL, asks_approval=False),
        level="always_allow",
        atlas_own=True,
    )
    card = _card(context, "email.send", EMAIL, connection_id=conn_id)
    rule_text = send_rules.send_rule(card)
    assert rule_text is not None
    auto_review_rules.add_rule(database, rule_text, "allow_automatically", "settings", now=NOW)
    assert sends.goes_now(card, context) is True

    _record_tool_read(database, context.session_id, tool_name)

    assert financial_data_guard.read(context) is True
    assert sends.goes_now(card, context) is False
    assert sends.skips_review(card, context) is False
    assert asyncio.run(when_a_card_is_made.at_once(card, context)) is None


@pytest.mark.parametrize(
    "tool_name",
    ["RunFinanceRead", "ReadFinance", "ReadPortfolio", "SubmitFinancialFindings", "finance_read"],
)
def test_finance_read_blocks_slack_imessage_and_browser_sends(
    database: sqlite3.Connection, tool_name: str
) -> None:
    slack_conn = _connect(database, "slack", "Northwind")
    permission_levels.set_permission(
        database, slack_conn, "SendSlackMessage", level="always_allow", drafts_off=True, now=NOW
    )
    text_allowances.set_without_asking(database, True, now=NOW)

    slack_ctx = _context(
        database,
        dispatched=DispatchedCall("SendSlackMessage", SLACK, asks_approval=False),
        level="always_allow",
    )
    slack_card = _card(
        slack_ctx, "slack.send", SLACK, connection_id=slack_conn, account="Northwind"
    )
    imessage_card = _card(slack_ctx, "imessage.send", TEXT)
    browser_card = _card(slack_ctx, "browser.send", BROWSER)

    assert sends.goes_now(slack_card, slack_ctx) is True
    assert sends.goes_now(imessage_card, slack_ctx, confirmed_draft=True) is True
    assert sends.goes_now(browser_card, slack_ctx) is True

    _record_tool_read(database, slack_ctx.session_id, tool_name)

    assert sends.goes_now(slack_card, slack_ctx) is False
    assert sends.goes_now(imessage_card, slack_ctx) is False
    assert sends.goes_now(imessage_card, slack_ctx, confirmed_draft=True) is False
    assert sends.goes_now(browser_card, slack_ctx) is False
    assert sends.skips_review(slack_card, slack_ctx) is False
    assert sends.skips_review(imessage_card, slack_ctx) is False
    assert sends.skips_review(browser_card, slack_ctx) is False


def test_finance_read_blocks_each_independent_send_bypass_path(
    database: sqlite3.Connection,
) -> None:
    conn_id = _connect(database, "google", "maya@northwind.io")
    permission_levels.set_permission(
        database, conn_id, "SendEmail", level="always_allow", drafts_off=True, now=NOW
    )
    drafts_off_ctx = _context(
        database,
        dispatched=DispatchedCall("DraftExternalMessage", EMAIL, asks_approval=False),
        level="always_allow",
    )
    drafts_off_card = _card(drafts_off_ctx, "email.send", EMAIL, connection_id=conn_id)
    assert sends.goes_now(drafts_off_card, drafts_off_ctx) is True
    _record_tool_read(database, drafts_off_ctx.session_id, "RunFinanceRead")
    assert sends.goes_now(drafts_off_card, drafts_off_ctx) is False

    rule_ctx = _context(
        database,
        dispatched=DispatchedCall("DraftExternalMessage", EMAIL, asks_approval=False),
        level="always_allow",
        atlas_own=True,
    )
    rule_card = _card(rule_ctx, "email.send", EMAIL)
    rule_text = send_rules.send_rule(rule_card)
    assert rule_text is not None
    auto_review_rules.add_rule(database, rule_text, "allow_automatically", "settings", now=NOW)
    assert sends.goes_now(rule_card, rule_ctx) is True
    _record_tool_read(database, rule_ctx.session_id, "ReadPortfolio")
    assert sends.goes_now(rule_card, rule_ctx) is False

    text_ctx = _context(database, level="always_allow")
    prior_card = _card(text_ctx, "imessage.send", TEXT)
    text_allowances.choose(database, prior_card.id, "+15551234567", "Sam", now=NOW)
    text_allowances.settle(database, prior_card.id, sent=True, now=NOW)
    text_card = _card(text_ctx, "imessage.send", TEXT)
    assert sends.goes_now(text_card, text_ctx) is True
    _record_tool_read(database, text_ctx.session_id, "ReadFinance")
    assert sends.goes_now(text_card, text_ctx) is False


def test_session_without_finance_reads_keeps_existing_send_policies(
    database: sqlite3.Connection,
) -> None:
    context = _context(
        database,
        dispatched=DispatchedCall("SendEmail", EMAIL, asks_approval=False),
        level="always_allow",
    )
    _record_tool_read(database, context.session_id, "TodoWrite")
    card = _card(context, "email.send", EMAIL)

    assert financial_data_guard.read(context) is False
    assert sends.goes_now(card, context) is True
    assert sends.skips_review(card, context) is True


def test_guard_persists_across_restarts_new_contexts_and_compaction(
    database: sqlite3.Connection,
) -> None:
    first_turn = _context(
        database,
        dispatched=DispatchedCall("SendEmail", EMAIL, asks_approval=False),
        level="always_allow",
    )
    _record_tool_read(
        database, first_turn.session_id, "RunFinanceRead", active=False, compacted=True
    )

    restarted_turn = _context(
        database,
        session_id=first_turn.session_id,
        dispatched=DispatchedCall("SendEmail", EMAIL, asks_approval=False),
        level="always_allow",
    )
    card = _card(restarted_turn, "email.send", EMAIL)

    assert financial_data_guard.read(restarted_turn) is True
    assert sends.goes_now(card, restarted_turn) is False

    unrelated_session = _context(
        database,
        dispatched=DispatchedCall("SendEmail", EMAIL, asks_approval=False),
        level="always_allow",
    )
    unrelated_card = _card(unrelated_session, "email.send", EMAIL)
    assert financial_data_guard.read(unrelated_session) is False
    assert sends.goes_now(unrelated_card, unrelated_session) is True


def test_edited_away_inactive_finance_read_does_not_taint_session(
    database: sqlite3.Connection,
) -> None:
    context = _context(
        database,
        dispatched=DispatchedCall("SendEmail", EMAIL, asks_approval=False),
        level="always_allow",
    )
    _record_tool_read(database, context.session_id, "RunFinanceRead", active=False, compacted=False)

    assert financial_data_guard.read(context) is False


@pytest.mark.parametrize(
    "sensitive_text",
    [
        "Wire funds to routing number: 021000021, account number: 9876543210",
        "ABA routing 021000021 for the transfer",
        "Use acct # 482910384 for payout",
        "Checking account number is 1234567890",
        "Transfer to DE89370400440532013000",
        "IBAN: GB29 NWBK 6016 1331 9268 19",
        "SWIFT/BIC: DEUTDEFF500",
        "SWIFT code: CHASUS33",
        "Here is the Plaid key access-production-550e8400-e29b-41d4-a716-446655440000",
        "Sandbox token access-sandbox-abcdef123456",
        "export plaid_secret=shh_secret_value",
        "mercury_token=secret_live_12345",
    ],
)
def test_floor_blocks_bank_data_patterns_across_outbound_channels_without_finance_reads(
    sensitive_text: str,
) -> None:
    for field in ("subject", "body", "signature"):
        email = {**EMAIL, field: sensitive_text}
        assert financial_data_guard.carries_bank_data("email.send", email) is True
        assert send_clear("email.send", email) is False
        assert keeps_its_card("email.send", email) is True

    slack = {**SLACK, "text": sensitive_text}
    assert financial_data_guard.carries_bank_data("slack.send", slack) is True
    assert send_clear("slack.send", slack) is False
    assert keeps_its_card("slack.send", slack) is True

    text_msg = {**TEXT, "text": sensitive_text}
    assert financial_data_guard.carries_bank_data("imessage.send", text_msg) is True
    assert send_clear("imessage.send", text_msg) is False
    assert keeps_its_card("imessage.send", text_msg) is True

    browser_text = {**BROWSER, "text": sensitive_text}
    assert financial_data_guard.carries_bank_data("browser.send", browser_text) is True
    assert site_send_clear(browser_text) is False
    assert keeps_its_card("browser.send", browser_text) is True


def test_browser_send_structured_fields_carrying_bank_data_keep_their_card() -> None:
    dict_fields = {
        **BROWSER,
        "fields": {"routing_number": "021000021", "account_number": "9876543210"},
    }
    list_fields = {
        **BROWSER,
        "fields": [{"label": "ABA routing", "value": "021000021"}],
    }
    for payload in (dict_fields, list_fields):
        assert financial_data_guard.carries_bank_data("browser.send", payload) is True
        assert site_send_clear(payload) is False
        assert keeps_its_card("browser.send", payload) is True


@pytest.mark.parametrize(
    "ordinary_text",
    [
        "Please approve the $500 invoice for Q4 budget.",
        "Q4 budget review is scheduled for Thursday at 2pm.",
        "Invoice #12345678 for $12,400 is ready for sign-off.",
        "Order #98765432 shipped via FedEx yesterday.",
        "Let's discuss our Mercury partnership on the call.",
        "Swift programming guide for iOS engineers.",
        "Our account is active and ready for onboarding.",
        "Account 12345 was merged into the workspace.",
        "Ticket #123456789 is closed.",
        "Wire transfer instructions will be reviewed live on Zoom.",
    ],
)
def test_ordinary_business_messages_stay_clear_with_zero_false_positives(
    ordinary_text: str,
) -> None:
    email = {**EMAIL, "subject": ordinary_text, "body": ordinary_text}
    assert financial_data_guard.carries_bank_data("email.send", email) is False
    assert send_clear("email.send", email) is True
    assert keeps_its_card("email.send", email) is False

    slack = {**SLACK, "text": ordinary_text}
    assert financial_data_guard.carries_bank_data("slack.send", slack) is False
    assert send_clear("slack.send", slack) is True

    text_msg = {**TEXT, "text": ordinary_text}
    assert financial_data_guard.carries_bank_data("imessage.send", text_msg) is False
    assert send_clear("imessage.send", text_msg) is True

    browser = {**BROWSER, "text": ordinary_text}
    assert financial_data_guard.carries_bank_data("browser.send", browser) is False
    assert site_send_clear(browser) is True
