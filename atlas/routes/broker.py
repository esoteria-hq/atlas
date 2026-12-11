"""The route broker's requests. Only a profile asks, and only for itself: the kernel names it (the
socket), so a request never names a profile. Each answer is a JSON object, `{"error": …}` when
refused.

- `route` / per-profile doors: an opaque route for a Google channel, Graph subscription,
  Twilio callback or WhatsApp Business callback. The Profile verifies the provider's proof;
  neither the callback body nor its query chooses the receiving Profile.
- `gmail`, `slack`, `linear`, `github`: an account's entry behind a shared door (one Pub/Sub push,
  one Slack app URL, one Linear app webhook, one GitHub App webhook), written only after the
  vendor confirms, with the profile's own sign-in, whose account it is; an account another
  profile holds stays theirs, and the refusal says so (`held_elsewhere`). GitHub's entries are by
  the App's installations the sign-in reaches, each of which may reach several profiles.
- `forget`: every route and entry of one of the profile's connections (it was disconnected).
- `model_relay`: the public base address of the profile's own model relay, which its coding
  jobs' model calls reach through the gateway; it names no connection and writes nothing.
"""

import asyncio
from collections.abc import Callable, Iterable
from pathlib import Path
from typing import Any, TypeGuard, cast

from atlas import model_relay_route
from atlas.machines.broker import Caller
from atlas.routes import registry_file
from atlas.routes.identities import GitHubIdentity, Identities, IdentityError
from atlas.routes.settings import RouteSettings
from atlas.source_event_route import ROUTE

type Json = dict[str, Any]

# The most routes or shared-door entries one profile may hold for each provider.
MOST_ROUTES = 64

_ROOT = "Only a profile routes its own notices; root uses profilectl."
_OWN_ONLY = "A profile routes only its own notices."


class RouteBroker:
    """Writes `registry` (the gateway's) under `lock`; `settings` gives the server's doors as they
    are now, `identities` asks vendors whose sign-in a token is."""

    def __init__(
        self,
        settings: Callable[[], RouteSettings],
        identities: Identities,
        registry: Path,
        lock: Path,
        *,
        group: str | None = "atlas-gateway",
    ) -> None:
        self._settings = settings
        self._identities = identities
        self._registry = registry
        self._lock = lock
        self._group = group

    async def answer(self, caller: Caller, request: Json) -> Json:
        if caller.profile is None:
            return {"error": _ROOT}
        if "profile" in request:
            return {"error": _OWN_ONLY}
        profile, settings = caller.profile, self._settings()
        if request.get("op") == "model_relay":
            if settings.public_url is None:
                return {"error": "The server's public address isn't set up."}
            return {"base_url": model_relay_route.address(settings.public_url, profile)}
        connection = request.get("connection_id")
        if not isinstance(connection, str) or not 1 <= len(connection) <= 200:
            return {"error": "Name the profile's connection."}
        return await self._connection_op(profile, connection, request, settings)

    async def _connection_op(
        self, profile: str, connection: str, request: Json, settings: RouteSettings
    ) -> Json:
        op = request.get("op")
        if op == "forget":
            await self._edit(lambda document: _forget(document, profile, connection))
            return {"forgotten": True}
        handlers = {
            "route": self._route,
            "gmail": self._gmail,
            "slack": self._slack,
            "linear": self._linear,
            "github": self._github,
        }
        handler = handlers.get(op) if isinstance(op, str) else None
        if handler is None:
            return {"error": f"No such request: {op!r}."}
        return await handler(profile, connection, request, settings)

    async def _route(
        self, profile: str, connection: str, request: Json, settings: RouteSettings
    ) -> Json:
        provider, route = request.get("provider"), request.get("route")
        if (
            provider not in ("google", "graph", "twilio", "whatsapp_business")
            or not isinstance(route, str)
            or not _is_route(route)
        ):
            return {
                "error": "Give a provider (google, graph, twilio or whatsapp_business)"
                " and a random route."
            }
        if settings.public_url is None:
            return {"error": "The server's public address isn't set up."}

        def add(document: Json) -> str | None:
            routes = _section(_section(document, "source_events"), provider)
            held = routes.get(route)
            if isinstance(held, dict) and cast(Json, held).get("profile") != profile:
                return "That route belongs to another profile."
            own = [r for r, b in routes.items() if _held_by(b, profile)]
            if route not in routes and len(own) >= MOST_ROUTES:
                return "This profile holds as many routes as it may."
            routes[route] = {"profile": profile, "connection_id": connection}
            return None

        refused = await self._edit(add)
        if refused:
            return _refused(refused)
        return {"callback_url": f"{settings.public_url}/events/{provider}/{route}"}

    async def _gmail(
        self, profile: str, connection: str, request: Json, settings: RouteSettings
    ) -> Json:
        door, route = settings.gmail, request.get("route")
        if door is None or settings.public_url is None:
            return {"error": "Instant Gmail isn't set up on this server yet."}
        if not _is_route(route):
            return {"error": "Give a random route."}
        try:
            mailbox = await self._identities.gmail(str(request.get("token", "")))
        except IdentityError as error:
            return {"error": str(error)}

        def add(document: Json) -> str | None:
            shared = _section(_section(document, "shared_events"), "gmail")
            shared["route"] = door.route
            accounts = _section(shared, "accounts")
            held = accounts.get(mailbox)
            owned = _held_by(held, profile)
            if isinstance(held, dict) and cast(Json, held).get("profile") != profile:
                return _HeldElsewhere(f"{mailbox} already reaches another profile.")
            if not owned and _full(accounts.values(), profile):
                return "This profile holds as many Gmail entries as it may."
            accounts[mailbox] = {"profile": profile, "route": route, "connection_id": connection}
            return None

        refused = await self._edit(add)
        if refused:
            return _refused(refused)
        return {
            "mailbox": mailbox,
            "callback_url": f"{settings.public_url}/events/google/{door.route}",
            "topic": door.topic,
            "service_account": door.service_account,
        }

    async def _slack(
        self, profile: str, connection: str, request: Json, settings: RouteSettings
    ) -> Json:
        door = settings.slack_route
        if door is None:
            return {"error": "Instant Slack isn't set up on this server yet."}
        try:
            member = await self._identities.slack(str(request.get("token", "")))
        except IdentityError as error:
            return {"error": str(error)}

        def add(document: Json) -> str | None:
            events = _section(document, "slack_events")
            held = cast(list[Json], events.get(door) or [])
            if any(
                target.get("profile") != profile
                and (target.get("workspace_id"), target.get("user_id"))
                == (member.workspace_id, member.user_id)
                for target in held
            ):
                return _HeldElsewhere("That Slack member already reaches another profile.")
            targets = [
                target
                for target in held
                if (target.get("profile"), target.get("connection_id")) != (profile, connection)
            ]
            if len(targets) == len(held) and _full(
                (target for entries in events.values() for target in entries), profile
            ):
                return "This profile holds as many Slack entries as it may."
            targets.append(
                {
                    "profile": profile,
                    "connection_id": connection,
                    "workspace_id": member.workspace_id,
                    "user_id": member.user_id,
                    "channel_ids": list(member.channel_ids),
                }
            )
            events[door] = targets
            return None

        refused = await self._edit(add)
        if refused:
            return _refused(refused)
        return {
            "route": door,
            "workspace_id": member.workspace_id,
            "user_id": member.user_id,
            "channel_ids": list(member.channel_ids),
        }

    async def _linear(
        self, profile: str, connection: str, request: Json, settings: RouteSettings
    ) -> Json:
        door, route = settings.linear_route, request.get("route")
        if door is None:
            return {"error": "Instant Linear isn't set up on this server yet."}
        if not _is_route(route):
            return {"error": "Give a random route."}
        try:
            member = await self._identities.linear(str(request.get("token", "")))
        except IdentityError as error:
            return {"error": str(error)}

        def add(document: Json) -> str | None:
            shared = _section(_section(document, "shared_events"), "linear")
            shared["route"] = door
            accounts = _section(shared, "accounts")
            held = cast(list[Json], accounts.get(member.organization_id) or [])
            if any(
                entry.get("profile") != profile and entry.get("user_id") == member.user_id
                for entry in held
            ):
                return _HeldElsewhere("That Linear member already reaches another profile.")
            entries = [
                entry
                for entry in held
                if (entry.get("profile"), entry.get("connection_id")) != (profile, connection)
            ]
            if len(entries) == len(held) and _full(
                (entry for targets in accounts.values() for entry in targets), profile
            ):
                return "This profile holds as many Linear entries as it may."
            entries.append(
                {
                    "profile": profile,
                    "route": route,
                    "connection_id": connection,
                    "user_id": member.user_id,
                }
            )
            accounts[member.organization_id] = entries
            return None

        refused = await self._edit(add)
        if refused:
            return _refused(refused)
        return {"organization_id": member.organization_id, "user_id": member.user_id}

    async def _github(
        self, profile: str, connection: str, request: Json, settings: RouteSettings
    ) -> Json:
        door, route = settings.github_route, request.get("route")
        if door is None:
            return {"error": "Instant GitHub isn't set up on this server yet."}
        if not _is_route(route):
            return {"error": "Give a random route."}
        try:
            member = await self._identities.github(str(request.get("token", "")))
        except IdentityError as error:
            return {"error": str(error)}

        def add(document: Json) -> str | None:
            shared = _section(_section(document, "shared_events"), "github")
            shared["route"] = door
            accounts = _section(shared, "accounts")
            return _update_github_accounts(accounts, profile, connection, route, member)

        refused = await self._edit(add)
        if refused:
            return _refused(refused)
        return {"installation_ids": list(member.installation_ids), "user_id": member.user_id}

    async def _edit(self, change: Callable[[Json], str | None]) -> str | None:
        """Apply `change` under the registry lock; a refusal it returns writes nothing."""

        def run() -> str | None:
            refused: str | None = None
            try:
                with registry_file.editing(
                    self._registry, self._lock, group=self._group
                ) as document:
                    refused = change(document)
                    if refused:
                        raise _Unchanged
            except _Unchanged:
                pass
            return refused

        return await asyncio.to_thread(run)


class _Unchanged(Exception):
    """Leaves the registry as it was."""


class _HeldElsewhere(str):
    """A refusal because another profile holds the account: answered `held_elsewhere`, so the
    profile can tell the user (`atlas.connections.instant_sources`)."""


def _refused(refusal: str) -> Json:
    if isinstance(refusal, _HeldElsewhere):
        return {"error": str(refusal), "held_elsewhere": True}
    return {"error": refusal}


def _forget(document: Json, profile: str, connection: str) -> None:
    def other(entry: object) -> bool:
        return not (
            isinstance(entry, dict)
            and cast(Json, entry).get("profile") == profile
            and cast(Json, entry).get("connection_id") == connection
        )

    for routes in _section(document, "source_events").values():
        if isinstance(routes, dict):
            for route in [r for r, b in cast(Json, routes).items() if not other(b)]:
                del cast(Json, routes)[route]
    events = _section(document, "slack_events")
    for door in list(events):
        events[door] = [target for target in events[door] if other(target)]
    shared = _section(document, "shared_events")
    gmail = _section(_section(shared, "gmail"), "accounts")
    for mailbox in [m for m, entry in gmail.items() if not other(entry)]:
        del gmail[mailbox]
    for door in ("linear", "github"):
        accounts = _section(_section(shared, door), "accounts")
        for account in list(accounts):
            accounts[account] = [entry for entry in accounts[account] if other(entry)]
            if not accounts[account]:
                del accounts[account]


def _held_by(entry: object, profile: str) -> bool:
    return isinstance(entry, dict) and cast(Json, entry).get("profile") == profile


def _section(document: Json, name: str) -> Json:
    value = document.setdefault(name, {})
    if not isinstance(value, dict):
        value = document[name] = {}
    return cast(Json, value)


def _update_github_accounts(
    accounts: Json, profile: str, connection: str, route: str, member: GitHubIdentity
) -> str | None:
    held = [cast(list[Json], entries) for entries in accounts.values()]
    flat = [entry for entries in held for entry in entries]
    if any(
        entry.get("profile") != profile and entry.get("user_id") == member.user_id for entry in flat
    ):
        return _HeldElsewhere("That GitHub account already reaches another profile.")
    mine = (profile, connection)
    if not any(
        (entry.get("profile"), entry.get("connection_id")) == mine for entry in flat
    ) and _full(flat, profile):
        return "This profile holds as many GitHub entries as it may."
    for installation in list(accounts):
        kept = [
            entry
            for entry in cast(list[Json], accounts[installation])
            if (entry.get("profile"), entry.get("connection_id")) != mine
        ]
        if kept:
            accounts[installation] = kept
        else:
            del accounts[installation]
    for installation in member.installation_ids:
        accounts.setdefault(installation, []).append(
            {
                "profile": profile,
                "route": route,
                "connection_id": connection,
                "user_id": member.user_id,
            }
        )
    return None


def _is_route(value: object) -> TypeGuard[str]:
    return isinstance(value, str) and ROUTE.fullmatch(value) is not None


def _full(entries: Iterable[object], profile: str) -> bool:
    return sum(_held_by(entry, profile) for entry in entries) >= MOST_ROUTES
