"""The quantum's closing call: which it is, and its bounded, fenced retries."""

import asyncio
import sqlite3
from collections.abc import AsyncGenerator
from contextlib import aclosing
from typing import TYPE_CHECKING

from atlas.config import execution_policy
from atlas.harness import proactive_research, task_endings
from atlas.harness.budget import Closing
from atlas.harness.control import CallCancelled
from atlas.harness.openai_transport import ModelError, ModelRequest, StreamPart
from atlas.store import checkpoints, tasks
from atlas.store.db import transaction

if TYPE_CHECKING:
    from atlas.harness.loop import RunContext


def closing_kind(database: sqlite3.Connection, task: tasks.Task | None) -> Closing:
    """A Check-in once a top-level task has made `check_in_calls` main model calls since the
    user's latest direction; a Subagent's report once it has made `subagent_calls` since its
    parent's; otherwise a private checkpoint."""
    current = tasks.find(database, task.id) if task else None
    if current is None:
        return "checkpoint"
    policy = execution_policy()
    if current.parent_id:
        if proactive_research.is_proactive_researcher(current):
            return "limit"
        return "limit" if current.calls_since_direction >= policy.subagent_calls else "checkpoint"
    return "check-in" if current.calls_since_direction >= policy.check_in_calls else "checkpoint"


async def stream(run: "RunContext", request: ModelRequest) -> AsyncGenerator[StreamPart]:
    task = run.tool_context.run_state.task
    if task is None:
        async with aclosing(run.control.model_call(run.transport.stream(request))) as parts:
            async for part in parts:
                yield part
        return
    revision = checkpoints.revision(run.connection, task)
    generation = checkpoints.latest(run.connection, task.id)[0] + 1
    row = run.connection.execute(
        "SELECT attempts FROM task_checkpoint_attempts "
        "WHERE task_id=? AND generation=? AND revision=?",
        (task.id, generation, revision),
    ).fetchone()
    attempts = row[0] if row else 0
    policy = execution_policy()
    while attempts < policy.compression_attempts:
        if task_endings.lost(run.connection, task, run.control, now=run.now()):
            raise CallCancelled
        attempts += 1
        with transaction(run.connection):
            run.connection.execute(
                "INSERT INTO task_checkpoint_attempts VALUES (?,?,?,?) "
                "ON CONFLICT(task_id,generation,revision) "
                "DO UPDATE SET attempts=excluded.attempts",
                (task.id, generation, revision, attempts),
            )
        try:
            async with aclosing(run.control.model_call(run.transport.stream(request))) as parts:
                async for part in parts:
                    yield part
            return
        except ModelError as error:
            most = error.most_tries(policy.compression_attempts, side=True)
            if not error.retryable or attempts >= most:
                raise
            await asyncio.sleep(policy.compression_retry_seconds * 2 ** (attempts - 1))  # noqa: TID251 - a retry's backoff after a failure
    raise ModelError(
        "Checkpoint retry budget exhausted; saved work is retained. Explicitly Continue to retry."
    )
