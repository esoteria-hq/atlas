"""Every Trail record the store keeps, merged from each of its sources: worded whole (`kept`), or
placed whole (`placed`) and worded a few at a time (`worded`)."""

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
        *_worded_whole(database, zone),
    ]


def placed(database: sqlite3.Connection, zone: tzinfo) -> list[Placed]:
    """Where each of `kept` stands, unsorted. Cards and routine runs, which grow with every day's
    work, are left for `worded`."""
    return [
        *trail_cards.placed_cards(database),
        *trail.placed_runs(database),
        *map(Placed.of, _worded_whole(database, zone)),
    ]


def worded(database: sqlite3.Connection, ids: Iterable[str]) -> list[Entry]:
    """The records of `ids` that `placed` left unworded, unsorted; one gone since has none."""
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


def _worded_whole(database: sqlite3.Connection, zone: tzinfo) -> list[Entry]:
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
