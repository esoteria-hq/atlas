"""The pretend cloud computer held to the service's wire (`cloud_computer/wire.json`): every request
the engine sends it is a route the service declares, with a body the service's model accepts, and
every answer it gives is one the service could give: an answer the route's schema allows, or a
refusal. A test whose exchange breaks the wire fails at teardown (`tests/conftest.py`), naming the
route and the field, so the engine and its pretend cloud computer never drift from the service."""

import json
from functools import cache
from typing import Any, cast

import httpx
from jsonschema import Draft202012Validator

from atlas.integrations.cloud_computer_wire import wire

# What broke the wire in this test, in the order it happened.
PROBLEMS: list[str] = []


@cache
def _validator(refs: tuple[str, ...]) -> Any:
    schema = {"$defs": wire()["$defs"], "anyOf": [{"$ref": r} for r in refs]}
    return cast(Any, Draft202012Validator)(schema)


def _broken(refs: tuple[str, ...], value: object) -> str | None:
    """Why `value` fits none of `refs`, at the closest of them; None when it fits one."""
    errors: list[Any] = list(_validator(refs).iter_errors(value))
    if not errors:
        return None
    nearest = [each for error in errors for each in (error.context or [error])]
    said = {f"{'/'.join(map(str, each.absolute_path)) or '.'}: {each.message}" for each in nearest}
    return "; ".join(sorted(said))


def check(path: str, body: object, response: httpx.Response) -> None:
    """Keep in `PROBLEMS` what of this exchange the service would never ask or answer."""
    route = wire()["routes"].get(path)
    if route is None:
        PROBLEMS.append(f"{path}: the cloud computer has no such route")
        return
    if route["request"] is not None and (why := _broken((route["request"],), body)):
        PROBLEMS.append(f"{path}: the service would refuse this request: {why}")
    if response.headers.get("content-type") != "application/json":
        return  # a file's bytes
    answer: object = json.loads(response.content)
    if response.is_success:
        refs = tuple(route["answers"])
        kind = "answer"
    else:
        refs = tuple(wire()["refusals"])
        kind = f"refusal ({response.status_code})"
    if refs and (why := _broken(refs, answer)):
        PROBLEMS.append(f"{path}: the service never gives this {kind}: {why}")
