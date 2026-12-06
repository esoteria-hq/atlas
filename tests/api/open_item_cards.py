"""Scripting a card of Atlas's own work onto the Open item it belongs to: an item kept before the
run (`an_open_item`), or the one the run's own UpdateOpenItems call returned (`on_its_item`)."""

import json
import time
from collections.abc import Callable
from contextlib import closing
from typing import Any, cast

from atlas.store import open_items
from atlas.store.db import connect

type Json = dict[str, Any]


def an_open_item(goal: str = "customer-follow-up", text: str = "Follow up the customer.") -> str:
    """An open item of the user's, as if Atlas had kept it earlier, by its id."""
    with closing(connect()) as database:
        return open_items.add(
            database,
            {
                "goal_key": goal,
                "text": text,
                "done_when": "The customer has what they asked for.",
                "next": "Read the customer's latest words.",
                "waiting_on": "user",
                "check_at": 4102444800,
            },
            evidence="The customer asked for a follow-up.",
            task_id="",
            now=time.time(),
        ).id


def added_item(body: Json) -> str:
    """The id of the Open item the latest UpdateOpenItems call in this request returned."""
    for part in reversed(body.get("input", [])):
        if part.get("type") != "function_call_output":
            continue
        try:
            output: object = json.loads(part["output"])
        except ValueError:
            continue
        item = cast(Json, output).get("item") if isinstance(output, dict) else None
        if isinstance(item, dict):
            return str(cast(Json, item)["id"])
    raise AssertionError("the run kept no Open item before its card")


def on_its_item(args: Json) -> Callable[[Json], Json]:
    """PublishResultCard's arguments, naming the Open item the run's UpdateOpenItems call
    returned."""
    return lambda body: {**args, "open_item": added_item(body)}
