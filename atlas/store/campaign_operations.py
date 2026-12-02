"""Durable campaign operation receipts prevent repeated work across tasks and revisions."""

import hashlib
import json
import secrets
import sqlite3
from datetime import UTC, datetime
from typing import Any

from atlas.campaign_types import Campaign
from atlas.store import campaigns, sales_receipts, tasks
from atlas.store.approvals import find_card
from atlas.store.campaign_lifecycles import (
    CAMPAIGN_OPERATIONS,
    CAMPAIGNS,
    CampaignOperationStatus,
)
from atlas.store.db import transaction
from atlas.store.lifecycles import APPROVALS
from atlas.tool_names import current_name, old_names


def current(
    database: sqlite3.Connection,
    campaign: Campaign,
    task: tasks.Task,
    direction_revision: str | None,
    now: float,
    *,
    historical: bool = False,
) -> None:
    """Fence both the authenticated task and current campaign before any external request."""
    campaigns.require_owner(database, task, direction_revision, now)
    found = database.execute(
        "SELECT revision,status FROM campaigns WHERE id=?", (campaign.id,)
    ).fetchone()
    if (
        found is None
        or found[0] != campaign.revision
        or not historical
        and found[1] in CAMPAIGNS.group("not_going")
    ):
        raise ValueError("This campaign changed, paused or stopped; read its current plan.")


def begin(
    database: sqlite3.Connection,
    campaign: Campaign,
    task: tasks.Task,
    direction_revision: str | None,
    tool: str,
    arguments: dict[str, Any],
    requirements: tuple[str, ...],
    *,
    now: float,
    identity: str = "",
    historical: bool = False,
) -> dict[str, Any]:
    """An exact completed operation reuses evidence; any unfinished receipt blocks replay."""
    correction = (
        historical
        and tool == "EditInstantlyCampaignQueue"
        and arguments.get("method") in {"patchLead", "deleteLead", "patchCampaign", "bulkAddLeads"}
    )
    if historical and tool not in {"EditCrmRecord", "RecordCampaignInCrm"} and not correction:
        raise ValueError(
            "Historical record-keeping never authorizes a campaign send or paid lookup."
        )
    encoded = json.dumps(arguments, sort_keys=True, ensure_ascii=False)
    keys = _keys(tool, identity or encoded)
    key = keys[0]
    with transaction(database):
        current(database, campaign, task, direction_revision, now, historical=historical)
        campaigns.link_task(database, campaign.id, task)
        row = _receipt(database, campaign.id, keys)
        if row:
            return {
                "operation_id": row[0],
                "task_id": row[1],
                "call_id": row[2],
                "status": row[3],
                "result": json.loads(row[4]) if row[4] else None,
                "reused": True,
            }
        _unresolved_corrections(database, campaign.id, correction)
        operation_id = "cop_" + secrets.token_hex(8)
        call_id = operation_id
        if not tasks.start_step(database, task, call_id, tool, encoded):
            raise ValueError("The task no longer owns this campaign operation.")
        database.execute(
            "INSERT INTO campaign_operations(id,campaign_id,input_key,revision,task_id,call_id,"
            "tool,"
            "arguments_json,requirements_json,status,result_json,created_at,updated_at) "
            "VALUES (?,?,?,?,?,?,?,?,?,'started',NULL,?,?)",
            (
                operation_id,
                campaign.id,
                key,
                campaign.revision,
                task.id,
                call_id,
                tool,
                encoded,
                json.dumps(requirements),
                now,
                now,
            ),
        )
        if historical:
            database.execute(
                "UPDATE campaign_operations SET purpose=? WHERE id=?",
                ("correction" if correction else "recordkeeping", operation_id),
            )
        if not historical:
            CAMPAIGNS.move(
                database,
                campaign.id,
                "running",
                sources=CAMPAIGNS.group("going"),
                sets={"updated_at": now},
            )
        return {
            "operation_id": operation_id,
            "task_id": task.id,
            "call_id": call_id,
            "status": "started",
            "result": None,
            "reused": False,
        }


def _keys(tool: str, identity: str) -> list[str]:
    """The receipt keys of `tool`'s operation on `identity`: by the tool's name now (the one a
    new receipt is kept under), then by each name it had, so a receipt kept before a rename
    (`atlas.tool_names`) still stops the work being done, or paid for, again."""
    now = current_name(tool)
    return [
        hashlib.sha256(json.dumps([name, identity], ensure_ascii=False).encode()).hexdigest()
        for name in (now, *old_names(now))
    ]


def _receipt(
    database: sqlite3.Connection, campaign_id: str, keys: list[str]
) -> tuple[Any, ...] | None:
    """The campaign's receipt kept under any of `keys`, the newest first."""
    return database.execute(
        "SELECT id,task_id,call_id,status,result_json FROM campaign_operations "
        f"WHERE campaign_id=? AND input_key IN ({','.join('?' * len(keys))}) "
        "ORDER BY created_at DESC LIMIT 1",
        (campaign_id, *keys),
    ).fetchone()


def _unresolved_corrections(
    database: sqlite3.Connection, campaign_id: str, correction: bool
) -> None:
    if (
        correction
        and database.execute(
            "SELECT 1 FROM campaign_operations WHERE campaign_id=? AND purpose='correction' "
            f"AND status IN {CAMPAIGN_OPERATIONS.sql('unresolved')} LIMIT 1",
            (campaign_id,),
        ).fetchone()
    ):
        raise ValueError("An earlier correction is unresolved; reconcile it before new writes.")


def previous_identity(
    database: sqlite3.Connection, campaign_id: str, tool: str, identity: str
) -> dict[str, Any] | None:
    row = _receipt(database, campaign_id, _keys(tool, identity))
    return (
        {
            "operation_id": row[0],
            "task_id": row[1],
            "call_id": row[2],
            "status": row[3],
            "result": json.loads(row[4]) if row[4] else None,
            "reused": True,
        }
        if row
        else None
    )


def finish(
    database: sqlite3.Connection, operation_id: str, result: dict[str, Any], *, now: float
) -> str:
    """Retain returned evidence even after Stop; uncertain effects are never silently retried."""
    status: CampaignOperationStatus = (
        "uncertain"
        if result.get("uncertain")
        else "failed"
        if "error" in result
        else "waiting"
        if result.get("approval_id") and not result.get("executed")
        else "completed"
    )
    encoded = json.dumps(result, ensure_ascii=False)
    if len(encoded) > 4_000_000:
        result = {
            "uncertain": True,
            "error": "Operation result exceeds the retained evidence bound; "
            "reconcile before continuing.",
        }
        encoded = json.dumps(result)
        status = "uncertain"
    with transaction(database):
        CAMPAIGN_OPERATIONS.move(
            database,
            operation_id,
            status,
            sources=("started",),
            sets={"result_json": encoded, "updated_at": now},
        )
    _finish_campaign_if_done(database, operation_id, now)
    return status


def recorded(
    database: sqlite3.Connection, operation_id: str
) -> tuple[str, dict[str, Any], dict[str, Any], str, str]:
    """Successful profile-owned retained work is source evidence, not new execution authority."""
    row = database.execute(
        "SELECT tool,arguments_json,result_json,task_id,call_id FROM campaign_operations "
        "WHERE id=? AND status='completed'",
        (operation_id,),
    ).fetchone()
    if row is None or not row[2]:
        raise ValueError("Choose a completed successful retained campaign operation.")
    result: dict[str, Any] = json.loads(row[2])
    if "error" in result or result.get("uncertain"):
        raise ValueError("Failed or uncertain work cannot supply imported evidence.")
    return current_name(row[0]), json.loads(row[1]), result, row[3], row[4]


def settle_card(database: sqlite3.Connection, card_id: str, *, now: float) -> None:
    """Materialize only a bound terminal receipt; never re-execute waiting/unknown effects."""
    row = database.execute(
        "SELECT operation_id FROM campaign_operation_cards WHERE card_id=?", (card_id,)
    ).fetchone()
    card = find_card(database, card_id)
    if row is None or card is None or card.status not in APPROVALS.group("send_ended"):
        return
    result = sales_receipts.observed(
        database, card, datetime.fromtimestamp(now, UTC).isoformat(), full=True
    )
    endings: dict[str, CampaignOperationStatus] = {
        "sent": "completed",
        "failed": "failed",
        "unknown": "uncertain",
    }
    status = endings[card.status]
    encoded = json.dumps(result, ensure_ascii=False)
    if len(encoded) > 4_000_000:
        encoded = json.dumps(
            {
                "error": "Receipt evidence exceeds the retained bound; reconcile "
                "before continuing.",
                "uncertain": True,
            }
        )
        status = "uncertain"
    with transaction(database):
        CAMPAIGN_OPERATIONS.move(
            database,
            row[0],
            status,
            sources=CAMPAIGN_OPERATIONS.group("not_completed"),
            sets={"result_json": encoded, "updated_at": now},
        )
    _finish_campaign_if_done(database, row[0], now)


def _finish_campaign_if_done(database: sqlite3.Connection, operation_id: str, now: float) -> None:
    """The last step that ends a campaign's work finishes the campaign."""
    found = database.execute(
        "SELECT campaign_id FROM campaign_operations WHERE id=?", (operation_id,)
    ).fetchone()
    if found:
        campaigns.finish_if_done(database, found[0], now=now)


def mark_uncertain(database: sqlite3.Connection, task_id: str, call_id: str) -> None:
    with transaction(database):
        database.execute(
            "UPDATE task_steps SET status='uncertain' WHERE task_id=? AND call_id=?",
            (task_id, call_id),
        )
