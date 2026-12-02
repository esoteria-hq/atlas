"""Refresh admitted event resources at execution, with durable retries and card-owned repair:
each source family is read again through the one fresh-read policy (`fresh_reads`), and what it
read is added as one fresh read (`event_messages.add_fresh_read`)."""

import json
import sqlite3
from collections.abc import Callable
from dataclasses import dataclass

from atlas import config
from atlas.api import (
    business_event_context,
    connection_context,
    custom_webhook_context,
    custom_webhook_events,
    device_bootstrap,
    device_event_context,
    event_choices,
    fresh_reads,
    google_event_context,
    graph_event_context,
    linear_event_context,
    mail_event_context,
    promise_context,
    slack_event_context,
    source_authority,
)
from atlas.api.fresh_reads import Fresh, Gone
from atlas.connections.reach import Using, reach_by_id
from atlas.devices.devices import Devices
from atlas.harness.agent import Agent
from atlas.store import (
    next_checks,
    observations,
    open_item_sources,
    open_items,
    promise_observations,
    review_sources,
    round_wake_ups,
    sessions,
    tasks,
)

_PROMISE_GONE = "the promise or meeting is no longer current"


def has_source(database: sqlite3.Connection, task: tasks.Task) -> bool:
    return bool(
        database.execute(
            "SELECT 1 FROM proactive_observations WHERE task_id=?", (task.id,)
        ).fetchone()
    )


async def prepare(
    agent: Agent, using: Using, task: tasks.Task, devices: Devices | None = None
) -> bool:
    """Refresh the observed source; once it is ready, name the outcomes the user paused or
    stopped on that same source, so the new evidence never restarts them."""
    prepared = await _refresh(agent, using, task, devices)
    if prepared:
        _name_paused_outcomes(using, task)
    return prepared


def _name_paused_outcomes(using: Using, task: tasks.Task) -> None:
    held = open_items.paused_sharing(
        using.database, open_item_sources.observed(using.database, task.id)
    )
    if not held:
        return
    sessions.add_message(
        using.database,
        task.session_id,
        sessions.Message(
            "user",
            "Open items on this same source that the user paused or stopped. Do not resume or "
            "act on them. Add new evidence. If it makes one relevant again (a new deadline, new "
            "money, a changed situation, a decision only the user can make), ask the user once "
            "whether to bring it back, saying why now. "
            + json.dumps(
                [
                    {
                        "id": item.id,
                        "goal_key": item.goal_key,
                        "text": item.text,
                        "monitoring": item.monitoring,
                        "inactive_reason": item.inactive_reason,
                        "revision": item.revision,
                    }
                    for item in held
                ],
                ensure_ascii=False,
            ),
            display_metadata=sessions.DisplayMetadata(from_atlas=True),
        ),
        now=using.clock().timestamp(),
    )


async def _refresh(agent: Agent, using: Using, task: tasks.Task, devices: Devices | None) -> bool:
    review_sources.snapshot(using.database, task.id)
    # The change that started the work; changes that joined a routine's run later are only listed.
    row = using.database.execute(
        "SELECT source,connection_id,resource,version,occurred_at,context_json,origin_kind "
        "FROM proactive_observations o WHERE task_id=? ORDER BY EXISTS(SELECT 1 FROM "
        "routine_runs r WHERE r.task_id=o.task_id AND r.occurrence='observation:'||o.id) DESC,"
        "received_at,id",
        (task.id,),
    ).fetchone()
    if row is None:
        return True
    observation = observations.Observation(
        row[0], row[1], row[2], row[3], row[4], json.loads(row[5]), row[6]
    )
    if not event_choices.current(using.database, task, using.clock().timestamp()):
        return False
    family = _family(observation.source)
    current = family.current(using.database, observation)
    if not config.proactivity_settings().enabled:
        tasks.finish(using.database, task, "ready", now=using.clock().timestamp())
        return False
    if not current:
        # A newer version of the item is its own work, or what admitted it no longer holds: this
        # one gave nothing up the user saw.
        why = (
            source_authority.refused(using.database, observation)
            if family.current is source_authority.admitted
            else round_wake_ups.no_longer_followed(using.database, observation)
            if observation.source == round_wake_ups.SOURCE
            else next_checks.no_longer_due(using.database, observation)
            if observation.source == next_checks.SOURCE
            else None
        )
        tasks.fence(
            using.database,
            task.id,
            why=why or "a newer version of the item is its own work",
            now=using.clock().timestamp(),
            reason=None,
        )
        return False
    if family.reader is None and family.check is None:
        return True
    if family.check is None:
        review_sources.snapshot(using.database, task.id, refresh=True)
    if observation.source in {"mail.changed", "connection.ready", "connection.discovery"}:
        reach, _authorize = source_authority.guarded(
            using,
            observation.connection_id,
            observations.admission_of(observation).account_grants,
            lambda: True,
            "The observed account, permission or Task ownership changed.",
            task=task,
        )
        if reach is None:
            tasks.fence(
                using.database,
                task.id,
                why="the connection or its permissions changed",
                now=using.clock().timestamp(),
            )
            return False
        using = reach.using
    if family.check is not None:
        return family.check(agent, using, task, observation)
    assert family.reader is not None
    return await fresh_reads.prepare(
        agent, using, task, observation, family.reader, current=family.current, devices=devices
    )


async def _promise(
    using: Using, _task: tasks.Task, observation: observations.Observation, _devices: Devices | None
) -> Fresh:
    context = await promise_context.refresh(using, observation)
    if context is None or not promise_context.allowed(using.database, observation):
        raise Gone(_PROMISE_GONE)
    return Fresh(context)


async def _connection(
    using: Using, task: tasks.Task, observation: observations.Observation, _devices: Devices | None
) -> Fresh:
    reach = reach_by_id(using, observation.connection_id)
    if reach is None:
        raise Gone("the connection was removed")
    if task.toolset == "first_discovery":
        from atlas.api.first_discovery import context as discovery_context

        context = await discovery_context(reach, task)
    else:
        context = await connection_context.read(reach)
    if context is None:
        raise Gone("the account can no longer be read")
    return Fresh(context)


type _Check = Callable[[sqlite3.Connection, observations.Observation], bool]


@dataclass(frozen=True)
class _Family:
    """How one kind of source is rechecked before execution (`current`, what admitted it) and then
    read again (`reader`, through the fresh-read policy). A signed webhook, whose evidence can't be
    read again, checks that evidence instead (`check`); a family with neither has nothing to
    reread."""

    reader: fresh_reads.Reader | None = None
    current: _Check = source_authority.admitted
    check: Callable[[Agent, Using, tasks.Task, observations.Observation], bool] | None = None


_CONNECTION = fresh_reads.Reader(
    _connection,
    changed="the connection or its permissions changed",
    unreadable="The connection cannot be read. Restore access before assessment continues: ",
    silent="The account did not answer in time.",
)
_DEVICE = _Family(
    fresh_reads.Reader(
        device_event_context.read,
        changed="the Mac's access to it changed",
        unreadable="Restore this selected Device source to continue: ",
        silent="The Device did not answer in time.",
        within=device_event_context.READ_WITHIN_S,
    ),
    device_event_context.current,
)
_PROMISE = _Family(
    fresh_reads.Reader(
        _promise,
        changed=_PROMISE_GONE,
        unreadable="Current promise evidence cannot be read. Resolve its access to continue: ",
        silent="The promise's sources did not answer in time.",
        bound=promise_context.allowed,
    ),
    promise_observations.is_current,
)
_BUSINESS = _Family(
    fresh_reads.Reader(
        business_event_context.read,
        changed=business_event_context.GONE,
        unreadable="Current business evidence cannot be read. Restore this access to continue: ",
        silent="The business source did not answer.",
    )
)
_UNREAD = _Family()

_BY_SOURCE: dict[str, _Family] = {
    **{source: _DEVICE for source in device_event_context.SOURCES.values()},
    "custom.webhook": _Family(
        current=custom_webhook_events.current, check=custom_webhook_context.prepare
    ),
    "device.ready": _Family(current=device_bootstrap.current),
    "atlas.meeting": _PROMISE,
    "atlas.commitment": _PROMISE,
    # A round's Wake-up reads what the round named itself; it needs only its item still followed.
    "atlas.round": _Family(current=round_wake_ups.followed),
    # A Next check's Wake-up reads its item's sources itself; it needs only that Next check still
    # standing on a followed item.
    "atlas.check": _Family(current=next_checks.current),
    "connection.ready": _Family(_CONNECTION),
    "connection.discovery": _Family(_CONNECTION),
    "slack.thread": _Family(
        fresh_reads.Reader(
            slack_event_context.read,
            changed=slack_event_context.CHANGED,
            unreadable=(
                "The conversation cannot be read. Restore its Slack access before continuing: "
            ),
            silent="Slack did not answer in time.",
            bound=slack_event_context.bound,
            health="slack",
        )
    ),
    "linear.issue": _Family(
        fresh_reads.Reader(
            linear_event_context.read,
            changed=linear_event_context.CHANGED,
            unreadable="The issue cannot be read. Resolve this access before Atlas continues: ",
            silent="Linear did not answer in time.",
            bound=linear_event_context.bound,
        )
    ),
    "declared.changed": _BUSINESS,
    "business.changed": _BUSINESS,
    "mail.changed": _Family(
        fresh_reads.Reader(
            mail_event_context.read,
            changed="the connection or its permissions changed",
            unreadable=(
                "The conversation cannot be read. Resolve this access before Atlas continues: "
            ),
            silent="The mail account did not answer in time.",
        )
    ),
}
_BY_PREFIX: dict[str, _Family] = {
    "graph": _Family(
        fresh_reads.Reader(
            graph_event_context.read,
            changed=graph_event_context.CHANGED,
            unreadable=(
                "Current Microsoft evidence cannot be read. Repair this access to continue: "
            ),
            silent="Graph did not answer.",
            bound=graph_event_context.bound,
        )
    ),
    "google": _Family(
        fresh_reads.Reader(
            google_event_context.read,
            changed=google_event_context.CHANGED,
            unreadable="Restore Google source access to continue this work: ",
            silent="Google did not answer in time.",
            bound=google_event_context.bound,
        )
    ),
}


def _family(source: str) -> _Family:
    return _BY_SOURCE.get(source) or _BY_PREFIX.get(source.split(".", 1)[0]) or _UNREAD


def uses_connected_account(observation: observations.Observation) -> bool:
    """Whether admission and execution use the connected-account fence for this source family;
    device, local-promise and signed-webhook families have their own identity fences."""
    return _family(observation.source).current is source_authority.admitted
