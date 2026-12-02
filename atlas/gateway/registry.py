"""The gateway registry: the profiles on the server, re-read whenever the file changes.

profilectl writes each profile under `profiles`, with the hash of the shared key it was set up
with before Devices (`token_sha256`) until that is retired, and optional route/profile/connection
metadata under linear_events atomically; the route broker writes each profile's own routes and,
behind the shared Gmail, Linear and GitHub doors, the accounts it verified (`shared_events`). It
stores no provider credentials; Devices and the profiles' own tokens are in
`atlas.gateway.accounts`.
"""

import json
import logging
import re
from dataclasses import dataclass
from pathlib import Path
from typing import Any, cast

from atlas.bearer import token_digest
from atlas.linear_event_route import ROUTE

# The most conversations one Slack connection lists.
MOST_SLACK_CHANNELS = 2000
# A profile is Linux user `atlas-<name>`, and Linux user names stop at 32 characters.
PROFILE_NAME = re.compile(r"[a-z][a-z0-9-]{0,25}")
_SHA256 = re.compile(r"[0-9a-f]{64}")

log = logging.getLogger("atlas.gateway")


@dataclass(frozen=True)
class SlackTarget:
    profile: str
    connection_id: str
    workspace_id: str
    channel_ids: tuple[str, ...]
    # The member the route broker verified, whose own membership changes reach them.
    user_id: str | None = None


@dataclass(frozen=True)
class SharedTarget:
    """One verified account's profile behind a shared door, and the route there it verifies on."""

    profile: str
    route: str
    connection_id: str


@dataclass(frozen=True)
class _Doors:
    gmail: str | None = None
    gmail_accounts: dict[str, SharedTarget] | None = None
    linear: str | None = None
    linear_accounts: dict[str, list[SharedTarget]] | None = None
    github: str | None = None
    github_accounts: dict[str, list[SharedTarget]] | None = None


class Registry:
    def __init__(self, path: Path) -> None:
        self._path = path
        self._seen: tuple[int, int, int] | None = None
        self._names: frozenset[str] = frozenset()
        self._shared_keys: dict[str, str] = {}
        self._events: dict[str, tuple[str, str]] = {}
        self._slack: dict[str, list[SlackTarget]] = {}
        self._sources: dict[tuple[str, str], str] = {}
        self._doors = _Doors()

    def profile_for(self, token: str) -> str | None:
        """The profile whose shared key `token` is, or None. Picks up a changed file first."""
        self._refresh()
        return self._shared_keys.get(token_digest(token))

    def has(self, profile: str) -> bool:
        """Whether `profile` is registered. Picks up a changed file first."""
        self._refresh()
        return profile in self._names

    def has_shared_key(self, profile: str) -> bool:
        """Whether the key `profile` was set up with before Devices still reaches it."""
        self._refresh()
        return profile in self._shared_keys.values()

    def linear_event(self, route: str) -> tuple[str, str] | None:
        self._refresh()
        binding = self._events.get(route)
        return binding if binding and binding[0] in self._names else None

    def slack_event(self, route: str) -> list[SlackTarget]:
        self._refresh()
        return [target for target in self._slack.get(route, []) if target.profile in self._names]

    def source_event(self, provider: str, route: str) -> str | None:
        self._refresh()
        profile = self._sources.get((provider, route))
        return profile if profile in self._names else None

    def gmail_door(self) -> str | None:
        """The shared Gmail door's route, when the route broker has opened one."""
        self._refresh()
        return self._doors.gmail

    def gmail_account(self, mailbox: str) -> SharedTarget | None:
        self._refresh()
        target = (self._doors.gmail_accounts or {}).get(mailbox.lower())
        return target if target and target.profile in self._names else None

    def linear_door(self) -> str | None:
        self._refresh()
        return self._doors.linear

    def linear_accounts(self, organization: str) -> list[SharedTarget]:
        self._refresh()
        return [
            target
            for target in (self._doors.linear_accounts or {}).get(organization, [])
            if target.profile in self._names
        ]

    def github_door(self) -> str | None:
        self._refresh()
        return self._doors.github

    def github_accounts(self, installation: str) -> list[SharedTarget]:
        """The profiles a GitHub App installation's events reach, each at its own route."""
        self._refresh()
        return [
            target
            for target in (self._doors.github_accounts or {}).get(installation, [])
            if target.profile in self._names
        ]

    def _refresh(self) -> None:
        try:
            stat = self._path.stat()
        except FileNotFoundError:
            if self._seen is not None:
                log.warning("registry %s is missing; keeping the last one read", self._path)
                self._seen = None
            return
        seen = (stat.st_ino, stat.st_mtime_ns, stat.st_size)
        if seen == self._seen:
            return
        self._seen = seen
        try:
            text = self._path.read_text()
            names, shared_keys = _parse(text)
            document: dict[str, Any] = json.loads(text)
            raw_entries: object = document.get("linear_events", {})
            if not isinstance(raw_entries, dict):
                raise ValueError("event bindings must be an object")
            entries = cast(dict[str, Any], raw_entries)
            events: dict[str, tuple[str, str]] = {}
            for route, value in entries.items():
                if not ROUTE.fullmatch(route) or not isinstance(value, dict):
                    continue
                value = cast(dict[str, Any], value)
                profile, connection = value.get("profile"), value.get("connection_id")
                if (
                    profile in names
                    and isinstance(profile, str)
                    and isinstance(connection, str)
                    and connection
                ):
                    events[route] = (profile, connection)
            slack = _slack_targets(document, names)
            sources = _source_targets(document, names)
            doors = _shared_doors(document)
            self._names, self._shared_keys = names, shared_keys
            self._events, self._slack, self._sources, self._doors = events, slack, sources, doors
        except (OSError, ValueError) as error:
            log.warning("registry %s unreadable (%s); keeping the last good one", self._path, error)


def _parse(text: str) -> tuple[frozenset[str], dict[str, str]]:
    """The profiles' names, and each shared key's hash -> its profile."""
    document = json.loads(text)
    if not isinstance(document, dict):
        raise ValueError("not an object")
    entries = cast(dict[str, Any], document).get("profiles")
    if not isinstance(entries, dict):
        raise ValueError("no profiles")
    names: set[str] = set()
    shared_keys: dict[str, str] = {}
    for name, entry in cast(dict[str, Any], entries).items():
        digest = cast(dict[str, Any], entry).get("token_sha256") if isinstance(entry, dict) else ""
        if (
            not PROFILE_NAME.fullmatch(name)
            or not isinstance(entry, dict)
            or (digest is not None and not (isinstance(digest, str) and _SHA256.fullmatch(digest)))
        ):
            log.warning("registry entry %r ignored: bad name or token hash", name)
            continue
        names.add(name)
        if digest is not None:
            shared_keys[digest] = name
    return frozenset(names), shared_keys


def _slack_targets(
    document: dict[str, Any], profiles: frozenset[str]
) -> dict[str, list[SlackTarget]]:
    raw = document.get("slack_events", {})
    if not isinstance(raw, dict):
        raise ValueError("Slack event routes must be an object")
    result: dict[str, list[SlackTarget]] = {}
    for route, targets in cast(dict[str, Any], raw).items():
        if not ROUTE.fullmatch(route) or not isinstance(targets, list):
            continue
        accepted: dict[tuple[str, str], SlackTarget] = {}
        for candidate in cast(list[object], targets):
            if not isinstance(candidate, dict):
                continue
            target = cast(dict[str, Any], candidate)
            profile, connection, workspace = (
                target.get("profile"),
                target.get("connection_id"),
                target.get("workspace_id"),
            )
            channels = target.get("channel_ids")
            user = target.get("user_id")
            if (
                not isinstance(profile, str)
                or profile not in profiles
                or not isinstance(connection, str)
                or not 1 <= len(connection) <= 200
                or not isinstance(workspace, str)
                or not 1 <= len(workspace) <= 100
                or not isinstance(channels, list)
                or not (0 if isinstance(user, str) else 1)
                <= len(cast(list[object], channels))
                <= MOST_SLACK_CHANNELS
                or (user is not None and not (isinstance(user, str) and 1 <= len(user) <= 100))
                or any(
                    not isinstance(channel, str)
                    or not re.fullmatch(r"[CGD][A-Z0-9]{1,99}", channel)
                    for channel in cast(list[object], channels)
                )
            ):
                continue
            accepted[(profile, connection)] = SlackTarget(
                profile,
                connection,
                workspace,
                tuple(cast(list[str], channels)),
                user,
            )
        if accepted:
            result[route] = list(accepted.values())
    return result


def _source_targets(
    document: dict[str, Any], profiles: frozenset[str]
) -> dict[tuple[str, str], str]:
    raw = document.get("source_events", {})
    if not isinstance(raw, dict):
        raise ValueError("Source event bindings must be an object")
    result: dict[tuple[str, str], str] = {}
    for provider in ("google", "graph", "custom", "twilio", "whatsapp_business"):
        entries = cast(dict[str, Any], raw).get(provider, {})
        if not isinstance(entries, dict):
            raise ValueError("Provider routes must be an object")
        for route, binding in cast(dict[str, Any], entries).items():
            if not ROUTE.fullmatch(route) or not isinstance(binding, dict):
                continue
            profile = cast(dict[str, Any], binding).get("profile")
            if isinstance(profile, str) and profile in profiles:
                result[(provider, route)] = profile
    return result


def _shared_doors(document: dict[str, Any]) -> _Doors:
    raw = document.get("shared_events", {})
    if not isinstance(raw, dict):
        raise ValueError("Shared event doors must be an object")
    shared = cast(dict[str, Any], raw)
    gmail_door, gmail = _door(shared.get("gmail"))
    gmail_accounts = {
        mailbox.lower(): target
        for mailbox, entry in gmail.items()
        if (target := _shared_target(entry)) is not None
    }
    linear_door, linear = _door(shared.get("linear"))
    github_door, github = _door(shared.get("github"))
    return _Doors(
        gmail_door,
        gmail_accounts,
        linear_door,
        _many(linear),
        github_door,
        _many(github),
    )


def _many(accounts: dict[str, Any]) -> dict[str, list[SharedTarget]]:
    """A door's accounts that each reach several profiles (a Linear organization, a GitHub App
    installation)."""
    result: dict[str, list[SharedTarget]] = {}
    for account, entries in accounts.items():
        if isinstance(entries, list):
            found = [t for e in cast(list[object], entries) if (t := _shared_target(e))]
            if found:
                result[account] = found
    return result


def _door(raw: object) -> tuple[str | None, dict[str, Any]]:
    if not isinstance(raw, dict):
        return None, {}
    door = cast(dict[str, Any], raw)
    route, accounts = door.get("route"), door.get("accounts", {})
    if not isinstance(route, str) or not ROUTE.fullmatch(route) or not isinstance(accounts, dict):
        return None, {}
    return route, cast(dict[str, Any], accounts)


def _shared_target(raw: object) -> SharedTarget | None:
    if not isinstance(raw, dict):
        return None
    entry = cast(dict[str, Any], raw)
    profile, route, connection = (
        entry.get("profile"),
        entry.get("route"),
        entry.get("connection_id"),
    )
    if (
        isinstance(profile, str)
        and PROFILE_NAME.fullmatch(profile)
        and isinstance(route, str)
        and ROUTE.fullmatch(route)
    ):
        return SharedTarget(profile, route, connection if isinstance(connection, str) else "")
    return None
