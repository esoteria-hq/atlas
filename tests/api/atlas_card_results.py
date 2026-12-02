"""An Atlas card's result as a check publishes it, and the task it settled."""

import json
import time

from tests.api.model_calls import deciding
from tests.api.rpc import Json, Rpc
from tests.waits import HANG_GUARD

RESULT: Json = {
    "title": "Three prospects worth a call",
    "text": "Acme, Globex and Initech each hired a sales lead this month.",
    "category": "grow",
    "reason": "New sales leaders buy tooling in their first quarter.",
}


def settled(rpc: Rpc, task_id: str) -> Json:
    """The work's card once it stopped running and the Coordinator decided on what it reported."""
    deadline = time.monotonic() + HANG_GUARD
    while True:
        card: Json = rpc.call("execution.get", {"task_id": task_id})["card"]
        if card["task"]["status"] not in {"ready", "running"} and not deciding():
            return card
        assert time.monotonic() < deadline, json.dumps(card["task"])
        time.sleep(0.02)
