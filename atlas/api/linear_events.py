"""Verify Linear deliveries and admit durable occurrences under accepted routine authority."""

import asyncio
import hashlib
import hmac
import json
import re
import sqlite3
from collections.abc import Callable
from datetime import datetime
from typing import Any, cast

from fastapi import FastAPI, Request
from pydantic import TypeAdapter, ValidationError

from atlas import config
from atlas.api import ambient_decision, callback_body, source_authority
from atlas.api.background_loops import passed
from atlas.api.contracts.linear_events import (
    LinearEventReceipt,
    LinearIssueEvent,
    LinearRevokedEvent,
)
from atlas.api.notice_refusals import note, refuser
from atlas.api.wake_queue import IDLE_HEARTBEAT_EVERY, WakeSnapshot, for_database
from atlas.connections.reach import Reach, Using, reach_by_id
from atlas.harness.agent import Agent
from atlas.integrations.errors import ProviderError
from atlas.integrations.linear_events import Binding, load, remove_connection
from atlas.integrations.providers import Providers
from atlas.integrations.tokens import delete_tokens
from atlas.integrations.typesafe import Decider
from atlas.linear_event_route import MOST_BYTES
from atlas.proactive import event_dispatch, events, scheduler
from atlas.store import connections, linear_events, notices, observations, routines
from atlas.store.db import transaction

_BINDING_CHANGED = "the Linear binding or its routine changed"
_NOT_WATCHED = "its action, project or issue isn't one being watched"
_ACCESS_CHANGED = "the Linear connection, its permissions or routine changed"
_MOVED = "the issue is in another team or project now"

# Seconds between looks at the Linear deliveries received and not yet handled.
LOOK_EVERY = 1.0


def add_routes(app: FastAPI, database: sqlite3.Connection, clock: Callable[[], datetime]) -> None:
    # Linear counts any answer but 200 as a failed delivery and disables a webhook that keeps
    # failing, so every signed delivery is received with 200, used or not.
    @app.post("/events/linear/{route}", response_model=LinearEventReceipt, status_code=200)
    async def receive(route: str, request: Request):
        binding = load(route)

        refused = refuser(database, "linear", route, clock)

        def unused_for(reason: str, detail: str = "") -> LinearEventReceipt:
            note(
                database,
                "linear",
                route,
                reason,
                status=notices.UNUSED,
                now=clock().timestamp(),
                detail=detail,
            )
            return LinearEventReceipt(accepted=False, duplicate=False)

        if binding is None:
            return refused("unknown binding", 404, "Unknown event binding.")
        routed_connection = request.headers.get("x-atlas-linear-connection")
        if routed_connection and routed_connection != binding.connection_id:
            return refused("another connection's route", 403, "Wrong route binding.")
        raw = await callback_body.read(request, MOST_BYTES)
        if raw is None:
            return refused("too large", 413, "Event body too large.")
        signature = request.headers.get("linear-signature", "")
        expected = hmac.new(binding.secret.encode(), raw, hashlib.sha256).hexdigest()
        if not re.fullmatch(r"[0-9a-fA-F]{64}", signature) or not hmac.compare_digest(
            expected, signature.lower()
        ):
            return refused("bad signature", 401, "Invalid signature.")
        try:
            event = TypeAdapter(LinearIssueEvent | LinearRevokedEvent).validate_json(raw)
        except ValidationError:
            return unused_for("a kind of change Atlas doesn't follow", _kind(raw))
        now = clock().timestamp()
        account = connections.find_connection(database, binding.connection_id)
        if abs(now - event.webhookTimestamp / 1000) > 60:
            # Never run: Linear doesn't send a delivery it got 200 for again.
            return unused_for("stale: sent over 60 seconds before it arrived")
        if (
            account is None
            or account.provider != "linear"
            or account.workspace is None
            or event.organizationId != account.workspace.id
        ):
            return unused_for("another organization, or the connection was removed")
        if isinstance(event, LinearRevokedEvent):
            connections.mark_needs_reconnect(
                database,
                account,
                "Linear's workspace admin revoked Atlas. Reconnect Linear to continue.",
            )
            remove_connection(account.id)
            delete_tokens(account.id)
            return LinearEventReceipt(accepted=True, duplicate=False)
        if binding.team_id and str(event.data.teamId) != binding.team_id:
            return unused_for("another team's issue")
        if binding.member_id and not _involves(event, binding.member_id):
            return unused_for("an issue the user isn't involved in")
        delivery = request.headers.get("linear-delivery", "")
        if not delivery or len(delivery) > 128:
            return unused_for("no delivery identity")
        accepted = linear_events.receive(
            database,
            route,
            binding.connection_id,
            binding.routine_id,
            binding.revision,
            delivery,
            hashlib.sha256(raw).hexdigest(),
            event.model_dump_json(),
            now,
        )
        notices.taken(database, "linear", now=now)
        return LinearEventReceipt(accepted=True, duplicate=not accepted)


def accepted(routine: routines.Routine | None, binding: Binding) -> bool:
    if binding.ambient:
        return True
    if (
        routine is None
        or routine.deleted
        or not routine.enabled
        or routine.revision != binding.revision
    ):
        return False
    return routines.watches_linear_team(
        routine, binding.connection_id, binding.team_id, binding.actions
    )


async def _admit_change(
    agent: Agent,
    database: sqlite3.Connection,
    providers: Providers,
    clock: Callable[[], datetime],
    decider: Decider | Callable[[], Decider | None] | None,
    receipt: str,
    change: observations.Observation,
) -> None:
    # Its Wake-up waits at pickup for any run on its Open item or thread
    # (docs/adr/2026-11-15-one-run-per-open-item.md).
    active = decider() if callable(decider) else decider
    await ambient_decision.check(Using(database, providers, clock), active, [change])
    with transaction(database):
        if event_dispatch.enqueue(agent, database, change, clock().timestamp()):
            linear_events.handled(database, receipt)
        else:
            linear_events.defer(database, receipt, clock().timestamp())


async def recover(
    agent: Agent,
    database: sqlite3.Connection,
    providers: Providers,
    clock: Callable[[], datetime],
    decider: Decider | Callable[[], Decider | None] | None = None,
) -> None:
    linear_events.due_on_start(database, clock().timestamp())
    while True:
        wake = for_database(database)
        snap = wake.snapshot() if wake is not None else (0, 0)
        for receipt, route, connection_id, routine_id, revision, payload in linear_events.pending(
            database, clock().timestamp(), ambient=config.proactivity_settings().enabled
        ):
            binding = load(route)
            routine = routines.find(database, routine_id)
            if (
                binding is None
                or binding.connection_id != connection_id
                or binding.routine_id != routine_id
                or revision != binding.revision
                or not accepted(routine, binding)
            ):
                linear_events.handled(database, receipt, why=_BINDING_CHANGED)
                continue
            if binding.ambient and not config.proactivity_settings().enabled:
                continue
            event = LinearIssueEvent.model_validate_json(payload)
            if not _selected(binding, event):
                linear_events.handled(database, receipt, why=_NOT_WATCHED)
                continue
            reach = _recovery_reach(Using(database, providers, clock), route, binding)
            if reach is None:
                linear_events.handled(database, receipt, why=_ACCESS_CHANGED)
                continue
            try:
                current = await reach.linear().issue(reach, str(event.data.id))
                issue = current.get("issue", {})
                if issue.get("id") != str(event.data.id):
                    raise ProviderError("failed", "Linear returned a different issue identity.")
                if (binding.team_id and _object_id(issue.get("team")) != binding.team_id) or (
                    binding.project_id and _object_id(issue.get("project")) != binding.project_id
                ):
                    linear_events.handled(database, receipt, why=_MOVED)
                    continue
            except ProviderError as error:
                linear_events.problem(database, receipt, str(error), clock().timestamp())
                connections.set_notice(
                    database,
                    connection_id,
                    (
                        "Linear event access is interrupted. Reconnect or check issue "
                        "permissions; pending receipts remain."
                    ),
                )
                continue
            if binding.ambient and not config.proactivity_settings().enabled:
                continue
            with transaction(database):
                routine = routines.find(database, routine_id)
                account = connections.find_connection(database, connection_id)
                if (
                    load(route) != binding
                    or account is None
                    or account.state != "connected"
                    or observations.grants_of(account) != observations.grants_of(reach.connection)
                    or not accepted(routine, binding)
                ):
                    linear_events.handled(database, receipt, why=_ACCESS_CHANGED)
                    continue
                if binding.ambient:
                    change = _issue_observation(route, binding, receipt, event, current, account)
                    observations.receive(database, change, clock().timestamp())
                else:
                    change = None
            if change is not None:
                await _admit_change(agent, database, providers, clock, decider, receipt, change)
                continue
            with transaction(database):
                assert routine is not None
                outcome = scheduler.enqueue(
                    agent,
                    database,
                    routine,
                    clock().timestamp(),
                    occurrence=linear_events.OCCURRENCE + receipt,
                    payload={"event": event.model_dump(mode="json"), "current_issue": current},
                )
                if outcome.status != "saturated":
                    linear_events.handled(database, receipt)
                else:
                    linear_events.defer(database, receipt, clock().timestamp())
        passed()
        await _pause_after_pass(database, clock, snap)


async def _pause_after_pass(
    database: sqlite3.Connection, clock: Callable[[], datetime], snap: WakeSnapshot
) -> None:
    wake = for_database(database)
    if wake is None or LOOK_EVERY < 1.0:
        await asyncio.sleep(LOOK_EVERY)  # noqa: TID251 - a fixed-interval poll; tests count its passes
        return
    row = database.execute(
        "SELECT MIN(retry_at) FROM linear_event_receipts WHERE handled = 0 AND retry_at IS NOT NULL"
    ).fetchone()
    wait_for = IDLE_HEARTBEAT_EVERY
    if row is not None and row[0] is not None:
        wait_for = max(LOOK_EVERY, min(float(row[0]) - clock().timestamp(), IDLE_HEARTBEAT_EVERY))
    await wake.pace(snap, seconds=wait_for, on_tick=passed)


def _recovery_reach(using: Using, route: str, binding: Binding) -> Reach | None:
    original = reach_by_id(using, binding.connection_id)
    if original is None or original.connection.provider != "linear":
        return None
    reach, _authorize = source_authority.guarded(
        using,
        binding.connection_id,
        observations.grants_of(original.connection),
        lambda: (
            load(route) == binding
            and accepted(routines.find(using.database, binding.routine_id), binding)
        ),
        "The accepted Linear source binding changed.",
        proactivity_required=binding.ambient,
    )
    return reach


def _selected(binding: Binding, event: LinearIssueEvent) -> bool:
    return (
        event.action in binding.actions
        and (not binding.project_id or str(event.data.projectId) == binding.project_id)
        and (not binding.issue_id or str(event.data.id) == binding.issue_id)
    )


def _involves(event: LinearIssueEvent, member: str) -> bool:
    data = event.data
    return member in (data.assigneeId, data.creatorId) or member in data.subscriberIds


def _object_id(value: object) -> str | None:
    identifier = cast(dict[str, Any], value).get("id") if isinstance(value, dict) else None
    return identifier if isinstance(identifier, str) else None


def _issue_observation(
    route: str,
    binding: Binding,
    receipt: str,
    event: LinearIssueEvent,
    current: dict[str, Any],
    account: connections.Connection,
) -> events.Observation:
    return events.Observation(
        "linear.issue",
        account.id,
        str(event.data.id),
        receipt,
        event.webhookTimestamp / 1000,
        {
            "event": event.model_dump(mode="json"),
            "route": route,
            "binding_revision": binding.revision,
            "current_issue": current,
            "account_grants": observations.grants_of(account),
        },
    )


def _kind(raw: bytes) -> str:
    try:
        said: object = json.loads(raw)
    except ValueError:
        return ""
    kind = cast(dict[str, object], said).get("type") if isinstance(said, dict) else None
    return kind[:60] if isinstance(kind, str) else ""
