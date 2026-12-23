"""Live account and grant fences shared by observation collection, admission and execution."""

import sqlite3
from collections.abc import Callable
from dataclasses import replace
from typing import Literal

from atlas import config
from atlas.authority import AuthorityChanged
from atlas.connections.reach import Reach, Using, reach_by_id
from atlas.store import connections, observations, tasks

type Refusal = Literal[
    "the connection was removed",
    "the connection needs reconnecting",
    "proactivity is off",
    "the app is switched off",
    "the connection's permissions changed",
]


def current(
    database: sqlite3.Connection,
    connection_id: str,
    grants: object,
    *,
    proactivity_required: bool = True,
) -> bool:
    """Recheck enabled current identity after every awaited source read; no cached authority."""
    return (
        why_not(database, connection_id, grants, proactivity_required=proactivity_required) is None
    )


def why_not(
    database: sqlite3.Connection,
    connection_id: str,
    grants: object,
    *,
    proactivity_required: bool = True,
) -> Refusal | None:
    """What stops the account's work now, in an Admin's words; None when nothing does."""
    account = connections.find_connection(database, connection_id)
    if account is None:
        return "the connection was removed"
    if account.state != "connected":
        return "the connection needs reconnecting"
    if proactivity_required and not config.proactivity_settings().enabled:
        return "proactivity is off"
    if not config.finance_switched_on(account.provider):
        return "the app is switched off"
    if grants not in (None, observations.grants_of(account)):
        return "the connection's permissions changed"
    return None


def waits_for(refused: Refusal) -> str | None:
    """What a change that hasn't started work waits for while its account is `refused`, in an
    Admin's words; None when nothing brings the account back as it was, so the change is dropped."""
    match refused:
        case "the connection needs reconnecting":
            return "the connection needs reconnecting; waiting until it is"
        case "proactivity is off" | "the app is switched off":
            return refused
        case "the connection was removed" | "the connection's permissions changed":
            return None


def admitted(database: sqlite3.Connection, observation: observations.Observation) -> bool:
    """`current` for the account and grants the observation was admitted under."""
    return refused(database, observation) is None


def refused(database: sqlite3.Connection, observation: observations.Observation) -> Refusal | None:
    """`why_not` for the account and grants the observation was admitted under."""
    return why_not(
        database, observation.connection_id, observations.admission_of(observation).account_grants
    )


def permits(reach: Reach) -> bool:
    return current(
        reach.using.database, reach.connection.id, observations.grants_of(reach.connection)
    )


def guarded(
    using: Using,
    connection_id: str,
    grants: object,
    still: Callable[[], bool],
    changed: str,
    *,
    task: tasks.Task | None = None,
    proactivity_required: bool = True,
) -> tuple[Reach | None, Callable[[], None]]:
    """The connection reached so every provider request first runs `using`'s own check, then
    `still`, `current` for `grants` and (given a Task) its ownership, raising
    AuthorityChanged(changed) on the first that fails; and that same check, for the caller to
    run again after each awaited read. The Reach is None when the connection is gone.
    Accepted explicit workflows set proactivity_required=False: their authority does not depend
    on the ambient proactivity switch."""

    def authorize() -> None:
        if using.before_request:
            using.before_request()
        if not (
            still()
            and current(
                using.database, connection_id, grants, proactivity_required=proactivity_required
            )
            and (task is None or tasks.owned(using.database, task, now=using.clock().timestamp()))
        ):
            raise AuthorityChanged(changed)

    return reach_by_id(replace(using, before_request=authorize), connection_id), authorize
