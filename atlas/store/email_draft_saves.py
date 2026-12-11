"""An email card's mailbox save claims the card once and retains uncertainty across restarts."""

import json
import sqlite3
from dataclasses import dataclass
from typing import Literal

from atlas.store import approvals
from atlas.store.approvals import Card, JsonObject
from atlas.store.db import transaction

UNKNOWN = (
    "Atlas can't tell whether it was saved. Check your mailbox's Drafts before saving again. "
    "Nothing was sent."
)
SAVING = "Saving to your mailbox's Drafts. Nothing is being sent."


@dataclass(frozen=True)
class ClaimTarget:
    """Optional card updates applied atomically when claiming an email draft save."""

    summary: str | None = None
    connection_id: str | None = None
    account: str | None = None


def claim(
    database: sqlite3.Connection,
    card: Card,
    payload: JsonObject,
    *,
    now: float,
    target: ClaimTarget | None = None,
) -> Card | None:
    """Claim exactly the reviewed pending version before any mailbox work, named by `target`
    when given; None if it changed."""
    with transaction(database):
        claimed = approvals.start_sending(
            database,
            card.id,
            payload,
            now=now,
            by="pressed",
            expected_revision=card.content_revision,
            summary=target.summary if target else None,
            connection_id=target.connection_id if target else None,
            account=target.account if target else None,
        )
        if claimed is None:
            return None
        database.execute(
            "UPDATE approvals SET outcome=?,problem=? WHERE id=?",
            (json.dumps({"saving_to_drafts": True}), SAVING, card.id),
        )
    return approvals.find_card(database, card.id)


def finish(
    database: sqlite3.Connection,
    card_id: str,
    status: Literal["pending", "unknown"],
    *,
    problem: str,
    prior_draft: tuple[str, str | None] | None = None,
) -> Card:
    """Settle only this save as not saved: a known refusal can wait again; uncertainty never
    replays it."""
    if status == "pending":
        if prior_draft is not None:
            kept: dict[str, object] = {"saved_to_drafts": prior_draft[0]}
            if prior_draft[1] is not None:
                kept["draft_version"] = prior_draft[1]
            return _settle(database, card_id, status, problem, json.dumps(kept), prior_draft[0])
        return _settle(database, card_id, status, problem, None, None)
    unsaved = {"saving_to_drafts": True, "saved_to_drafts": None}
    return _settle(database, card_id, status, problem, json.dumps(unsaved), None)


def saved(
    database: sqlite3.Connection,
    card_id: str,
    *,
    problem: str,
    draft_id: str,
    mailbox: str,
    draft_version: str | None = None,
) -> Card:
    """Settle only this save as saved, in `mailbox` ("Gmail", "Outlook")."""
    outcome: dict[str, object] = {
        "saving_to_drafts": True,
        "saved_to_drafts": draft_id,
        "mailbox": mailbox,
    }
    if draft_version is not None:
        outcome["draft_version"] = draft_version
    return _settle(database, card_id, "dismissed", problem, json.dumps(outcome), draft_id)


def _settle(
    database: sqlite3.Connection,
    card_id: str,
    status: str,
    problem: str,
    outcome: str | None,
    draft_id: str | None,
) -> Card:
    with transaction(database):
        database.execute(
            "UPDATE approvals SET status=?,problem=?,outcome=?,result_id=?,"
            "decided_at=CASE WHEN ?='pending' THEN NULL ELSE decided_at END,"
            "decided_by=CASE WHEN ?='pending' THEN NULL ELSE decided_by END "
            "WHERE id=? AND status='sending' AND json_extract(outcome,'$.saving_to_drafts')=1",
            (status, problem, outcome, draft_id, status, status, card_id),
        )
    card = approvals.find_card(database, card_id)
    assert card is not None
    return card


def settle_interrupted(database: sqlite3.Connection) -> None:
    """A save cut off by a restart may already exist in Drafts, so it must never send or replay."""
    with transaction(database):
        database.execute(
            "UPDATE approvals SET status='unknown',problem=? WHERE status='sending' "
            "AND json_extract(outcome,'$.saving_to_drafts')=1",
            (UNKNOWN,),
        )
