"""Bounded completed-task evidence scoped to the routine's creation chat."""

import json

from atlas.api.artifacts import text_preview
from atlas.api.contracts.artifacts import ArtifactParams
from atlas.api.contracts.events import JsonValue
from atlas.api.contracts.routines import (
    RoutineSourceCandidate,
    RoutineSourceEvidence,
    RoutineSourceFile,
    RoutineSourceParams,
    RoutineSourceResult,
    RoutineSourceStep,
)
from atlas.api.routines import Connection
from atlas.api.rpc_errors import RpcError
from atlas.store import published_files, sessions, task_directions, tasks


def eligible(connection: Connection, session_id: str, task_id: str) -> tasks.Task:
    """Require a retained, completed root task in this chat; never disclose other-chat tasks."""
    task = tasks.find(connection.database, task_id)
    if (
        task is None
        or task.session_id != session_id
        or task.trigger != "chat"
        or task.parent_id is not None
        or task.status != "completed"
        or task.superseded
        or sessions.find_session(connection.database, session_id) is None
    ):
        raise ValueError("Choose a retained completed task from this chat.")
    return task


def candidate(task: tasks.Task) -> RoutineSourceCandidate:
    return RoutineSourceCandidate(
        task_id=task.id, instruction=task.instruction[:1000], completed_at=task.updated_at
    )


async def read(
    connection: Connection, session_id: str, params: RoutineSourceParams
) -> RoutineSourceResult:
    """Several eligible tasks require explicit selection; bound file previews and result text."""
    selected = (
        eligible(connection, session_id, params.source_task_id) if params.source_task_id else None
    )
    candidates: list[RoutineSourceCandidate] = []
    for task in reversed(tasks.list_tasks(connection.database, session_id)):
        try:
            candidates.append(candidate(eligible(connection, session_id, task.id)))
        except ValueError:
            continue
        if len(candidates) == 20:
            break
    if selected is None and len(candidates) == 1:
        selected = eligible(connection, session_id, candidates[0].task_id)
    if selected is None:
        return RoutineSourceResult(candidates=candidates, requires_selection=len(candidates) > 1)
    return RoutineSourceResult(
        candidates=candidates, conversion_evidence=await evidence(connection, selected)
    )


async def evidence(connection: Connection, task: tasks.Task) -> RoutineSourceEvidence:
    """Read bounded task/family evidence without granting file access or replaying steps."""
    family = {
        row[0]
        for row in connection.database.execute(
            "WITH RECURSIVE family(id) AS (SELECT ? UNION ALL SELECT t.id FROM tasks t "
            "JOIN family f ON t.parent_id=f.id) SELECT id FROM family",
            (task.id,),
        )
    }
    files = [f for f in published_files.list_files(connection.database) if f.task_id in family]
    previews: list[RoutineSourceFile] = []
    for file in files[:4]:
        item = RoutineSourceFile(id=file.id, name=file.name)
        if file.size > 8_000_000:
            item.problem = "Too large for a conversion preview."
        else:
            try:
                result = await text_preview(connection, ArtifactParams(id=file.id))
                item.content = result.content[:4000]
                item.truncated = result.truncated or len(result.content) > 4000
            except RpcError as error:
                item.problem = str(error)
        previews.append(item)
    instructions = task_directions.rep_instructions(connection.database, task)
    steps = recorded_steps(connection, task.id)
    return RoutineSourceEvidence(
        source=candidate(task),
        rep_instructions=[i[:2000] for i in instructions[:4]],
        result=task.result[:12000],
        tools=steps[:32],
        files=previews,
        truncated=len(task.instruction) > 1000
        or any(p.truncated for p in previews)
        or len(task.result) > 12000
        or len(files) > 4
        or len(steps) > 32
        or len(instructions) > 4
        or any(len(i) > 2000 for i in instructions),
    )


def recorded_steps(connection: Connection, task_id: str) -> list[RoutineSourceStep]:
    """Bound successful/failed family steps to source hints; never copy raw arguments or outputs."""
    rows = connection.database.execute(
        "WITH RECURSIVE family(id) AS (SELECT ? UNION ALL SELECT t.id FROM tasks t "
        "JOIN family f ON t.parent_id=f.id) "
        "SELECT name,arguments,output FROM task_steps WHERE task_id IN (SELECT id FROM family) "
        "AND status='completed' ORDER BY rowid LIMIT 33",
        (task_id,),
    )
    steps: list[RoutineSourceStep] = []
    for name, arguments, output in rows:
        args = recorded_object(arguments)
        result = recorded_object(output)
        choices = {
            key: str(result.get(key, args.get(key)))[:200]
            for key in ("account", "connection_id", "workspace", "provider", "project_id")
            if isinstance(result.get(key, args.get(key)), str)
        }
        steps.append(
            RoutineSourceStep(
                name=name,
                succeeded=not bool(result.get("error")),
                source_choices=choices,
                summary=str(result.get("message", result.get("error", "")))[:200],
            )
        )
    return steps


def recorded_object(raw: str | None) -> dict[str, JsonValue]:
    """Failed calls may retain malformed arguments; they still belong to completed work."""
    try:
        value: JsonValue = json.loads(raw or "{}")
    except ValueError:
        return {}
    return value if isinstance(value, dict) else {}
