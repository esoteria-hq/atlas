"""Requested actions: the cards Atlas carried out at once, with no decision of the user's on a
card, each an internal receipt hidden from approval lists, and what let it go."""

import sqlite3
from dataclasses import dataclass
from typing import Literal

from atlas.store.db import transaction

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
