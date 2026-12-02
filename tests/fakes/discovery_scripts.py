"""Script the model retaining an outcome before communicating an initial discovery. A conversation
given again for its second obligation shares its source with the item of its first, so a refused
add is written again naming the items it was shown as other things (`separate_from`)."""

import hashlib
import json
import re
from typing import Any, cast

from tests.api.open_item_writes import file_call
from tests.fakes.fake_openai import FakeOpenAI, Hold, ToolCall


def script_discovery(
    model: FakeOpenAI,
    *parts: Hold | ToolCall,
    outcome_goal: str | None = None,
    check_at: float = 4102444800,
) -> None:
    call = next(part for part in parts if isinstance(part, ToolCall))
    args = cast(dict[str, Any], call.arguments)
    if args.get("outcome_id"):
        model.reply(*parts)
        return
    goal = (
        outcome_goal
        or hashlib.sha256(json.dumps([args["thread_id"], args["quote"]]).encode()).hexdigest()
    )
    # The item names the obligation it follows, as the model writes its heading: one item per
    # obligation, found again by the same words.
    heading = f"Follow up: {outcome_goal or args['quote']}"
    added = {
        "action": "add",
        "goal_key": goal,
        "text": heading,
        "done_when": "The specific buyer obligation is fulfilled.",
        "next": "Bring the supported finding and prepare available useful work.",
        "waiting_on": "user",
        "check_at": check_at,
        "evidence": args["quote"],
    }
    model.reply(ToolCall("UpdateOpenItems", file_call(added)))

    def refused(body: dict[str, Any]) -> bool:
        calls = [part for part in body.get("input", []) if part.get("type") == "function_call"]
        outputs = [p for p in body.get("input", []) if p.get("type") == "function_call_output"]
        return bool(
            calls
            and outputs
            and f"## {heading}" in json.loads(calls[-1]["arguments"]).get("block", "")
            and "Nothing was added" in outputs[-1]["output"]
        )

    def separately(body: dict[str, Any]) -> dict[str, Any]:
        made = file_call(added)
        assert callable(made)
        outputs = [p for p in body["input"] if p.get("type") == "function_call_output"]
        shown = re.findall(r"Item ([0-9a-f]{32}) cites", outputs[-1]["output"])
        return {**made(body), "separate_from": shown}

    model.reply(ToolCall("UpdateOpenItems", separately), when=refused)

    def retained(body: dict[str, Any]) -> bool:
        for part in reversed(body.get("input", [])):
            if part.get("type") != "function_call_output":
                continue
            output = json.loads(part["output"])
            item = output.get("item", {})
            if item.get("text") == heading:
                args["outcome_id"] = item["id"]
                return True
        return False

    model.reply(*parts, when=retained)
