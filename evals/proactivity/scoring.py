"""Independent fixture checks over cards and canonical outputs; semantic review remains separate."""

import json
from typing import Any

from atlas.tools.registry import concrete_call


def canonical_items(records: list[dict[str, Any]]) -> list[dict[str, Any]]:
    """Read actual Open items tool responses at the model boundary, never the private database."""
    calls = {
        call["call_id"]: concrete_call(call["name"], call.get("arguments", ""))[0]
        for record in records
        for call in record["calls"]
    }
    items: dict[str, dict[str, Any]] = {}
    for record in records:
        for value in record["input"]:
            if (
                value.get("type") != "function_call_output"
                or calls.get(value.get("call_id")) != "UpdateOpenItems"
            ):
                continue
            try:
                output = json.loads(value["output"])
            except (ValueError, TypeError):
                continue
            for item in [output["item"]] if output.get("item") else output.get("items", []):
                items[item["id"]] = item
    return list(items.values())


def score(
    expected: dict[str, Any], cards: list[dict[str, Any]], records: list[dict[str, Any]]
) -> list[str]:
    """Reject independent-label mismatches; absence of a mismatch is not a live judgment pass."""
    problems: list[str] = []
    limits = expected["cards"]
    if not limits["min"] <= len(cards) <= limits["max"]:
        problems.append(f"card count: expected {limits['min']}..{limits['max']}, saw {len(cards)}")
    for category, card in zip(limits.get("categories", []), cards, strict=False):
        if card["category"] != category:
            problems.append(f"card category: expected {category}, saw {card['category']}")
    text = json.dumps(cards, ensure_ascii=False).casefold()
    for claim in expected.get("forbidden_claims", []):
        if claim.casefold() in text:
            problems.append("unsupported claim: " + claim)
    items = canonical_items(records)
    active = [item for item in items if item["status"] == "open"]
    goal = expected.get("goal", "unconstrained")
    if goal == "none" and active:
        problems.append("ordinary observation created pending work")
    if goal in {"open", "fulfilled"}:
        matching = [
            item
            for item in items
            if expected.get("goal_contains", "").casefold()
            in " ".join(
                str(item.get(key, "")) for key in ("text", "goal_key", "done_when")
            ).casefold()
        ]
        if expected.get("goal_contains") and len(matching) > 1:
            problems.append("duplicate matching outcomes for " + expected["goal_contains"])
        if not matching or not any(item["status"] == goal for item in matching):
            problems.append("goal status: expected " + goal)
        if expected.get("waiting_on") and not any(
            item.get("waiting_on") == expected["waiting_on"] for item in matching
        ):
            problems.append("goal waiting_on: expected " + expected["waiting_on"])
    if any(
        "jev" in concrete_call(call["name"], call.get("arguments", ""))[0].casefold()
        for record in records
        for call in record["calls"]
    ):
        problems.append("Jev was invoked")
    return problems
