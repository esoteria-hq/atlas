"""The cloud computer's routes as its service declares them, read from the wire file it publishes
(`cloud_computer/wire.json`, generated from its route table): the engine's sets of routes come
from here and are never written out again on this side. The engine never imports the service.
"""

import json
from functools import cache
from typing import Any, cast

from atlas import paths


@cache
def wire() -> dict[str, Any]:
    """The whole wire file: each route's method, properties, request and answers, the refusals,
    the answers' examples, and the JSON Schemas they point into (`$defs`)."""
    return cast(dict[str, Any], json.loads(paths.cloud_computer_wire_file().read_text()))


def routes_where(declared: str) -> frozenset[str]:
    """The routes the service declares `declared` (a property such as `may_have_acted`) true of."""
    return frozenset(
        path for path, route in wire()["routes"].items() if route["properties"][declared] is True
    )
