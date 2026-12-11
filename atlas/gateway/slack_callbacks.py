"""One app-wide signed Slack callback fans out only to configured, covered Profile connections: an
event in a conversation a connection lists, one Slack's authorizations say is delivered for that
connection's member, or a membership change of that member."""

import asyncio
import json
import logging
import os
import time
from dataclasses import dataclass
from pathlib import Path
from typing import Any, cast

from starlette.datastructures import Headers
from starlette.responses import JSONResponse
from starlette.types import Message, Receive, Scope, Send

from atlas import paths
from atlas.gateway import callback_body
from atlas.gateway.registry import SlackTarget
from atlas.gateway.socket_relay import GatewayRelay, HttpRelay
from atlas.slack_event_signing import valid

log = logging.getLogger("atlas.gateway")
# Events that change which conversations a member's routing lists.
MEMBERSHIP = frozenset(
    {"member_joined_channel", "member_left_channel", "channel_left", "group_left", "im_created"}
)


@dataclass(frozen=True)
class _SlackFanout:
    raw: bytes
    payload: dict[str, Any]
    targets: list[SlackTarget]


async def deliver(
    door: GatewayRelay, scope: Scope, receive: Receive, send: Send, route: str
) -> int:
    targets = door.registry.slack_event(route)
    raw = await callback_body.read(scope, receive, send)
    if isinstance(raw, int):
        return raw
    rejected = _verify_and_parse(scope, raw, targets)
    if isinstance(rejected, tuple):
        return await _answer(scope, receive, send, rejected[0], rejected[1])
    if rejected.get("type") == "url_verification":
        return await _url_verification(scope, receive, send, rejected)
    if not targets:
        return await _answer(scope, receive, send, 404, {"error": "Unknown event route."})
    return await _fan_out(door, scope, receive, send, _SlackFanout(raw, rejected, targets))


def _verify_and_parse(
    scope: Scope, raw: bytes, targets: list[SlackTarget]
) -> dict[str, Any] | tuple[int, dict[str, object]]:
    headers = Headers(scope=scope)
    secret = os.environ.get("ATLAS_SLACK_SIGNING_SECRET", "")
    signed = bool(secret) and valid(
        raw,
        headers.get("x-slack-request-timestamp", ""),
        headers.get("x-slack-signature", ""),
        secret,
        time.time(),  # noqa: TID251 - Slack signature replay check compares against real wall time
    )
    if not signed:
        # Only a signed URL check is answered on a route nobody is connected at yet.
        if not targets:
            return 404, {"error": "Unknown event route."}
        if not secret:
            return 503, {"error": "Slack signing verification needs setup."}
        return 401, {"error": "Invalid or stale signature."}
    try:
        document: Any = json.loads(raw)
        if not isinstance(document, dict):
            raise ValueError("not an object")
        return cast(dict[str, Any], document)
    except ValueError:
        return 400, {"error": "Invalid event."}


async def _url_verification(
    scope: Scope, receive: Receive, send: Send, payload: dict[str, Any]
) -> int:
    challenge = payload.get("challenge")
    if not isinstance(challenge, str) or not 1 <= len(challenge) <= 2000:
        return await _answer(scope, receive, send, 400, {"error": "Invalid challenge."})
    return await _answer(scope, receive, send, 200, {"challenge": challenge})


async def _fan_out(
    door: GatewayRelay,
    scope: Scope,
    receive: Receive,
    send: Send,
    fanout: _SlackFanout,
) -> int:
    eligible = _eligible_targets(fanout.payload, fanout.targets)
    outcomes = await asyncio.gather(
        *(_forward(door.relay, door.sockets, scope, fanout.raw, target) for target in eligible)
    )
    for target, outcome in zip(eligible, outcomes, strict=True):
        if 400 <= outcome < 500:
            log.warning(
                "profile %s refused a Slack event with %d; not retried", target.profile, outcome
            )
    # Slack retries the app's whole delivery and disables a failing app, so only a profile
    # that may take the event later (5xx or unreachable) asks for a retry.
    status = 503 if any(outcome >= 500 for outcome in outcomes) else 202
    return await _answer(
        scope, receive, send, status, {"accepted": status == 202, "duplicate": False}
    )


def _eligible_targets(payload: dict[str, Any], targets: list[SlackTarget]) -> list[SlackTarget]:
    event = (
        cast(dict[str, Any], payload.get("event")) if isinstance(payload.get("event"), dict) else {}
    )
    channel, member = event.get("channel"), event.get("user")
    authorized = _authorized(payload)
    # A Slack Connect channel's events name the other company's workspace as `team_id`; the
    # authorizations name the installation's own.
    workspaces = {payload.get("team_id"), *(team for team, _user in authorized)}
    return [
        target
        for target in targets
        if target.workspace_id in workspaces
        and (
            channel in target.channel_ids
            # Slack delivers it for this member: a conversation their list doesn't hold yet.
            or (target.workspace_id, target.user_id) in authorized
            # A member's own joins and leaves reach them, so their routing can follow.
            or (event.get("type") in MEMBERSHIP and member is not None and member == target.user_id)
        )
    ]


def _authorized(payload: dict[str, Any]) -> set[tuple[str, str]]:
    """The (workspace, member) pairs Slack says the event is delivered for."""
    found = payload.get("authorizations")
    if not isinstance(found, list):
        return set()
    return {
        (team, user)
        for entry in cast(list[object], found)
        if isinstance(entry, dict)
        and isinstance(team := cast(dict[str, Any], entry).get("team_id"), str)
        and isinstance(user := cast(dict[str, Any], entry).get("user_id"), str)
    }


async def _forward(
    relay: HttpRelay, sockets: Path, original: Scope, raw: bytes, target: SlackTarget
) -> int:
    scope = dict(original)
    scope["headers"] = [
        (name, value)
        for name, value in scope.get("headers", [])
        if name.lower() not in {b"x-atlas-slack-connection", b"authorization"}
    ]
    scope["headers"].append((b"x-atlas-slack-connection", target.connection_id.encode()))

    async def body():
        return {"type": "http.request", "body": raw, "more_body": False}

    async def discard(_message: Message) -> None:
        pass

    try:
        async with asyncio.timeout(2.5):
            return await relay.relay(
                scope, body, discard, paths.profile_socket(target.profile, sockets)
            )
    except TimeoutError:
        return 503


async def _answer(
    scope: Scope, receive: Receive, send: Send, status: int, payload: dict[str, object]
) -> int:
    await JSONResponse(payload, status_code=status)(scope, receive, send)
    return status
