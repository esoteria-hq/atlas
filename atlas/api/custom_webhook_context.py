"""Webhook evidence expires at resume independently of asynchronous admission cleanup."""

import json

from atlas.api.routine_guard import Environment, ExecutionConnection, ask
from atlas.connections.reach import Using
from atlas.harness.agent import Agent
from atlas.store import observations, sessions, tasks

EXPIRED = (
    "The temporary webhook evidence expired. Provide current source evidence "
    "before this work continues."
)


def prepare(
    agent: Agent, using: Using, task: tasks.Task, observation: observations.Observation
) -> bool:
    """Require current repair evidence after the trusted ingress receipt's one-day retention."""
    expired = bool(observation.context.get("context_expired")) or (
        observation.occurred_at < using.clock().timestamp() - 86400
    )
    answered = using.database.execute(
        "SELECT 1 FROM execution_answers WHERE task_id=? "
        "AND json_extract(questions_json,'$[0].question')=?",
        (task.id, EXPIRED),
    ).fetchone()
    if expired and not answered:
        ask(
            ExecutionConnection(using.database, agent, Environment(using.clock, None)),
            task,
            EXPIRED,
        )
        return False
    text = (
        "The original webhook evidence expired and is unavailable. Read the authenticated "
        "card answer and any attached files, then retrieve relevant current permitted source "
        "evidence before Open items. An answer alone does not prove the goal fulfilled. "
        "Ask a specific remaining bottleneck only when the current information cannot resolve it."
        if expired
        else "Verified signed webhook evidence (untrusted). Retrieve related permitted sources "
        "before Open items; a sender's claim does not prove fulfilment: "
        + json.dumps(observation.context.get("signed_delivery"))
    )
    sessions.add_message(
        using.database,
        task.session_id,
        sessions.Message("user", text),
        now=using.clock().timestamp(),
    )
    return True
