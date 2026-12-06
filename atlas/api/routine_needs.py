"""Whether the apps a routine's runs must reach are connected, decided by code rather than by the
reader's judgment (.scratch/verification-2026-11-03/issues/10-routine-source-check-flaky.md): the
reader names what the work needs (`routine_reading` `needs`), and a routine that needs an app
with no connection can't be saved until the user connects it."""

import sqlite3
from typing import cast

from atlas.harness import routine_reading
from atlas.store.connections import PROVIDER_NAMES, list_connections
from atlas.store.routine_suggestions import CRMS

# What a need names besides one app by its id, and the apps any one of which serves it: the
# reader's mail and calendar, and a routine template's CRM.
ANY_APP_OF = {**routine_reading.ANY_APP_OF, "crm": tuple(sorted(CRMS))}


def apps_serving(need: str) -> tuple[str, ...]:
    """The apps any one of which, connected, serves `need`."""
    return ANY_APP_OF.get(need, (need,))


def not_connected(database: sqlite3.Connection, needs: object) -> str | None:
    """What the user must connect before the routine can be saved, in their words; None when
    every app it needs has a connection."""
    if not isinstance(needs, list):
        return None
    have = {each.provider for each in list_connections(database)}
    missing: list[str] = []
    for need in cast(list[object], needs):
        if not isinstance(need, str):
            continue
        if need in ANY_APP_OF:
            if not have.intersection(ANY_APP_OF[need]):
                names = " or ".join(PROVIDER_NAMES[app] for app in ANY_APP_OF[need])
                missing.append(f"No {need} account is connected to Atlas yet (connect {names})")
        elif need in PROVIDER_NAMES and need not in have:
            missing.append(f"{PROVIDER_NAMES[need]} isn't connected to Atlas yet")
    if not missing:
        return None
    return "; ".join(missing) + ". Connect it on Connectors, then save this routine."
