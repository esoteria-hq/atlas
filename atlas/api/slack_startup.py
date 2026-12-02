"""One durable Slack history and thread pass per engine start, never a repeating check."""

import json
import logging
import secrets
import sqlite3
from dataclasses import asdict
from typing import Any

from atlas.api import slack_current, source_authority
from atlas.connections.reach import Reach
from atlas.integrations import slack, slack_events, slack_web
from atlas.integrations.errors import ProviderError
from atlas.integrations.json_shapes import json_list, json_object
from atlas.store import observations, passed_over, source_positions, source_wakes
from atlas.store.db import transaction
from atlas.store.lifecycles import TASKS

logger = logging.getLogger(__name__)

# What the startup pass's own changes say they came from.
TRANSPORT = "startup_catchup"
# Why a Slack event's change starts no Wake-up of its own (`covered`), for `atlas trace why`.
COVERED = "the startup catch-up's Wake-up already read this conversation after the message"


def key(route: str, channel: str) -> str:
    return "startup:slack:" + route + ":" + channel


async def collect(original: Reach) -> None:
    if original.connection.provider != "slack":
        return
    for route, bound in slack_events.for_connection(original.connection.id):
        for channel in bound.channel_ids:
            product = key(route, channel)
            position = source_positions.find(original.using.database, bound.connection_id, product)
            if position and position.next_at > original.now():
                continue

            def still(
                route: str = route, bound: slack_events.Binding = bound, channel: str = channel
            ) -> bool:
                current = slack_events.load(route)
                return bool(
                    current
                    and current.connection_id == bound.connection_id
                    and current.workspace_id == bound.workspace_id
                    and current.revision == bound.revision
                    and channel in current.channel_ids
                )

            reach, authorize = source_authority.guarded(
                original.using,
                bound.connection_id,
                observations.grants_of(original.connection),
                still,
                "The Slack startup coverage changed.",
            )
            if reach is None:
                # This conversation's coverage changed (the user left it, the binding moved on):
                # the others are still read.
                logger.info("Slack catch-up passed over %s: its coverage changed", channel)
                continue
            try:
                await _page(reach, route, bound, channel, product, position)
                authorize()
            except ProviderError as error:
                source_positions.problem(
                    original.using.database,
                    bound.connection_id,
                    product,
                    str(error),
                    original.now(),
                )


async def _page(
    reach: Reach,
    route: str,
    bound: slack_events.Binding,
    channel: str,
    product: str,
    position: source_positions.Position | None,
) -> None:
    database, now = reach.using.database, reach.now()
    generation = source_wakes.read(database, bound.connection_id, product)
    state: dict[str, Any] = (
        json.loads(position.cursor)
        if position and position.cursor
        else {
            "history": "",
            "threads": [],
            "scan": secrets.token_hex(16),
            "generation": generation,
        }
    )
    state.setdefault("notified", [])
    baseline = position is None or position.marker is None
    _first_read(reach, bound, channel, baseline=baseline)
    root = state["threads"][0] if state["threads"] else None
    method = "conversations.replies" if root else "conversations.history"
    paging = {"cursor": state.get("reply_cursor", "") if root else state["history"]}
    answer = await reach.call(
        lambda token: slack.call(
            reach.http,
            token,
            method,
            channel=channel,
            limit="15",
            **({"ts": root} if root else {}),
            **paging,
        )
    )
    current = slack_events.load(route)
    if (
        not source_authority.permits(reach)
        or current is None
        or (current.connection_id, current.workspace_id, current.revision, current.secret)
        != (bound.connection_id, bound.workspace_id, bound.revision, bound.secret)
        or channel not in current.channel_ids
    ):
        return
    metadata = json_object(answer.get("response_metadata"))
    following = str(metadata.get("next_cursor") or "")
    if answer.get("has_more") and not following:
        raise ProviderError(
            "failed", "Slack omitted its startup continuation; the pass will retry."
        )
    items = [json_object(item) for item in json_list(answer.get("messages"))]
    with transaction(database):
        _retain(reach, route, bound, channel, product, state, items, baseline, root)
        if root:
            if following:
                state["reply_cursor"] = following
            else:
                state["threads"].pop(0)
                state.pop("reply_cursor", None)
        else:
            state["history"] = following or None
        complete = state["history"] is None and not state["threads"]
        if complete and not baseline:
            missing: dict[str, list[str]] = {}
            for previous_key, marker in database.execute(
                "SELECT product,marker FROM source_positions WHERE connection_id=? "
                "AND substr(product,1,?)=?",
                (bound.connection_id, len(product + ":item:"), product + ":item:"),
            ).fetchall():
                held = json.loads(marker)
                if held["scan"] != state["scan"]:
                    missing.setdefault(held["root"], []).append(held["digest"])
                    source_positions.forget(database, bound.connection_id, previous_key)
            for thread, digests in missing.items():
                if thread in state["notified"]:
                    continue
                _receive(
                    reach,
                    route,
                    bound,
                    channel,
                    thread,
                    state["scan"]
                    + ":missing:"
                    + slack_current.fingerprint({"items": sorted(digests)}),
                    deleted=True,
                )
        source_positions.save(
            database,
            bound.connection_id,
            product,
            "ready" if complete else (position.marker if position else None),
            None if complete else json.dumps(state),
            now,
            again_at=source_positions.UNTIL_WOKEN if complete else now,
        )
        if complete:
            source_wakes.finish(database, bound.connection_id, product, state["generation"], now)


def _retain(
    reach: Reach,
    route: str,
    bound: slack_events.Binding,
    channel: str,
    product: str,
    state: dict[str, Any],
    items: list[dict[str, Any]],
    baseline: bool,
    root: str | None,
) -> None:
    database, now = reach.using.database, reach.now()
    for item in items:
        if not item.get("ts"):
            continue
        thread = str(item.get("thread_ts") or item["ts"])
        item_key = product + ":item:" + thread + ":" + str(item["ts"])
        digest = slack_current.fingerprint(asdict(slack_web.message(item)))
        previous = source_positions.find(database, bound.connection_id, item_key)
        held: dict[str, Any] = json.loads(previous.marker) if previous and previous.marker else {}
        if not baseline and held.get("digest") != digest and thread not in state["notified"]:
            _receive(
                reach,
                route,
                bound,
                channel,
                thread,
                state["scan"] + ":state:" + digest,
                message_ts=str(item["ts"]),
            )
            state["notified"].append(thread)
        source_positions.save(
            database,
            bound.connection_id,
            item_key,
            json.dumps({"digest": digest, "scan": state["scan"], "root": thread}),
            None,
            now,
            again_at=source_positions.UNTIL_WOKEN,
        )
        if not root and item.get("reply_count") and thread not in state["threads"]:
            state["threads"].append(thread)


def _receive(
    reach: Reach,
    route: str,
    bound: slack_events.Binding,
    channel: str,
    root: str,
    version: str,
    *,
    deleted: bool = False,
    message_ts: str | None = None,
) -> None:
    observations.receive(
        reach.using.database,
        observations.Observation(
            "slack.thread",
            bound.connection_id,
            channel + ":" + root,
            "startup:" + version,
            reach.now(),
            {
                "account_grants": observations.grants_of(reach.connection),
                "route": route,
                "binding_revision": bound.revision,
                "channel_id": channel,
                "thread_ts": root,
                "message_ts": message_ts,
                "subtype": "message_deleted" if deleted else None,
                "complete_history": False,
                "transport": TRANSPORT,
            },
        ),
        reach.now(),
    )


def covered(database: sqlite3.Connection, observation: observations.Observation) -> bool:
    """Whether a Slack event's change already had its look: a change the startup pass (any pass)
    kept for the same conversation started a Wake-up after the event happened (`event_ts`), and
    that Wake-up read the conversation and didn't fail or stop. Slack retries a delivery that
    failed during a restart; the retry is still kept (its words, author and time, for routine
    filters, `observations.replied_since` and `atlas trace why`) but starts no second Wake-up. A
    pass's change closed before any look (the Decision model leaving it asleep, a fence) or a look
    that failed covers nothing, so the event wakes Atlas as any other."""
    happened = observation.context.get("event_ts")
    if observation.source != "slack.thread" or not isinstance(happened, str):
        return False
    try:
        moment = float(happened)
    except ValueError:
        return False
    return (
        database.execute(
            "SELECT 1 FROM proactive_observations o JOIN tasks t ON t.id=o.task_id "
            "WHERE o.source='slack.thread' AND o.connection_id=? AND o.resource=? "
            "AND json_extract(o.context_json,'$.transport')=? AND t.created_at>=? "
            f"AND t.status IN {TASKS.sql('waiting_or_completed')} LIMIT 1",
            (observation.connection_id, observation.resource, TRANSPORT, moment),
        ).fetchone()
        is not None
    )


def remember(
    reach: Reach, route: str, channel: str, messages: list[slack_web.SlackMessage]
) -> None:
    """Retain exact fingerprints only for messages the live source read actually returned."""
    database, account, now = reach.using.database, reach.connection.id, reach.now()
    for message in messages:
        root = message.thread_ts or message.ts
        product = key(route, channel) + ":item:" + root + ":" + message.ts
        previous = source_positions.find(database, account, product)
        held: dict[str, Any] = json.loads(previous.marker) if previous and previous.marker else {}
        source_positions.save(
            database,
            account,
            product,
            json.dumps(
                {
                    "digest": slack_current.fingerprint(asdict(message)),
                    "scan": held.get("scan", "live"),
                    "root": root,
                }
            ),
            None,
            now,
            again_at=source_positions.UNTIL_WOKEN,
        )


def _first_read(reach: Reach, bound: slack_events.Binding, channel: str, *, baseline: bool) -> None:
    """The conversation's first read (`baseline`) takes what is there as already known: said
    once."""
    if not baseline:
        return
    passed_over.first_read(
        reach.using.database,
        bound.connection_id,
        reach.connection.provider,
        "slack",
        channel,
        now=reach.now(),
    )
