"""Every Trail record the store keeps, merged from each of its sources (`trail`, `trail_cards`,
`trail_reviewed`, `trail_rolodex`, `trail_coding_jobs`, `trail_sleeps`): what What Atlas did
lists, less what the memory log says Atlas learned, which the API adds (`api.trail_handlers`),
and what the chat's ReadTrail reads. Unsorted. No network and no model."""

import sqlite3
from datetime import tzinfo

from atlas.store import (
    trail,
    trail_cards,
    trail_coding_jobs,
    trail_reviewed,
    trail_rolodex,
    trail_sleeps,
)
from atlas.store.trail import Entry


def kept(database: sqlite3.Connection, zone: tzinfo) -> list[Entry]:
    """Every record the store's sources hold; the Rolodex's page updates summed per day in
    `zone`, the user's."""
    return [
        *trail_cards.decided_cards(database),
        *trail_reviewed.receipts(database),
        *trail.routine_runs(database),
        *trail.atlas_results(database),
        *trail.briefs(database),
        *trail.files(database),
        *trail.invites(database),
        *trail.drafts(database),
        *trail_coding_jobs.coding_jobs_launched(database),
        *trail_coding_jobs.news_set_aside(database),
        *trail_rolodex.readings(database),
        *trail_rolodex.page_updates(database, zone),
        *trail_sleeps.records(database, zone),
    ]
