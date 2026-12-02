"""Requested actions: the cards Atlas carried out at once, with no decision of the user's on a
card, each an internal receipt hidden from approval lists (`review_visibility`), and what let it
go (.scratch/approvals-auto-review/issues/07): the user's request with nothing checking it, one of
their Auto Review rules (its sentence), their Always allow on the account's action, or Auto Review
allowing it with no rule. A card an Auto Review card holds is kept here with nothing letting it
go: its Allow is the user's own decision, kept on the card (`decided_by`). `shown_at` is when Home
first showed one as a Result, which starts its money research (`financial.results_shown`)."""

import sqlite3
from dataclasses import dataclass
from typing import Literal

from atlas.store.db import transaction

# `allowed_once`: the user's Allow once on an Auto Review card for a call of its kind earlier in
# the turn, which lets the turn's others go unreviewed (`auto_review_blocks.allowed_this_turn`).
type AllowedBy = Literal["asked", "rule", "always_allow", "auto_review", "allowed_once"]


@dataclass(frozen=True)
class Allowed:
    """What let a requested action go with no card; `rule` is the user's sentence, as saved, for
    a rule and None otherwise."""

    by: AllowedBy
    rule: str | None = None


ASKED = Allowed("asked")


def record(
    database: sqlite3.Connection, card_id: str, task_id: str, allowed: Allowed | None
) -> None:
    """Keeps `card_id` as `task_id`'s requested action, let go by `allowed` (None for a card that
    waits inside an Auto Review card). Recording it again changes nothing."""
    with transaction(database):
        database.execute(
            "INSERT OR IGNORE INTO requested_actions(action_id, task_id, allowed_by, allowed_rule)"
            " VALUES (?, ?, ?, ?)",
            (
                card_id,
                task_id,
                allowed.by if allowed else None,
                allowed.rule if allowed else None,
            ),
        )
