"""Durable CRM contact claims and event synchronization protect all campaigns across chats."""

import json
import sqlite3
from typing import Any

from atlas.campaign_types import Campaign
from atlas.store import campaign_operations, tasks
from atlas.store.campaign_lifecycles import CAMPAIGN_OPERATIONS
from atlas.store.connections import find_connection
from atlas.store.db import transaction

# Only actual sends and replies reach the CRM; a bounce or opt-out is never an activity note
# and never makes a new contact
# (docs/adr/2026-10-14-campaign-activity-keeps-the-selected-crm-current.md).
RECORDED_KINDS = "('sent','reply')"


def account_key(database: sqlite3.Connection, connection_id: str) -> str:
    connection = find_connection(database, connection_id)
    if connection and connection.crm and connection.crm.id:
        return connection.provider + ":" + connection.crm.id
    return "connection:" + connection_id


def claim_contact(
    database: sqlite3.Connection,
    campaign: Campaign,
    task: tasks.Task,
    direction: str | None,
    fields: dict[str, str],
    connection: str,
    *,
    now: float,
    retry_failed: bool = False,
) -> dict[str, Any]:
    """One contact intent per CRM account/email protects concurrent campaigns in this profile."""
    key = account_key(database, connection)
    with transaction(database):
        campaign_operations.current(database, campaign, task, direction, now, historical=True)
        old = database.execute(
            "SELECT o.id,o.task_id,o.call_id,o.status,o.result_json FROM campaign_crm_contacts c "
            "JOIN campaign_operations o ON o.id=c.operation_id "
            "WHERE c.crm_account_key=? AND c.email=?",
            (key, fields["email"].casefold()),
        ).fetchone()
        if old and not (retry_failed and old[3] == "failed"):
            return {
                "operation_id": old[0],
                "task_id": old[1],
                "call_id": old[2],
                "status": old[3],
                "result": json.loads(old[4]) if old[4] else None,
                "reused": True,
            }
        receipt = campaign_operations.begin(
            database,
            campaign,
            task,
            direction,
            "RecordCampaignInCrm",
            {"connection_id": connection, "contact": fields, "owner_epoch": task.epoch},
            ("crm",),
            now=now,
            identity=("crm-contact-retry:" + old[0])
            if old
            else "crm-contact:" + key + ":" + fields["email"].casefold(),
            historical=True,
        )
        database.execute(
            "INSERT INTO campaign_crm_contacts VALUES (?,?,?,?) "
            "ON CONFLICT(crm_account_key,email) DO UPDATE SET operation_id=excluded.operation_id, "
            "connection_id=excluded.connection_id",
            (key, connection, fields["email"].casefold(), receipt["operation_id"]),
        )
        return receipt


def mark(
    database: sqlite3.Connection,
    event: str,
    connection: str,
    email: str,
    receipt: dict[str, Any],
    *,
    now: float,
) -> None:
    with transaction(database):
        database.execute(
            "INSERT INTO campaign_crm_events VALUES (?,?,?,?,?,?,?,?) "
            "ON CONFLICT(event_id,crm_account_key,email) DO UPDATE SET "
            "operation_id=excluded.operation_id, "
            "status=excluded.status,problem=excluded.problem,updated_at=excluded.updated_at",
            (
                event,
                account_key(database, connection),
                connection,
                email.casefold(),
                receipt.get("operation_id"),
                receipt.get("status", "failed"),
                str(receipt.get("error", ""))[:1000],
                now,
            ),
        )


def events(database: sqlite3.Connection, campaign_id: str, connection: str) -> list[dict[str, Any]]:
    rows = database.execute(
        "SELECT e.id,e.email,e.kind,e.occurred_at,e.evidence_json FROM campaign_events e "
        "WHERE e.campaign_id=? AND e.kind IN "
        + RECORDED_KINDS
        + " AND NOT EXISTS(SELECT 1 FROM campaign_crm_events done "
        "WHERE done.event_id=e.id AND done.crm_account_key=? AND done.email='*' "
        "AND done.status='completed') ORDER BY EXISTS(SELECT 1 FROM campaign_crm_events s "
        "WHERE s.event_id=e.id AND s.crm_account_key=?),e.observed_at,e.id LIMIT 101",
        (campaign_id, account_key(database, connection), account_key(database, connection)),
    ).fetchall()
    return [
        dict(
            zip(
                ("id", "email", "kind", "occurred_at", "evidence"),
                [*row[:4], json.loads(row[4])],
                strict=True,
            )
        )
        for row in rows
    ]


def completed(database: sqlite3.Connection, event: str, connection: str, email: str) -> bool:
    return bool(
        database.execute(
            "SELECT 1 FROM campaign_crm_events WHERE event_id=? AND crm_account_key=? AND email=? "
            "AND status='completed'",
            (event, account_key(database, connection), email.casefold()),
        ).fetchone()
    )


def pending_count(database: sqlite3.Connection, campaign_id: str, connection: str) -> int:
    return database.execute(
        "SELECT count(*) FROM campaign_events e WHERE e.campaign_id=? AND e.kind IN "
        + RECORDED_KINDS
        + " AND NOT EXISTS "
        "(SELECT 1 FROM campaign_crm_events s WHERE s.event_id=e.id AND s.crm_account_key=? "
        "AND s.email='*' AND s.status='completed')",
        (campaign_id, account_key(database, connection)),
    ).fetchone()[0]


def reconcile_contact(
    database: sqlite3.Connection, operation: str, observed: dict[str, Any], *, now: float
) -> bool:
    """Report whether fresh-read reconciliation applied; retain the original outcome."""
    with transaction(database):
        row = database.execute(
            "SELECT status,result_json FROM campaign_operations WHERE id=?", (operation,)
        ).fetchone()
        if row and row[0] in CAMPAIGN_OPERATIONS.group("to_reconcile"):
            if row[0] == "started" and contact_in_flight(database, operation, now=now):
                return False
            result = {
                **observed,
                "reconciled_read": True,
                "original_outcome": json.loads(row[1]) if row[1] else None,
            }
            CAMPAIGN_OPERATIONS.move(
                database,
                operation,
                "completed",
                sources=CAMPAIGN_OPERATIONS.group("to_reconcile"),
                sets={"result_json": json.dumps(result), "updated_at": now},
            )
            return True
        return False


def contact_in_flight(database: sqlite3.Connection, operation: str, *, now: float) -> bool:
    """Only reconcile an abandoned started intent after its original owner is fenced."""
    row = database.execute(
        "SELECT task_id,arguments_json FROM campaign_operations WHERE id=?", (operation,)
    ).fetchone()
    if row is None:
        return False
    owner = tasks.find(database, row[0])
    original_epoch = json.loads(row[1]).get("owner_epoch")
    return bool(
        owner
        and owner.status == "running"
        and not owner.stop_requested
        and owner.lease_until > now
        and (original_epoch is None or owner.epoch == original_epoch)
    )
