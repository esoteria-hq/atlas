"""Every Trail record the store keeps, merged from each of its sources."""

import sqlite3
from collections.abc import Iterable
from datetime import tzinfo

from atlas.store import trail, trail_cards, trail_coding_jobs, trail_reviewed, trail_rolodex
from atlas.store.trail import Entry, Placed


def kept(database: sqlite3.Connection, zone: tzinfo) -> list[Entry]:
    """Every record the store's sources hold, unsorted; the Rolodex's page updates summed per day
    in `zone`, the user's."""
    return [
        *trail_cards.decided_cards(database),
        *trail.routine_runs(database),
        *_neither_cards_nor_runs(database, zone),
    ]


def kept_since(
    database: sqlite3.Connection, zone: tzinfo, since: float
) -> tuple[list[Entry], list[Placed]]:
    """`kept`, but the cards decided before `since` and every routine run are only placed: they
    grow with each day's work, and `worded` words the few a page shows."""
    cards = trail_cards.placed_cards(database)
    newer = [card.id.removeprefix(trail_cards.CARD) for card in cards if card.at >= since]
    return (
        [
            *trail_cards.decided_cards(database, newer),
            *_neither_cards_nor_runs(database, zone),
        ],
        [*(card for card in cards if card.at < since), *trail.placed_runs(database)],
    )


def worded(database: sqlite3.Connection, ids: Iterable[str]) -> list[Entry]:
    """The records of `ids` that `kept_since` only placed; one gone since then has none."""
    cards: list[str] = []
    runs: list[str] = []
    for each in ids:
        if each.startswith(trail_cards.CARD):
            cards.append(each.removeprefix(trail_cards.CARD))
        elif each.startswith(trail.RUN):
            runs.append(each.removeprefix(trail.RUN))
    return [
        *(trail_cards.decided_cards(database, cards) if cards else ()),
        *(trail.routine_runs(database, runs) if runs else ()),
    ]


def _neither_cards_nor_runs(database: sqlite3.Connection, zone: tzinfo) -> list[Entry]:
    return [
        *trail_reviewed.receipts(database),
        *trail.atlas_results(database),
        *trail.briefs(database),
        *trail.files(database),
        *trail.invites(database),
        *trail.drafts(database),
        *trail_coding_jobs.coding_jobs_launched(database),
        *trail_coding_jobs.news_set_aside(database),
        *trail_rolodex.readings(database),
        *trail_rolodex.page_updates(database, zone),
    ]
