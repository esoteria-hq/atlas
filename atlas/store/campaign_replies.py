"""Sourced Atlas reply assessments and private response drafts never establish a performed send."""

import hashlib
import json
import sqlite3
from email.utils import getaddresses
from typing import Any

from atlas.campaign_types import Campaign
from atlas.store import campaigns, left_out, rolodex_people, tasks
from atlas.store.db import transaction
from atlas.store.prospects import list_rows
from atlas.store.rolodex_rules import is_address

CATEGORIES = (
    "positive",
    "objection",
    "later",
    "referral",
    "wrong_person",
    "out_of_office",
    "opt_out",
    "unclear",
)


def voice_key(campaign: Campaign) -> str:
    return hashlib.sha256(
        json.dumps(
            [campaign.plan.tone, campaign.plan.cta, campaign.skill_versions], sort_keys=True
        ).encode()
    ).hexdigest()


def event(database: sqlite3.Connection, campaign_id: str, event_id: str) -> dict[str, Any]:
    row = database.execute(
        "SELECT email,connection_id,thread_id,evidence_json FROM campaign_events "
        "WHERE campaign_id=? AND id=? AND kind='reply'",
        (campaign_id, event_id),
    ).fetchone()
    if row is None:
        raise ValueError("Choose an actual retained reply event for this campaign.")
    evidence = json.loads(row[3])
    addresses = getaddresses([str(evidence.get("from", ""))])
    sender = addresses[0][1].casefold() if len(addresses) == 1 else ""
    return {
        "email": row[0],
        "reply_sender": sender if is_address(sender) else "",
        "connection_id": row[1],
        "thread_id": row[2],
        "evidence": evidence,
    }


def triage(
    database: sqlite3.Connection,
    campaign: Campaign,
    event_id: str,
    category: str,
    quote: str,
    reason: str,
    task: tasks.Task,
    direction_revision: str | None,
    *,
    now: float,
) -> None:
    """Keep the assessment distinct from supplier facts; suppress the exact opt-out sender."""
    with transaction(database):
        campaigns.require_owner(database, task, direction_revision, now)
        source = event(database, campaign.id, event_id)
        if (
            category not in CATEGORIES
            or not quote
            or quote not in source["evidence"].get("text", "")
        ):
            raise ValueError(
                "Choose a supported category and an exact quote from the retained reply."
            )
        if category == "opt_out" and not source["reply_sender"]:
            raise ValueError("Resolve the actual reply sender before applying an opt-out.")
        previous = database.execute(
            "SELECT category FROM campaign_reply_work WHERE event_id=?", (event_id,)
        ).fetchone()
        if previous and previous[0] == "opt_out" and category != "opt_out":
            raise ValueError(
                "Do not silently undo an opt-out; retain the original recipient request."
            )
        database.execute(
            "INSERT INTO campaign_reply_work VALUES (?,?,?,?,NULL,?,?,?) "
            "ON CONFLICT(event_id) DO UPDATE SET category=excluded.category,quote=excluded.quote,"
            "re"
            "ason=excluded.reason,draft_json=NULL,voice_key=excluded.voice_key"
            ",task_id=excluded.task_id,updated_at=excluded.updated_at",
            (event_id, category, quote, reason, voice_key(campaign), task.id, now),
        )
        campaigns.link_task(database, campaign.id, task)
        if category == "opt_out":
            _opted_out(database, campaign, event_id, source["reply_sender"], quote, now=now)


def _opted_out(
    database: sqlite3.Connection,
    campaign: Campaign,
    event_id: str,
    sender: str,
    quote: str,
    *,
    now: float,
) -> None:
    """Leave the person who asked to stop out for good: their Rolodex page (made when they have
    none), and with it their name at their company as the campaign found them, so a later
    campaign that finds them by name drops them before any lookup."""
    listed = campaign.plan.prospect_list_id
    rows = list_rows(database, listed, limit=10000).rows if listed else []
    found = next((row.prospect for row in rows if row.prospect.email.casefold() == sender), None)
    rolodex_people.leave_out(
        sender,
        by="them",
        why=quote,
        source=f"campaign {campaign.id} reply {event_id}",
        name=(found.name.strip() or None) if found else None,
    )
    if found and found.name.strip() and found.company.strip():
        left_out.leave_out(database, email=sender, name=found.name, company=found.company, now=now)


def draft(
    database: sqlite3.Connection,
    campaign: Campaign,
    event_id: str,
    subject: str,
    body: str,
    task: tasks.Task,
    direction_revision: str | None,
    *,
    now: float,
) -> dict[str, Any]:
    """A separately requested private draft after Stop still needs current source and voice."""
    with transaction(database):
        campaigns.require_owner(database, task, direction_revision, now)
        source = event(database, campaign.id, event_id)
        if not source["reply_sender"]:
            raise ValueError("Resolve the actual reply sender before preparing a response.")
        assessed = database.execute(
            "SELECT category,quote FROM campaign_reply_work WHERE event_id=?", (event_id,)
        ).fetchone()
        if assessed is None:
            raise ValueError("Triage the actual conversation before drafting a response.")
        if assessed[0] == "opt_out" or any(
            p.email in {source["email"], source["reply_sender"]}
            for p in left_out.left_out_people(database)
        ):
            raise ValueError("This person opted out or was excluded; prepare no further outreach.")
        prepared = {
            "kind": "Atlas response draft",
            "to": source["reply_sender"],
            "thread_id": source["thread_id"],
            "connection_id": source["connection_id"],
            "subject": subject,
            "body": body,
            "source_quote": assessed[1],
            "category": assessed[0],
            "tone": campaign.plan.tone,
        }
        database.execute(
            "UPDATE campaign_reply_work SET "
            "draft_json=?,voice_key=?,task_id=?,updated_at=? WHERE event_id=?",
            (json.dumps(prepared), voice_key(campaign), task.id, now, event_id),
        )
        campaigns.link_task(database, campaign.id, task)
        return prepared


def read(database: sqlite3.Connection, campaign: Campaign, event_id: str) -> dict[str, Any]:
    source = event(database, campaign.id, event_id)
    row = database.execute(
        "SELECT category,quote,reason,draft_json,voice_key FROM "
        "campaign_reply_work WHERE event_id=?",
        (event_id,),
    ).fetchone()
    if row is None:
        return {"source": source, "assessment": None, "draft": None}
    return {
        "source": source,
        "assessment": {"category": row[0], "quote": row[1], "reason": row[2]},
        "draft": json.loads(row[3]) if row[3] and row[4] == voice_key(campaign) else None,
        "draft_stale": bool(row[3] and row[4] != voice_key(campaign)),
    }
