"""The approvals table across its rebuilds: cards made before each keep everything they had, and
every kind of card fits the last."""

import sqlite3

from atlas.store.approvals import (
    create_card,
)

SLACK = "202610101200_approvals_take_slack_messages.sql"
EMAIL = {"to": ["priya@acme.com"], "subject": "Contract", "body": "Thursday works."}
PROPOSED = {**EMAIL, "body": "Hi"}


CRM_CHANGES = "202610111200_approvals_take_crm_changes.sql"
NOTE = {"title": "Acme", "text": "Pilot signed."}


FINANCE_CARDS = "202610121300_approvals_take_finance_cards.sql"
SPENT = {"said": "Looked up 25 people: found 19 emails, 19 credits spent."}


CAMPAIGN_CARDS = "202610112352_approvals_take_campaign_cards.sql"
APP_LAUNCHES = "202610120200_approvals_take_app_launches.sql"
_COLUMNS = (
    "id, session_id, tool_call_id, connection_id, account, kind, payload, proposed_payload,"
    " summary, status, problem, result_id, result_link, created_at, decided_at, reported_at,"
    " reported_in, picture, outcome"
)
_BEFORE_OUTCOME = _COLUMNS.removesuffix(", outcome")


def test_a_card_made_before_its_tool_was_renamed_reads_as_the_tool_now(
    database: sqlite3.Connection,
) -> None:
    database.execute(
        "INSERT INTO sessions (id, source, model, started_at, last_activity_at)"
        " VALUES ('s1', 'chat', 'gpt-5', 1.0, 1.0)"
    )
    request = {"method": "drive.files.create", "summary": "Make the Acme plan doc"}
    made = create_card(
        database,
        session_id="s1",
        tool_call_id="call-1",
        connection_id=None,
        account="maya@northwind.io",
        kind="tool.action",
        payload={"tool": "google_api_call", "arguments": request},
        summary="Make the Acme plan doc",
        now=1.0,
    )

    assert made.payload == {"tool": "RunGoogleMethod", "arguments": request}
