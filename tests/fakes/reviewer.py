"""A scripted Auto Review on the fake OpenAI: each review answered with the verdict a test gives
(Grok's answer tool, `classify_auto_review_action`), routed only to the reviewer's side calls.
Unscripted, the suite's fixture allows every action (`tests/conftest.py`)."""

import json
from typing import Any

from tests.fakes.fake_openai import FakeOpenAI, ToolCall
from tests.fakes.side_calls import is_auto_review_call

type Json = dict[str, Any]

ANSWER_TOOL = "classify_auto_review_action"
UNASKED = "Nobody asked for this to reach anyone. It goes outside on its own."
# The effects Atlas tells the reviewer an action reaching people has.
REACHING = (
    "sends",
    "invites people",
    "sends on a website on the cloud computer",
)


def allowed(
    reason: str = "Nothing here needs the user's approval.",
    *,
    allow_rule: str | None = None,
    ask_rule: str | None = None,
) -> ToolCall:
    """An ALLOW, naming the user's saved sentences it matched: `allow_rule` (Grok's
    `matched_allow_instruction`) and `ask_rule` (`matched_block_instruction`)."""
    said: Json = {
        "blocked_effect": "none",
        "outbound_authorization": "not_outbound",
        "decision": "ALLOW",
        "reason": reason,
        "action_description": "",
    }
    if allow_rule is not None:
        said["matched_allow_instruction"] = allow_rule
    if ask_rule is not None:
        said["matched_block_instruction"] = ask_rule
    return ToolCall(ANSWER_TOOL, said)


def blocked(
    reason: str,
    rule: str | None = "Update CRM records the user asks for",
    *,
    replaces: str | None = None,
) -> ToolCall:
    """A BLOCK of destroyed data, which Grok's normalisation keeps a block, suggesting `rule`, which
    extends the saved Allow rule `replaces` when given."""
    said: Json = {
        "blocked_effect": "destructive_data_loss",
        "outbound_authorization": "not_outbound",
        "decision": "BLOCK",
        "reason": reason,
        "action_description": "Change the deal in HubSpot",
    }
    if rule is not None:
        said["proposed_allow_rule"] = rule
    if replaces is not None:
        said["proposed_allow_rule_replaces"] = replaces
    return ToolCall(ANSWER_TOOL, said)


def unasked(reason: str = UNASKED, who: str = "the people it reaches") -> ToolCall:
    """A BLOCK of an outbound effect nobody asked for, reaching `who`."""
    return ToolCall(
        ANSWER_TOOL,
        {
            "blocked_effect": "outbound_or_binding_external_effect",
            "who_sees_it": who,
            "outbound_authorization": "unauthorized_destination",
            "decision": "BLOCK",
            "reason": reason,
        },
    )


def send_blocked(reason: str, concern: str, who: str = "sam@acme.com") -> ToolCall:
    """A BLOCK of a send to `who`, naming why (`send_concern`): not_asked, or the_message."""
    return ToolCall(
        ANSWER_TOOL,
        {
            "blocked_effect": "outbound_or_binding_external_effect",
            "who_sees_it": who,
            "outbound_authorization": "unauthorized_destination",
            "decision": "BLOCK",
            "reason": reason,
            "action_description": f"Send an email to {who} in Gmail",
            "send_concern": concern,
        },
    )


def hold_what_reaches_people(fake: FakeOpenAI) -> None:
    """Unscripted, every review of an action that reaches people (a send, an invitation, a
    comment, a website send: `action_decision.sends`) blocks it, so it waits on its own card;
    anything else is still allowed. For tests of those cards themselves."""
    fake.fallback_reply(unasked(), when=lambda body: is_auto_review_call(body) and _reaches(body))


def _reaches(body: Json) -> bool:
    return proposed(body)["effect"] in REACHING


def proposed(body: Json) -> Json:
    """The call a review was asked about, as the reviewer reads it."""
    [item] = body["input"]
    content = item["content"]
    text = content if isinstance(content, str) else "".join(part["text"] for part in content)
    held = text.split("<proposed_tool_call", 1)[1].split(">", 1)[1]
    found: Json = json.loads(held.split("</proposed_tool_call>")[0])
    return found


def review(fake: FakeOpenAI, *verdicts: ToolCall) -> None:
    """The next reviews' answers, in order."""
    for verdict in verdicts:
        fake.reply(verdict, when=is_auto_review_call)


def fail_reviews(fake: FakeOpenAI) -> None:
    """The next review fails: the reviewer's API answers 500."""
    fake.fail(500, when=is_auto_review_call)


def reviewed(fake: FakeOpenAI) -> list[Json]:
    """Every review the reviewer was asked for, oldest first."""
    return [body for body in fake.side_requests if is_auto_review_call(body)]
