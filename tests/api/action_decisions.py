"""Explicit review clicks for provider conformance tests that also exercise committed effects."""

import json
from typing import Any

from tests.api.rpc import Rpc
from tests.api.test_ws_approvals import card_of, decide, updates_until_settled
from tests.fakes.fake_openai import FakeOpenAI


def commit(
    fake: FakeOpenAI,
    rpc: Rpc,
    events: list[dict[str, Any]],
    *,
    edits: dict[str, Any] | None = None,
) -> dict[str, Any]:
    """Click the exact prepared card and wait for its recorded outcome. A chat draft's Send wakes
    Atlas in its chat (`api/chat_wakes.py`): that turn is let finish, so it takes no reply a test
    scripts next."""
    card = card_of(events)
    decide(rpc, card, "approve", edits)
    settled = updates_until_settled(rpc)[-1]
    rpc.settle_review_turns()
    return settled


def result(card: dict[str, Any]) -> dict[str, Any]:
    if card.get("action_result"):
        return json.loads(card["action_result"])
    if card["status"] != "sent":
        return {
            "error": card["problem"],
            **({"uncertain": True} if card["status"] == "unknown" else {}),
        }
    return {
        "message": "Done: " + card["summary"],
        "result_id": card["result_id"],
        "link": card["link"],
    }


DECIDED = "[Cards decided since the user's last message: "


def woken_told(requests: list[dict[str, Any]]) -> str:
    """What the wake a chat card's click started told the model (`api/chat_wakes.py`): a held
    action's result, as its call returns it, or what a spend did."""
    texts = [json.dumps(request["input"], ensure_ascii=False) for request in requests]
    return next(text for text in reversed(texts) if "[The user pressed " in text)


def decided_told(request: dict[str, Any]) -> str:
    """The newest line telling the model what became of the cards the user decided, after a
    newline: on the user's message, or as atlas_news on the tool result the run read next
    (docs/adr/2026-10-22-the-conversation-is-written-once.md)."""
    said: list[str] = []
    for item in request["input"]:
        if item.get("type") == "function_call_output":
            said += json.loads(item["output"]).get("atlas_news", [])
        elif '"atlas_context_evidence"' in str(item.get("content", "")):
            said.append(json.loads(item["content"])["atlas_context_evidence"]["context"])
        else:
            said.append(str(item.get("content", "")))
    told = next(each for each in reversed(said) if DECIDED in each)
    return "\n" + told[told.rindex(DECIDED) :]
