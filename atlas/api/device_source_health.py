"""Local-source health reports current scope and refusals, and that nothing on a Device tells
Atlas of a change: a selected source is read when the user's work needs it."""

import sqlite3

from atlas.api.source_health import Health
from atlas.store import device_source_bootstraps, device_watches


def describe(database: sqlite3.Connection, device_id: str, connector: str) -> Health | None:
    selected = [
        w
        for w in device_watches.listed(database)
        if w.device_id == device_id and w.connector == connector and w.enabled
    ]
    if not selected:
        return None
    if any(
        not device_source_bootstraps.current(database, w.device_id, w.scope_key) for w in selected
    ):
        return Health(
            "needs_setup",
            "The Device folders, vault or connector scope changed. "
            "Select the monitored sources again.",
            None,
        )
    problems = [w.problem for w in selected if w.problem]
    observed = max(
        (w.last_observed_at for w in selected if w.last_observed_at is not None), default=None
    )
    if any("files.scope" in problem for problem in problems):
        return Health(
            "needs_setup",
            "Update Atlas on this Device to verify background file scope.",
            observed,
        )
    if problems:
        return Health("interrupted", "; ".join(problems)[:1000], observed)
    # Nothing on the Mac tells Atlas of a change any more (Atlas never checks an app on a timer):
    # what is selected is read when the user's work needs it.
    return Health(
        "none",
        "This doesn't tell Atlas of changes; Atlas reads it on this Device when your work needs"
        " it.",
        observed,
    )
