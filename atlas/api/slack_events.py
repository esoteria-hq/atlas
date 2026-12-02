"""Signed Slack callbacks persist identifiers before off-ingress conversation investigation."""

import json
import sqlite3
from collections.abc import Callable
from datetime import datetime
from typing import cast

from fastapi import FastAPI, Request
from pydantic import ValidationError
from starlette.responses import JSONResponse

from atlas.api import callback_body
from atlas.api.contracts.slack_events import (
    SlackChallenge,
    SlackEnvelope,
    SlackEventReceipt,
    SlackMembershipEvent,
    SlackMessageEvent,
)
from atlas.api.notice_refusals import refuser
from atlas.integrations.slack_events import Binding as SlackBinding
from atlas.integrations.slack_events import at_route, keep_channel
from atlas.slack_event_signing import valid
from atlas.source_event_route import MOST_BYTES
from atlas.store import connections, notices, observations


def add_routes(
    app: FastAPI,
    database: sqlite3.Connection,
    clock: Callable[[], datetime],
    on_membership: Callable[[str], None] = lambda _connection_id: None,
) -> None:
    """`on_membership(connection id)`: the rep joined or left a conversation, so the routing of
    their Slack events is set up again (`instant_sources`)."""

    @app.post("/events/slack/{route}", response_model=SlackEventReceipt | SlackChallenge)
    async def receive(
        route: str, request: Request
    ) -> SlackEventReceipt | SlackChallenge | JSONResponse:
        bindings = at_route(route)

        refused = refuser(database, "slack", route, clock)

        if not bindings:
            return refused("unknown binding", 404, "Unknown event binding.")
        header = request.headers.get("x-atlas-slack-connection")
        chosen = [found for found in bindings if not header or found[1].connection_id == header]
        if len(chosen) != 1:
            return refused(
                "no one connection named for the route", 403, "Wrong connection binding."
            )
        bound, binding = chosen[0]
        raw = await callback_body.read(request, MOST_BYTES)
        if raw is None:
            return refused("too large", 413, "Event body too large.")
        now = clock().timestamp()
        if not valid(
            raw,
            request.headers.get("x-slack-request-timestamp", ""),
            request.headers.get("x-slack-signature", ""),
            binding.secret,
            now,
        ):
            return refused("bad or stale signature", 401, "Invalid or stale signature.")
        try:
            envelope = SlackEnvelope.model_validate_json(raw)
        except ValidationError:
            return refused(
                "a kind of event Atlas doesn't follow",
                400,
                "Unsupported Slack event.",
                detail=_event_type(raw),
            )
        if envelope.type == "url_verification":
            return (
                SlackChallenge(challenge=envelope.challenge)
                if envelope.challenge
                else JSONResponse({"error": "Missing challenge."}, status_code=400)
            )
        account = connections.find_connection(database, binding.connection_id)
        event = envelope.event
        for_user = envelope.delivered_for(binding.workspace_id, binding.user_id)
        own_workspace = envelope.names_workspace(binding.workspace_id)
        if isinstance(event, SlackMembershipEvent):
            if account is None or account.provider != "slack" or not own_workspace:
                return refused("another workspace", 403, "Wrong workspace.")
            on_membership(account.id)
            return JSONResponse(
                SlackEventReceipt(accepted=True, duplicate=False).model_dump(), status_code=202
            )
        if (
            account is None
            or account.provider != "slack"
            or account.workspace is None
            or account.workspace.id != binding.workspace_id
            or not own_workspace
            or event is None
            or (event.channel not in binding.channel_ids and not for_user)
        ):
            return refused(
                "another workspace, a removed connection or a conversation not the user's",
                403,
                "Wrong workspace, removed connection or uncovered channel.",
            )
        if event.channel not in binding.channel_ids:
            # A conversation the user is in that the list doesn't hold yet (a first DM): kept
            # so this event is read. The list itself follows Slack's membership events.
            binding = keep_channel(bound, binding, event.channel)
            if event.channel not in binding.channel_ids:
                return refused("too many conversations", 403, "Too many conversations.")
        root = event.root_timestamp()
        if not root or not envelope.event_id:
            return refused(
                "no conversation or delivery identity",
                400,
                "Missing conversation or delivery identity.",
            )
        observation = _thread(account, envelope.event_id, event, bound, binding, root, now)
        receipt = observations.receive(database, observation, now)
        notices.taken(database, "slack", now=now)
        return JSONResponse(
            SlackEventReceipt(accepted=True, duplicate=receipt.duplicate).model_dump(),
            status_code=202,
        )


def _event_type(raw: bytes) -> str:
    """The kind of a Slack event Atlas doesn't follow (`reaction_added`), never what it says."""
    try:
        said: object = json.loads(raw)
    except ValueError:
        return ""
    event = cast(dict[str, object], said).get("event") if isinstance(said, dict) else None
    kind = cast(dict[str, object], event).get("type") if isinstance(event, dict) else None
    return kind[:60] if isinstance(kind, str) else ""


def _author(event: SlackMessageEvent) -> str | None:
    """Who wrote the message: Slack's member id, top level for a new one, nested for an edit."""
    return event.user or (event.message.user if event.message else None)


# The most of a Slack message's words kept with its change.
_PREVIEW_CHARS = 2000


def _thread(
    account: connections.Connection,
    event_id: str,
    event: SlackMessageEvent,
    route: str,
    binding: SlackBinding,
    root: str,
    now: float,
) -> observations.Observation:
    """The Slack thread a message changed, as Atlas keeps the change."""
    return observations.Observation(
        "slack.thread",
        account.id,
        event.channel + ":" + root,
        event_id,
        now,
        {
            "account_grants": observations.grants_of(account),
            "route": route,
            "binding_revision": binding.revision,
            "channel_id": event.channel,
            "thread_ts": root,
            "message_ts": event.message_timestamp(),
            # When it happened, which a startup pass's look may already have covered
            # (`slack_startup.covered`).
            "event_ts": event.event_ts or event.ts,
            "subtype": event.subtype,
            "deleted_ts": event.deleted_ts,
            # What it says as Slack sent it, for the Decision model's look before any run
            # (`ambient_decision`); forgotten with the rest after a day.
            "preview": event.words()[:_PREVIEW_CHARS],
            "complete_history": False,
            # The user's own message, which wakes no run counted as woken from outside.
            "from_user": _author(event) is not None and _author(event) == binding.user_id,
        },
    )
