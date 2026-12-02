"""Pre-upgrade fixtures insert the old card schema without calling today's versioned store."""

import json
import sqlite3
import uuid
from typing import Literal

from atlas.card_kinds import CardKind
from atlas.store.approvals import Card, DecidedBy, JsonObject
from atlas.store.lifecycles import APPROVALS


def create_legacy_card(
    database: sqlite3.Connection,
    *,
    session_id: str,
    tool_call_id: str,
    connection_id: str | None,
    account: str,
    kind: CardKind,
    payload: JsonObject,
    summary: str,
    now: float,
) -> Card:
    identifier = uuid.uuid4().hex
    database.execute(
        "INSERT INTO approvals(id,session_id,tool_call_id,connection_id,account,kind,payload,"
        "summary,status,created_at) VALUES(?,?,?,?,?,?,?,?,'pending',?)",
        (
            identifier,
            session_id,
            tool_call_id,
            connection_id,
            account,
            kind,
            json.dumps(payload),
            summary,
            now,
        ),
    )
    return Card(
        id=identifier,
        session_id=session_id,
        tool_call_id=tool_call_id,
        connection_id=connection_id,
        account=account,
        kind=kind,
        payload=payload,
        summary=summary,
        status="pending",
        problem=None,
        proposed_payload=None,
        result_id=None,
        result_link=None,
        outcome=None,
        created_at=now,
        decided_at=None,
    )


def dismiss_legacy_card(
    database: sqlite3.Connection,
    card_id: str,
    *,
    now: float,
    by: DecidedBy | None = None,
    problem: str | None = None,
) -> None:
    """Set the waiting card aside as the release before did: when, by whom and why."""
    APPROVALS.move(
        database,
        card_id,
        "dismissed",
        sources=("pending",),
        sets={"decided_at": now, "decided_by": by, "problem": problem},
    )


def send_legacy_card(
    database: sqlite3.Connection,
    card_id: str,
    status: Literal["sent", "unknown"],
    *,
    now: float,
    problem: str | None = None,
) -> None:
    """The user's press on the waiting card and how its send ended, as the release before kept
    them."""
    database.execute(
        "UPDATE approvals SET status='sending',decided_at=?,decided_by='pressed' "
        "WHERE id=? AND status='pending'",
        (now, card_id),
    )
    APPROVALS.move(database, card_id, status, sources=("sending",), sets={"problem": problem})
