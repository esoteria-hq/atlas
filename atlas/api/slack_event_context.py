"""Read Slack's visible conversation again while its original signed binding stays current: the
Slack family's fresh-read adapter (`fresh_reads`), which only reads."""

import sqlite3
from typing import Any, cast

from atlas.api import slack_current, slack_startup, source_authority
from atlas.api.fresh_reads import Fresh, Gone
from atlas.connections.reach import Using
from atlas.devices.devices import Devices
from atlas.integrations.slack_events import Binding, load
from atlas.integrations.slack_web import SlackMessage
from atlas.store import connections, observations, source_echoes, source_positions, tasks
from atlas.store.db import transaction

CHANGED = "the Slack connection, its permissions or the routine changed"


def binding(database: sqlite3.Connection, observation: observations.Observation) -> Binding | None:
    admission = observations.admission_of(observation)
    if admission.route == slack_startup.UNTOLD_ROUTE:
        return _untold_binding(database, observation, admission.binding_revision)
    bound = load(admission.route) if admission.route is not None else None
    if (
        bound
        and bound.connection_id == observation.connection_id
        and bound.revision == admission.binding_revision
        and observation.resource.split(":", 1)[0] in bound.channel_ids
    ):
        return bound
    return None


def _untold_binding(
    database: sqlite3.Connection,
    observation: observations.Observation,
    binding_revision: int | str | None,
) -> Binding | None:
    if type(binding_revision) is not int or binding_revision != 1:
        return None
    channel_id = observation.resource.split(":", 1)[0]
    if not channel_id:
        return None
    account = connections.find_connection(database, observation.connection_id)
    if (
        account is None
        or account.provider != "slack"
        or account.state != "connected"
        or account.workspace is None
    ):
        return None
    return Binding(
        connection_id=account.id,
        workspace_id=account.workspace.id,
        channel_ids=(channel_id,),
        revision=1,
        secret="",
        user_id=account.member_id,
    )


def bound(database: sqlite3.Connection, observation: observations.Observation) -> bool:
    return binding(database, observation) is not None


async def read(
    using: Using,
    task: tasks.Task,
    observation: observations.Observation,
    _devices: Devices | None,
) -> Fresh:
    """The conversation as the user sees it now, which positions it proves read; raises Gone once
    the binding or the user's place in the conversation changed."""
    accepted = binding(using.database, observation)
    reach, authorize = source_authority.guarded(
        using,
        observation.connection_id,
        observations.admission_of(observation).account_grants,
        lambda: (
            accepted is not None and _same_access(binding(using.database, observation), accepted)
        ),
        "The source permission or task ownership changed.",
        task=task,
    )
    if accepted is None or reach is None:
        raise Gone(CHANGED)
    channel, root = observation.resource.split(":", 1)
    if (
        channel not in accepted.channel_ids
        or reach.connection.workspace is None
        or reach.connection.workspace.id != accepted.workspace_id
    ):
        raise Gone("the Slack conversation is no longer one the user is in")
    authorize()
    read_messages: list[SlackMessage] = []
    context = await slack_current.snapshot(
        reach,
        channel,
        root,
        deleted=observation.context.get("subtype") == "message_deleted",
        on_message=read_messages.append,
    )
    authorize()
    with transaction(using.database):
        route = str(observations.admission_of(observation).route)
        if route != slack_startup.UNTOLD_ROUTE:
            slack_startup.remember(reach, route, channel, read_messages)
        source_positions.save(
            using.database,
            observation.connection_id,
            slack_current.product(route, observation.resource),
            slack_current.fingerprint(context),
            None,
            using.clock().timestamp(),
            again_at=source_positions.UNTIL_WOKEN,
        )
        source_positions.save(
            using.database,
            observation.connection_id,
            "slack",
            None,
            None,
            using.clock().timestamp(),
            again_at=source_positions.UNTIL_WOKEN,
        )
    conversation = cast(dict[str, Any], context.get("current_conversation") or {})
    context["known_atlas_send_timestamps"] = source_echoes.slack(
        using.database,
        observation.connection_id,
        channel,
        [message["ts"] for message in conversation.get("messages", [])],
    )
    return Fresh(context)


def _same_access(current: Binding | None, accepted: Binding) -> bool:
    return current is not None and (
        current.connection_id,
        current.workspace_id,
        current.revision,
        current.secret,
    ) == (accepted.connection_id, accepted.workspace_id, accepted.revision, accepted.secret)
