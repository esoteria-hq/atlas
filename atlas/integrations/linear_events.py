"""Protected profile-local Linear webhook bindings, never chosen by content: a team webhook an
admin made for a routine, or the Linear app's own webhook for the user's whole organization
(`member_id`, the user, whose issues alone are kept; no team)."""

import json
from dataclasses import dataclass
from typing import Any, cast

from atlas import paths
from atlas.integrations.tokens import write_private
from atlas.linear_event_route import ROUTE


@dataclass(frozen=True)
class Binding:
    connection_id: str
    routine_id: str
    revision: int
    team_id: str
    actions: tuple[str, ...]
    secret: str
    project_id: str | None = None
    issue_id: str | None = None
    ambient: bool = False
    member_id: str | None = None

    @property
    def source(self) -> str:
        return "linear.issue:" + self.team_id + ":" + ",".join(sorted(self.actions))


def load(route: str) -> Binding | None:
    if not ROUTE.fullmatch(route):
        return None
    try:
        raw: object = json.loads(_path(route).read_text())
        if not isinstance(raw, dict):
            return None
        value = cast(dict[str, Any], raw)
        if any(
            not isinstance(value.get(key), str)
            for key in ("connection_id", "routine_id", "team_id", "secret")
        ):
            return None
        if not isinstance(value.get("revision"), int) or not isinstance(value.get("actions"), list):
            return None
        if any(not isinstance(action, str) for action in value["actions"]):
            return None
        if any(
            value.get(key) is not None and not isinstance(value[key], str)
            for key in ("project_id", "issue_id", "member_id")
        ):
            return None
        binding = Binding(
            value["connection_id"],
            value["routine_id"],
            value["revision"],
            value["team_id"],
            tuple(value["actions"]),
            value["secret"],
            value.get("project_id"),
            value.get("issue_id"),
            value.get("ambient", False),
            value.get("member_id"),
        )
        validate(binding)
        return binding
    except (OSError, ValueError, TypeError, KeyError):
        return None


def save(route: str, binding: Binding) -> None:
    from dataclasses import asdict

    if not ROUTE.fullmatch(route):
        raise ValueError("Give a random callback route.")
    validate(binding)
    write_private(_path(route), asdict(binding))


def validate(binding: Binding) -> None:
    from uuid import UUID

    if (
        len(binding.secret) < 16
        or binding.revision < 1
        or not binding.connection_id
        or (not binding.routine_id and not binding.ambient)
        or type(binding.ambient) is not bool
        or (binding.ambient and bool(binding.routine_id))
        or not binding.actions
        or set(binding.actions) - {"create", "update"}
    ):
        raise ValueError("Give a random route, signing secret and supported issue actions.")
    if binding.member_id is not None:
        if not binding.ambient or binding.team_id or not 1 <= len(binding.member_id) <= 128:
            raise ValueError("The Linear app's webhook covers the rep's whole organization.")
        return
    UUID(binding.team_id)
    for value in (binding.project_id, binding.issue_id):
        if value is not None:
            UUID(value)


def _path(route: str):
    return paths.credentials_dir() / ("linear-event-" + route + ".json")


def remove_connection(connection_id: str) -> None:
    """Forget protected bindings for a removed account; upstream webhooks need admin cleanup."""
    for path in paths.credentials_dir().glob("linear-event-*.json"):
        route = path.stem.removeprefix("linear-event-")
        binding = load(route)
        if binding and binding.connection_id == connection_id:
            path.unlink(missing_ok=True)


def for_connection(connection_id: str) -> list[Binding]:
    """Current protected bindings only; callers separately check accepted routine authority."""
    return [bound for _route, bound in routes_for_connection(connection_id)]


def routes_for_connection(connection_id: str) -> list[tuple[str, Binding]]:
    """Current protected routes and bindings for one account."""
    return [
        (route, bound)
        for path in paths.credentials_dir().glob("linear-event-*.json")
        if (route := path.stem.removeprefix("linear-event-"))
        and (bound := load(route))
        and bound.connection_id == connection_id
    ]
