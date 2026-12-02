"""Persist campaign revision/account/recipient fences across delayed review and provider retries."""

import json
import sqlite3
from datetime import UTC, datetime
from email.utils import getaddresses
from typing import Any

from atlas.authority import AuthorityChanged
from atlas.campaign_types import parse_plan
from atlas.store import campaign_events, campaign_progress, campaign_work
from atlas.store.approvals import Card, find_card
from atlas.store.campaign_lifecycles import CAMPAIGNS


def bind(database: sqlite3.Connection, card_id: str, task_id: str) -> None:
    database.execute(
        "INSERT OR IGNORE INTO campaign_operation_cards SELECT a.id,o.id "
        "FROM approvals a JOIN campaign_operations o ON o.call_id=a.tool_call_id "
        "WHERE a.id=? AND o.task_id=?",
        (card_id, task_id),
    )


def mailbox_recipient(database: sqlite3.Connection, card_id: str) -> tuple[str, str] | None:
    """The campaign and person a card's mailbox send is for; None for any other card."""
    row = database.execute(
        "SELECT m.campaign_id,m.email FROM campaign_operation_cards b "
        "JOIN campaign_messages m ON m.operation_id=b.operation_id WHERE b.card_id=?",
        (card_id,),
    ).fetchone()
    return (row[0], row[1]) if row else None


def check(database: sqlite3.Connection, card_id: str, *, now: float | None = None) -> None:
    """Additional restrictions only; existing review, task authority and ownership still apply."""
    row = database.execute(
        "SELECT o.id,o.campaign_id,o.revision,c.revision,c.status,r.plan_json,o.purpose "
        "FROM campaign_operation_cards b JOIN campaign_operations o ON o.id=b.operation_id "
        "JOIN campaigns c ON c.id=o.campaign_id JOIN campaign_revisions r ON r.campaign_id=c.id "
        "AND r.revision=c.revision WHERE b.card_id=?",
        (card_id,),
    ).fetchone()
    if row is None:
        return
    if row[2] != row[3] or row[6] != "recordkeeping" and row[4] in CAMPAIGNS.group("not_going"):
        raise AuthorityChanged("This campaign changed or paused/stopped; prepare current work.")
    card = find_card(database, card_id)
    if card is None:
        raise AuthorityChanged(
            "The campaign receipt was removed; no further dispatch is permitted."
        )
    if row[6] == "recordkeeping" and card.kind != "crm.change":
        raise AuthorityChanged("Historical record-keeping never authorizes sending or paid work.")
    if card.kind != "email.send":
        return
    _email(database, row, card, now)


def _email(
    database: sqlite3.Connection, row: tuple[Any, ...], card: Card, now: float | None
) -> None:
    plan = parse_plan(json.loads(row[5]))
    slot = database.execute(
        "SELECT email,sequence_step_id FROM campaign_messages WHERE operation_id=?", (row[0],)
    ).fetchone()
    addresses = {
        email.casefold()
        for _, email in getaddresses(
            [*card.payload.get("to", []), *card.payload.get("cc", []), *card.payload.get("bcc", [])]
        )
    }
    if (
        slot is None
        or addresses != {slot[0]}
        or plan.mode != "send"
        or card.connection_id != plan.sender_connection_id
    ):
        raise AuthorityChanged("The receipt does not match its exact campaign recipient/sender.")
    person = next(
        (
            person
            for person in campaign_progress.people(database, plan, row[1])
            if person.prospect.email.casefold() == slot[0]
        ),
        None,
    )
    if person is None or campaign_events.stopped(database, row[1], slot[0]):
        raise AuthorityChanged("This campaign person is now excluded or replied; do not send.")
    checklist = campaign_progress.checklist(person, plan, database, row[1])["requirements"]
    if any(
        value["status"] != "completed"
        for name, value in checklist.items()
        if name not in {"draft", "sending", "crm"}
    ):
        raise AuthorityChanged(
            "Current campaign preparation changed; prepare the remaining work again."
        )
    assessment = campaign_work.prepared(database, row[1], plan, person, "qualification")
    if assessment and assessment["value"].get("qualifies") is not True:
        raise AuthorityChanged("The campaign person no longer qualifies.")
    draft = campaign_work.prepared(
        database, row[1], plan, person, "draft", sequence_step_id=slot[1]
    )
    if draft is None or (card.payload.get("subject"), card.payload.get("body")) != (
        draft["value"]["subject"],
        draft["value"]["body"],
    ):
        raise AuthorityChanged(
            "This sequence draft changed after preparation; do not send the old receipt."
        )
    if now is not None:
        from atlas.store import campaign_timing, campaigns

        current = campaigns.find(database, row[1])
        assert current is not None
        try:
            campaign_timing.ready(
                database, current, slot[0], slot[1], datetime.fromtimestamp(now, UTC)
            )
        except ValueError as error:
            raise AuthorityChanged(str(error)) from error
