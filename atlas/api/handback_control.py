"""`HandbackObservation` control: releases an out-of-scope observation from a warm Open-item
worker back to fresh ambient triage (Jev -> fresh cold wake-up if warranted)."""

from __future__ import annotations

import json
import sqlite3
import uuid
from dataclasses import dataclass
from typing import cast

from atlas.harness.agent import Agent
from atlas.proactive import warm_workers
from atlas.store import execution_cards, observations, tasks
from atlas.store.db import transaction
from atlas.tools.registry import JsonObject, ToolContext, tool_error
from atlas.tools.untrusted import carries_a_secret


@dataclass(frozen=True)
class _HandbackInput:
    reason: str
    topic: str
    also_relevant: bool


def _validate_args(args: JsonObject) -> _HandbackInput | str:
    reason = str(args.get("reason") or "").strip()
    topic = str(args.get("new_topic_summary") or "").strip()
    also_relevant = bool(args.get("also_relevant_to_current_item", False))
    if not reason or len(reason) > 500:
        return "Provide a concise reason (1-500 characters) for handing back."
    if not topic or len(topic) > 500:
        return "Provide a concise new_topic_summary (1-500 characters)."
    if carries_a_secret(reason) or carries_a_secret(topic):
        return "Keep credentials out of handback details."
    return _HandbackInput(reason, topic, also_relevant)


def _source_observation(database: sqlite3.Connection, root_id: str) -> tuple[object, ...] | None:
    return database.execute(
        "SELECT id, source, connection_id, resource, version, occurred_at, context_json, "
        "origin_kind FROM proactive_observations WHERE task_id = ? "
        "ORDER BY received_at DESC, rowid DESC LIMIT 1",
        (root_id,),
    ).fetchone()


def _record_handback(
    database: sqlite3.Connection,
    root: tasks.Task,
    row: tuple[object, ...],
    given: _HandbackInput,
    now: float,
) -> tuple[str, str | None]:
    orig_id = str(row[0])
    orig_context = cast(dict[str, object], json.loads(str(row[6])))
    own_card = execution_cards.owning_card(database, root.id, discussions=False)
    card = execution_cards.find(database, own_card) if own_card else None
    from_item_id = card.open_item_id if card else None
    handed_context: dict[str, object] = {
        **orig_context,
        "handed_back_from_item": from_item_id or "__unscoped__",
        "handed_back_from_session": root.session_id,
        "handback_reason": given.reason,
        "handback_topic": given.topic,
    }
    handed_obs = observations.Observation(
        source=cast(observations.ObservationSource, str(row[1])),
        connection_id=str(row[2]),
        resource=str(row[3]),
        version=f"{row[4]}:handback:{root.id[:8]}",
        occurred_at=float(cast(float, row[5])),
        context=handed_context,
        origin=cast(observations.Observation, observations.find(database, orig_id)).origin,
    )
    with transaction(database):
        receipt = observations.receive(database, handed_obs, now)
        database.execute(
            "INSERT INTO observation_handbacks"
            "(id, observation_id, from_task_id, from_item_id, from_session_id, "
            "to_observation_id, reason, topic_summary, also_relevant, created_at) "
            "VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)",
            (
                uuid.uuid4().hex,
                orig_id,
                root.id,
                from_item_id,
                root.session_id,
                receipt.id,
                given.reason,
                given.topic,
                int(given.also_relevant),
                now,
            ),
        )
        if not given.also_relevant and own_card is not None:
            execution_cards.keep_quiet(database, own_card)
    return receipt.id, from_item_id


def handback(agent: Agent, args: JsonObject, context: ToolContext) -> str:
    """Release the current task's triggering observation back to ambient triage with a reason."""
    del agent
    database, task, now = context.database, context.run_state.task, context.clock().timestamp()
    if task is None or not tasks.owned(database, task, now=now) or not warm_workers.enabled():
        return tool_error("HandbackObservation requires an active warm Open-item worker task.")
    given = _validate_args(args)
    if isinstance(given, str):
        return tool_error(given)
    root = tasks.root(database, task)
    row = _source_observation(database, root.id)
    if row is None:
        return tool_error("This task has no source observation to hand back.")
    orig_id = str(row[0])
    existing = database.execute(
        "SELECT to_observation_id FROM observation_handbacks "
        "WHERE from_task_id = ? AND observation_id = ? LIMIT 1",
        (root.id, orig_id),
    ).fetchone()
    if existing is not None:
        return json.dumps(
            {
                "handed_back": True,
                "already": True,
                "to_observation_id": str(existing[0] or ""),
                "message": "This observation was already handed back to fresh ambient triage.",
            },
            ensure_ascii=False,
        )
    if cast(dict[str, object], json.loads(str(row[6]))).get("handed_back_from_item"):
        return tool_error("This observation was already handed back once; triage it directly here.")
    to_obs_id, from_item_id = _record_handback(database, root, row, given, now)
    return json.dumps(
        {
            "handed_back": True,
            "to_observation_id": to_obs_id,
            "from_item_id": from_item_id,
            "message": (
                "Observation handed back to fresh ambient triage (Jev will evaluate whether the "
                "separate topic warrants a fresh wake-up). If nothing in this message updates "
                "your current Open item, finish quietly without a card."
            ),
        },
        ensure_ascii=False,
    )
