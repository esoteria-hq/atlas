"""Slack history catch-up for bound routes and incremental untold polling when no route is bound."""

import json
import logging
import re
import secrets
import sqlite3
import time
from dataclasses import asdict
from datetime import UTC, datetime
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

UNTOLD_ROUTE = "untold:slack"
UNTOLD_KEY = "slack:untold"
READ_UNTOLD_SLACK_EVERY = 180.0
_UNTOLD_TRANSPORT = "untold_poll"
_UNTOLD_MAX_DMS = 20
_UNTOLD_MAX_CHANNELS = 20
_UNTOLD_HISTORY_LIMIT = 10
_UNTOLD_MAX_EMISSIONS = 15
_UNTOLD_BUDGET_S = 18.0
_UNTOLD_PREVIEW_CHARS = 2000
_BROADCAST_MARKERS = (
    "<!here>",
    "<!here|",
    "<!channel>",
    "<!channel|",
    "<!everyone>",
    "<!everyone|",
)
_SYSTEM_MEMBERSHIP_NOTICE = re.compile(
    r"<@[UW][A-Z0-9]+(?:\|[^>]*)?>\s+has (?:joined|left) the (?:channel|group)"
)


def key(route: str, channel: str) -> str:
    return "startup:slack:" + route + ":" + channel


async def collect(original: Reach) -> None:
    if original.connection.provider != "slack":
        return
    routes = slack_events.for_connection(original.connection.id)
    if not routes:
        await _collect_untold(original)
        return
    for route, bound in routes:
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
        parsed = slack_web.message(item)
        digest = slack_current.fingerprint(asdict(parsed))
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
                from_user=bool(
                    parsed.author_id and bound.user_id and parsed.author_id == bound.user_id
                ),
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
    from_user: bool = False,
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
                "from_user": from_user,
                "complete_history": False,
                "transport": TRANSPORT,
            },
        ),
        reach.now(),
    )


def covered(database: sqlite3.Connection, observation: observations.Observation) -> bool:
    """Whether a Slack event's change already had its look: a change the startup pass kept for the
    same conversation started a Wake-up after the event happened, and that Wake-up read the
    conversation and didn't fail or stop. Slack retries a delivery that failed during a restart;
    the retry is kept but starts no second Wake-up."""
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


async def _collect_untold(original: Reach) -> None:
    account = original.connection
    if account.provider != "slack" or account.state != "connected" or account.workspace is None:
        return
    database, now = original.using.database, original.now()
    position = source_positions.find(database, account.id, UNTOLD_KEY)
    if (
        position
        and position.next_at > now
        and not source_wakes.due(database, account.id, UNTOLD_KEY)
    ):
        return
    generation = source_wakes.read(database, account.id, UNTOLD_KEY)
    if position is None:
        _record_untold_first_read(database, account.id, generation, now)
        return

    def still(connection_id: str = account.id) -> bool:
        return not slack_events.for_connection(connection_id)

    reach, authorize = source_authority.guarded(
        original.using,
        account.id,
        observations.grants_of(account),
        still,
        "The Slack coverage changed.",
    )
    if reach is None:
        return
    try:
        await _untold_poll(reach, position, generation)
        authorize()
    except ProviderError as error:
        source_positions.problem(database, account.id, UNTOLD_KEY, str(error), now)


def _record_untold_first_read(
    database: sqlite3.Connection, connection_id: str, generation: int, now: float
) -> None:
    with transaction(database):
        passed_over.first_read(database, connection_id, "slack", "slack", UNTOLD_ROUTE, now=now)
        source_positions.save(
            database,
            connection_id,
            UNTOLD_KEY,
            str(now),
            None,
            now,
            again_at=now + READ_UNTOLD_SLACK_EVERY,
        )
        source_wakes.finish(database, connection_id, UNTOLD_KEY, generation, now)


async def _untold_poll(reach: Reach, position: source_positions.Position, generation: int) -> None:
    database, account, now = reach.using.database, reach.connection, reach.now()
    since_ts = _parse_ts(position.marker, now - READ_UNTOLD_SLACK_EVERY)
    since_dt = datetime.fromtimestamp(since_ts, UTC)
    # real clock: bounded per-pass time budget inside STEP_WITHIN
    deadline = time.monotonic() + _UNTOLD_BUDGET_S
    conversations = await _untold_conversations(reach)
    if not source_authority.permits(reach):
        return
    newest_ts = since_ts
    emitted = 0
    for channel in conversations:
        # real clock: bounded per-pass time budget inside STEP_WITHIN
        if emitted >= _UNTOLD_MAX_EMISSIONS or time.monotonic() >= deadline:
            break
        if not source_authority.permits(reach):
            return
        messages = await _untold_history(reach, channel.channel_id, since_dt)
        if not source_authority.permits(reach):
            return
        channel_newest, added = _poll_channel_messages(
            reach, channel, messages, since_ts, _UNTOLD_MAX_EMISSIONS - emitted
        )
        newest_ts = max(newest_ts, channel_newest)
        emitted += added
    if not source_authority.permits(reach):
        return
    with transaction(database):
        source_positions.save(
            database,
            account.id,
            UNTOLD_KEY,
            str(max(since_ts, newest_ts)),
            None,
            now,
            again_at=now + READ_UNTOLD_SLACK_EVERY,
        )
        source_wakes.finish(database, account.id, UNTOLD_KEY, generation, now)


def _poll_channel_messages(
    reach: Reach,
    channel: slack_web.SlackChannel,
    messages: list[slack_web.SlackMessage],
    since_ts: float,
    remaining: int,
) -> tuple[float, int]:
    newest_ts = since_ts
    emitted = 0
    member_id = reach.connection.member_id
    for message in messages[:_UNTOLD_HISTORY_LIMIT]:
        msg_ts = _parse_ts(message.ts, 0.0)
        if msg_ts <= since_ts:
            continue
        newest_ts = max(newest_ts, msg_ts)
        if _should_emit_untold(channel, message, member_id):
            _receive_untold(reach, channel, message, msg_ts)
            emitted += 1
            if emitted >= remaining:
                break
    return newest_ts, emitted


async def _untold_conversations(reach: Reach) -> list[slack_web.SlackChannel]:
    client = reach.slack()
    first_error: ProviderError | None = None
    ims: list[slack_web.SlackChannel] = []
    mpims: list[slack_web.SlackChannel] = []
    channels: list[slack_web.SlackChannel] = []
    succeeded = 0
    for target, fetch in (
        (ims, lambda: client.direct_messages(reach, cursor="", group=False)),
        (mpims, lambda: client.direct_messages(reach, cursor="", group=True)),
        (channels, lambda: client.channels(reach, cursor="", archived=False)),
    ):
        try:
            items, _cursor = await fetch()
            target.extend(items)
            succeeded += 1
        except ProviderError as error:
            if error.kind != "not_allowed":
                raise
            first_error = first_error or error
    if succeeded == 0 and first_error is not None:
        raise first_error
    dms = _cap_dms(ims, mpims)
    member_channels = [ch for ch in channels if ch.member is not False and not ch.archived][
        :_UNTOLD_MAX_CHANNELS
    ]
    return [*dms, *member_channels]


def _cap_dms(
    ims: list[slack_web.SlackChannel], mpims: list[slack_web.SlackChannel]
) -> list[slack_web.SlackChannel]:
    if len(ims) + len(mpims) <= _UNTOLD_MAX_DMS:
        return [*ims, *mpims]
    group_limit = min(len(mpims), _UNTOLD_MAX_DMS // 4)
    return [*ims[: _UNTOLD_MAX_DMS - group_limit], *mpims[:group_limit]]


async def _untold_history(
    reach: Reach, channel_id: str, since_dt: datetime
) -> list[slack_web.SlackMessage]:
    try:
        page = await reach.slack().history(
            reach, channel_id, cursor="", after=since_dt, before=None
        )
    except ProviderError as error:
        if error.kind in {"not_found", "not_allowed"}:
            return []
        raise
    else:
        return page.messages


def _should_emit_untold(
    channel: slack_web.SlackChannel, message: slack_web.SlackMessage, member_id: str
) -> bool:
    if not message.ts or (member_id and message.author_id == member_id):
        return False
    stripped = message.text.strip()
    if not stripped or _SYSTEM_MEMBERSHIP_NOTICE.fullmatch(stripped):
        return False
    if channel.kind in {"im", "mpim"}:
        return True
    if member_id and (f"<@{member_id}>" in stripped or f"<@{member_id}|" in stripped):
        return True
    return "?" in stripped or any(marker in stripped for marker in _BROADCAST_MARKERS)


def _receive_untold(
    reach: Reach,
    channel: slack_web.SlackChannel,
    message: slack_web.SlackMessage,
    occurred_at: float,
) -> None:
    account = reach.connection
    root_ts = message.thread_ts or message.ts
    snippet = message.text[:_UNTOLD_PREVIEW_CHARS]
    observations.receive(
        reach.using.database,
        observations.Observation(
            source="slack.thread",
            connection_id=account.id,
            resource=f"{channel.channel_id}:{root_ts}",
            version=message.ts,
            occurred_at=occurred_at,
            context={
                "route": UNTOLD_ROUTE,
                "binding_revision": 1,
                "account_grants": observations.grants_of(account),
                "channel_id": channel.channel_id,
                "channel": channel.name,
                "kind": channel.kind,
                "author_id": message.author_id,
                "text": snippet,
                "preview": snippet,
                "ts": message.ts,
                "message_ts": message.ts,
                "thread_ts": message.thread_ts,
                "from_user": False,
                "complete_history": False,
                "transport": _UNTOLD_TRANSPORT,
            },
        ),
        reach.now(),
    )


def _parse_ts(raw: str | None, fallback: float) -> float:
    if not raw:
        return fallback
    try:
        return float(raw)
    except ValueError:
        return fallback
