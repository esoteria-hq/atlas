"""Protected custom callback bindings keep secrets out of routine definitions and model input."""

from dataclasses import asdict, dataclass, replace
from typing import Any, cast

from atlas import paths
from atlas.integrations.tokens import read_private, write_private
from atlas.source_event_route import ROUTE


@dataclass(frozen=True)
class Binding:
    routine_id: str
    generation: int
    secret: str
    fields: tuple[dict[str, Any], ...]
    # The generation the user last switched the workflow on with; until then a delivery is a test.
    armed: int = 0


def save(route: str, binding: Binding) -> None:
    if not ROUTE.fullmatch(route) or not binding.routine_id or binding.generation < 1:
        raise ValueError("Choose a protected callback route and current workflow.")
    if len(binding.secret) < 32 or not 1 <= len(binding.fields) <= 16:
        raise ValueError("Provide a signing secret and bounded field schema.")
    write_private(_path(route), asdict(binding))


def load(route: str) -> Binding | None:
    if not ROUTE.fullmatch(route):
        return None
    try:
        raw = cast(dict[str, Any], read_private(_path(route)))
        if not isinstance(raw["routine_id"], str) or type(raw["generation"]) is not int:
            return None
        if not isinstance(raw["secret"], str) or len(raw["secret"]) < 32:
            return None
        if type(raw.get("armed", 0)) is not int:
            return None
        return Binding(
            raw["routine_id"],
            raw["generation"],
            raw["secret"],
            tuple(raw["fields"]),
            raw.get("armed", 0),
        )
    except (OSError, ValueError, TypeError, KeyError):
        return None


def all_bindings() -> list[tuple[str, Binding]]:
    result: list[tuple[str, Binding]] = []
    for file in paths.credentials_dir().glob("custom-event-*.json"):
        route = file.stem.removeprefix("custom-event-")
        binding = load(route)
        if binding:
            result.append((route, binding))
    return result


def for_routine(routine_id: str) -> list[tuple[str, Binding]]:
    return [
        (route, binding) for route, binding in all_bindings() if binding.routine_id == routine_id
    ]


def arm(routine_id: str) -> None:
    """The workflow is on: a later pause holds this generation's deliveries for resume."""
    for route, binding in for_routine(routine_id):
        if binding.armed != binding.generation:
            save(route, replace(binding, armed=binding.generation))


def remove_routine(routine_id: str) -> None:
    for route, _binding in for_routine(routine_id):
        _path(route).unlink(missing_ok=True)


def _path(route: str):
    return paths.credentials_dir() / ("custom-event-" + route + ".json")
