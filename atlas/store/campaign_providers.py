"""Bind actual owned provider campaign identities to frozen local campaign preparation."""

import json
import sqlite3
from typing import Any

from atlas.store.db import transaction
from atlas.tool_names import old_names


def find(database: sqlite3.Connection, campaign_id: str) -> dict[str, Any] | None:
    row = database.execute(
        "SELECT connection_id,provider,external_id,preparation_operation_id,"
        "launch_operation_id,prepared_revision,leads_json,sequence_json,snapshot_json,checked_at "
        "FROM campaign_providers WHERE campaign_id=? ORDER BY rowid DESC LIMIT 1",
        (campaign_id,),
    ).fetchone()
    if row is None:
        return None
    names = (
        "connection_id",
        "provider",
        "external_id",
        "preparation_operation_id",
        "launch_operation_id",
        "revision",
        "leads",
        "sequence",
        "snapshot",
        "checked_at",
    )
    return dict(
        zip(
            names,
            [
                *row[:6],
                json.loads(row[6]),
                json.loads(row[7]),
                json.loads(row[8]) if row[8] else None,
                row[9],
            ],
            strict=True,
        )
    )


def owned_ids(database: sqlite3.Connection) -> list[str]:
    """Every campaign with a bound owned provider queue, including paused and stopped ones."""
    return [
        row[0] for row in database.execute("SELECT DISTINCT campaign_id FROM campaign_providers")
    ]


def bind(
    database: sqlite3.Connection,
    campaign_id: str,
    connection_id: str,
    external_id: str,
    operation_id: str,
    revision: int,
    leads: dict[str, Any],
    sequence: list[dict[str, Any]],
) -> None:
    with transaction(database):
        database.execute(
            (
                "INSERT OR IGNORE INTO campaign_providers VALUES (?,?, "
                "'instantly',?, ?,NULL,?,?,?,NULL,NULL)"
            ),
            (
                campaign_id,
                connection_id,
                external_id,
                operation_id,
                revision,
                json.dumps(leads),
                json.dumps(sequence),
            ),
        )


def launched(
    database: sqlite3.Connection, campaign_id: str, external_id: str, operation_id: str
) -> None:
    with transaction(database):
        database.execute(
            "UPDATE campaign_providers SET launch_operation_id=? WHERE "
            "campaign_id=? AND external_id=?",
            (operation_id, campaign_id, external_id),
        )


def snapshot(
    database: sqlite3.Connection,
    campaign_id: str,
    external_id: str,
    value: dict[str, Any],
    *,
    now: float,
) -> bool:
    encoded = json.dumps(value, sort_keys=True)
    with transaction(database):
        old = database.execute(
            "SELECT snapshot_json FROM campaign_providers WHERE campaign_id=? AND external_id=?",
            (campaign_id, external_id),
        ).fetchone()
        database.execute(
            (
                "UPDATE campaign_providers SET snapshot_json=?,checked_at=? WHERE "
                "campaign_id=? AND external_id=?"
            ),
            (encoded, now, campaign_id, external_id),
        )
    return old is None or old[0] != encoded


def counts(database: sqlite3.Connection, campaign_id: str) -> dict[str, int]:
    found = find(database, campaign_id)
    if not found or not found["snapshot"] or not found["snapshot"].get("roster_matches"):
        return {}
    value = found["snapshot"]
    return {
        "scheduled": max(0, value["scheduled"] - value["sent"]),
        "sent": value["sent"],
        "reply": value["reply"],
    }


def prepared(
    database: sqlite3.Connection,
    campaign_id: str,
    found: dict[str, Any],
    leads: dict[str, Any],
    sequence: list[dict[str, Any]],
    revision: int,
) -> None:
    "Advance current provider preparation while preserving every earlier recipient/sequence proof."
    with transaction(database):
        database.execute(
            "INSERT OR IGNORE INTO campaign_provider_history VALUES (?,?,?,?,?,?)",
            (
                campaign_id,
                found["connection_id"],
                found["external_id"],
                found["revision"],
                json.dumps(found["leads"]),
                json.dumps(found["sequence"]),
            ),
        )
        database.execute(
            "INSERT OR IGNORE INTO campaign_provider_history VALUES (?,?,?,?,?,?)",
            (
                campaign_id,
                found["connection_id"],
                found["external_id"],
                revision,
                json.dumps(leads),
                json.dumps(sequence),
            ),
        )
        database.execute(
            "UPDATE campaign_providers SET prepared_revision=?,leads_json=?,"
            "sequence_json=? WHERE campaign_id=? AND connection_id=? AND external_id=?",
            (
                revision,
                json.dumps(leads),
                json.dumps(sequence),
                campaign_id,
                found["connection_id"],
                found["external_id"],
            ),
        )


def historical_recipients(database: sqlite3.Connection, campaign_id: str) -> set[str]:
    found = find(database, campaign_id)
    if found is None:
        return set()
    rows = database.execute(
        "SELECT leads_json FROM campaign_provider_history WHERE campaign_id=? "
        "AND connection_id=? AND external_id=?",
        (campaign_id, found["connection_id"], found["external_id"]),
    ).fetchall()
    values = [found["leads"], *(json.loads(row[0]) for row in rows)]
    owned = {str(lead["email"]).casefold() for value in values for lead in value.values()}
    # Corrections recorded under the tool's old name too (`atlas.tool_names`).
    corrections = ("EditInstantlyCampaignQueue", *old_names("EditInstantlyCampaignQueue"))
    additions = database.execute(
        "SELECT arguments_json FROM campaign_operations WHERE campaign_id=? "
        f"AND tool IN ({','.join('?' * len(corrections))}) AND status='completed' "
        "AND json_extract(arguments_json,'$.method')='bulkAddLeads' "
        "AND json_extract(arguments_json,'$.connection_id')=? "
        "AND json_extract(arguments_json,'$.id')=?",
        (campaign_id, *corrections, found["connection_id"], found["external_id"]),
    ).fetchall()
    for row in additions:
        owned.update(str(lead["email"]).casefold() for lead in json.loads(row[0])["body"]["leads"])
    return owned


def historical_accounts(database: sqlite3.Connection, campaign_id: str) -> set[str]:
    found = find(database, campaign_id)
    if found is None:
        return set()
    rows = database.execute(
        "SELECT r.plan_json FROM campaign_revisions r WHERE r.campaign_id=? "
        "AND (r.revision=? OR EXISTS(SELECT 1 FROM campaign_provider_history h "
        "WHERE h.campaign_id=r.campaign_id AND h.revision=r.revision))",
        (campaign_id, found["revision"]),
    ).fetchall()
    return {
        str(account).casefold() for row in rows for account in json.loads(row[0])["sender_accounts"]
    }
