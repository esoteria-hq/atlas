"""Owned campaign outcomes come from provider observations, never model completion claims."""

import json
import secrets
import sqlite3
from typing import Any

from atlas.store.db import transaction


def record(
    database: sqlite3.Connection,
    *,
    campaign_id: str,
    operation_id: str,
    connection_id: str,
    external_id: str,
    kind: str,
    thread_id: str,
    occurred_at: str,
    evidence: dict[str, Any],
    now: float,
    recipient: str = "",
    sequence_step_id: str = "",
) -> bool:
    """Only an existing exact owned mailbox effect receives provider outcome history."""
    with transaction(database):
        owned = database.execute(
            "SELECT email,sequence_step_id FROM campaign_messages "
            "WHERE campaign_id=? AND operation_id=? AND connection_id=?",
            (campaign_id, operation_id, connection_id),
        ).fetchone()
        mailbox = owned is not None
        if owned is None and recipient:
            provider = database.execute(
                "SELECT leads_json FROM campaign_providers WHERE campaign_id=? "
                "AND connection_id=? AND launch_operation_id=? AND external_id=?",
                (campaign_id, connection_id, operation_id, evidence.get("provider_campaign_id")),
            ).fetchone()
            if provider:
                from atlas.store.campaign_providers import historical_recipients

                if recipient.casefold() in historical_recipients(database, campaign_id):
                    owned = (recipient.casefold(), sequence_step_id)
        if owned is None or not external_id or mailbox and not thread_id:
            raise ValueError("The event does not identify an owned campaign message/account.")
        return bool(
            database.execute(
                "INSERT OR IGNORE INTO campaign_events VALUES (?,?,?,?,?,?,?,?,?,?,?,?)",
                (
                    "cev_" + secrets.token_hex(8),
                    campaign_id,
                    operation_id,
                    connection_id,
                    external_id,
                    kind,
                    owned[0],
                    owned[1],
                    thread_id,
                    occurred_at,
                    now,
                    json.dumps(evidence),
                ),
            ).rowcount
        )


def list_events(
    database: sqlite3.Connection, campaign_id: str, *, limit: int = 50
) -> list[dict[str, Any]]:
    rows = database.execute(
        "SELECT id,operation_id,connection_id,external_id,kind,email,"
        "sequence_step_id,thread_id,occurred_at,observed_at,evidence_json FROM campaign_events "
        "WHERE campaign_id=? ORDER BY observed_at DESC,id LIMIT ?",
        (campaign_id, limit),
    ).fetchall()
    names = (
        "id",
        "operation_id",
        "connection_id",
        "external_id",
        "kind",
        "email",
        "sequence_step_id",
        "thread_id",
        "occurred_at",
        "observed_at",
        "evidence",
    )
    return [dict(zip(names, [*row[:10], json.loads(row[10])], strict=True)) for row in rows]


def counts(database: sqlite3.Connection, campaign_id: str) -> dict[str, int]:
    return {
        kind: database.execute(
            "SELECT count(DISTINCT "
            + ("email" if kind == "reply" else "connection_id || '/' || external_id")
            + ") FROM campaign_events "
            "WHERE campaign_id=? AND kind=?",
            (campaign_id, kind),
        ).fetchone()[0]
        for kind in ("sent", "delivered", "reply")
    }


def stopped(database: sqlite3.Connection, campaign_id: str, email: str) -> bool:
    return (
        database.execute(
            "SELECT 1 FROM campaign_events WHERE campaign_id=? AND email=? "
            "AND kind IN ('reply','bounce','optout') LIMIT 1",
            (campaign_id, email.casefold()),
        ).fetchone()
        is not None
    )


def owned_threads(
    database: sqlite3.Connection, campaign_id: str, email: str
) -> list[tuple[str, str, str]]:
    """Each mailbox thread this campaign's sends opened with `email`: (operation, connection,
    thread)."""
    return [
        (row[0], row[1], row[2])
        for row in database.execute(
            "SELECT operation_id,connection_id,thread_id FROM campaign_events WHERE campaign_id=? "
            "AND email=? AND kind='sent' AND thread_id!='' GROUP BY connection_id,thread_id "
            "ORDER BY min(observed_at)",
            (campaign_id, email.casefold()),
        )
    ]


def sent_step(
    database: sqlite3.Connection, campaign_id: str, email: str, step: str
) -> dict[str, Any] | None:
    row = database.execute(
        "SELECT thread_id,observed_at,occurred_at,connection_id FROM campaign_events "
        "WHERE campaign_id=? AND email=? AND sequence_step_id=? AND kind='sent' LIMIT 1",
        (campaign_id, email.casefold(), step),
    ).fetchone()
    return (
        {"thread_id": row[0], "observed_at": row[1], "occurred_at": row[2], "connection_id": row[3]}
        if row
        else None
    )
