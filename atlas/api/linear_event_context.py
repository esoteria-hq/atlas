"""Read an ambient Linear issue again while its original protected event binding stays valid: the
Linear family's fresh-read adapter (`fresh_reads`), which only reads."""

import sqlite3
from typing import Any, cast

from atlas.api import linear_involvement, linear_read_versions, linear_startup, source_authority
from atlas.api.fresh_reads import Fresh, Gone
from atlas.connections.reach import Using
from atlas.devices.devices import Devices
from atlas.integrations.errors import ProviderError
from atlas.integrations.linear_events import Binding, load
from atlas.store import connections, observations, tasks

CHANGED = "the Linear connection, its permissions or the routine changed"


def binding(database: sqlite3.Connection, observation: observations.Observation) -> Binding | None:
    admission = observations.admission_of(observation)
    if admission.route == linear_startup.UNTOLD_ROUTE:
        account = connections.find_connection(database, observation.connection_id)
        return linear_startup.untold_binding(account) if account else None
    row = database.execute(
        "SELECT route,revision FROM linear_event_receipts WHERE id=? AND connection_id=?",
        (observation.version, observation.connection_id),
    ).fetchone()
    if row is None:
        return None
    current = load(row[0])
    if not current or not current.ambient or current.connection_id != observation.connection_id:
        return None
    return current if current.revision == row[1] else None


def bound(database: sqlite3.Connection, observation: observations.Observation) -> bool:
    return binding(database, observation) is not None


async def read(
    using: Using,
    task: tasks.Task,
    observation: observations.Observation,
    _devices: Devices | None,
) -> Fresh:
    """The issue as it is now. Its binding, grants and the task's ownership are checked again
    after the read, before its version is remembered; raises Gone once the issue left what the
    binding watches."""
    accepted = binding(using.database, observation)
    reach, authorize = source_authority.guarded(
        using,
        observation.connection_id,
        observations.admission_of(observation).account_grants,
        lambda: accepted is not None and binding(using.database, observation) == accepted,
        "The Linear source binding or Task ownership changed.",
        task=task,
    )
    if accepted is None or reach is None or not source_authority.permits(reach):
        raise Gone(CHANGED)
    current = await reach.linear().issue(reach, observation.resource)
    if accepted.member_id and not await linear_involvement.current(
        reach, observation.resource, accepted.member_id
    ):
        raise Gone("the user is no longer involved in the Linear issue")
    authorize()
    issue = cast(dict[str, Any], current.get("issue", {}))
    team = cast(dict[str, Any], issue.get("team") or {})
    project = cast(dict[str, Any], issue.get("project") or {})
    if issue.get("id") != observation.resource:
        raise ProviderError("not_found", "The changed issue no longer has its expected identity.")
    if (
        (accepted.team_id and team.get("id") != accepted.team_id)
        or (accepted.project_id and project.get("id") != accepted.project_id)
        or (accepted.issue_id and issue.get("id") != accepted.issue_id)
    ):
        raise Gone("the Linear issue left the team, project or issue being watched")
    linear_read_versions.remember(reach, observation, task, accepted, issue)
    return Fresh({"current_issue": current})
