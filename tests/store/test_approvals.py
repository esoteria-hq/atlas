"""The approvals table across its rebuilds: cards made before each keep everything they had, and
every kind of card fits the last."""

import json
import sqlite3

from atlas.store.approvals import (
    change_waiting,
    create_card,
    revise,
    start_sending,
    undo_revise,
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


def test_reordered_json_keys_do_not_mark_unchanged_payload_as_edited(
    database: sqlite3.Connection,
) -> None:
    database.execute(
        "INSERT INTO sessions (id, source, model, started_at, last_activity_at)"
        " VALUES ('s1', 'chat', 'gpt-5', 1.0, 1.0)"
    )
    created = create_card(
        database,
        session_id="s1",
        tool_call_id="call-reorder-1",
        connection_id=None,
        account="maya@northwind.io",
        kind="email.send",
        payload={"subject": "Contract", "body": "Thursday works.", "to": ["priya@acme.com"]},
        summary="Email priya@acme.com",
        now=1.0,
    )
    reordered = {"to": ["priya@acme.com"], "body": "Thursday works.", "subject": "Contract"}
    sent = start_sending(database, created.id, reordered, now=2.0, by="pressed")
    assert sent is not None
    assert sent.proposed_payload is None

    # Pre-existing unsorted JSON in SQLite also compares canonically across change/revise/undo.
    legacy = create_card(
        database,
        session_id="s1",
        tool_call_id="call-reorder-2",
        connection_id=None,
        account="maya@northwind.io",
        kind="email.send",
        payload={"subject": "Contract", "body": "Thursday works.", "to": ["priya@acme.com"]},
        summary="Email priya@acme.com",
        now=1.0,
    )
    database.execute(
        "UPDATE approvals SET payload = ? WHERE id = ?",
        (
            json.dumps(
                {"subject": "Contract", "to": ["priya@acme.com"], "body": "Thursday works."}
            ),
            legacy.id,
        ),
    )
    changed = change_waiting(database, legacy.id, reordered)
    assert changed is not None
    assert changed.proposed_payload is None

    edited = revise(database, legacy.id, {**reordered, "body": "Friday works."})
    assert edited is not None and edited.proposed_payload is not None
    reverted = change_waiting(
        database,
        legacy.id,
        {"body": "Thursday works.", "to": ["priya@acme.com"], "subject": "Contract"},
    )
    assert reverted is not None and reverted.proposed_payload is None

    edited_again = revise(database, legacy.id, {**reordered, "body": "Monday works."})
    assert edited_again is not None and edited_again.proposed_payload is not None
    undone = undo_revise(database, legacy.id)
    assert undone is not None and undone.proposed_payload is None
