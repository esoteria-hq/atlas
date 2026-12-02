"""The fields some tools' calls take beyond the tool's own: a card tool's `heading`, and in work
the user's own words didn't start its `quiet`, unless the floor keeps its card (`card_arrival`);
and the retry fields of a tool Auto Review checks (Grok's `request_approval`, `block_reason`).
Added to the parameters the model is offered, and taken back off each call before its tool runs
(`registry`)."""

from typing import Any, cast

from atlas.store import action_reviews
from atlas.tools.auto_review_calls import (
    BLOCK_REASON,
    REQUEST_APPROVAL,
    RETRY_FIELDS,
    reviewed,
    works_a_screen,
)
from atlas.tools.tool_effects import HEADING, QUIET, makes_cards

type JsonObject = dict[str, Any]


def _with_card_words(name: str, parameters: JsonObject, *, users_own: bool) -> JsonObject:
    from atlas.tools.card_arrival import quiet_offered

    properties = cast(JsonObject, parameters.get("properties", {}))
    quiet = {"quiet": QUIET} if not users_own and quiet_offered(name) else {}
    return {
        **parameters,
        "properties": {**properties, "heading": HEADING, **quiet},
    }


def _with_retry(parameters: JsonObject) -> JsonObject:
    properties = cast(JsonObject, parameters.get("properties", {}))
    return {**parameters, "properties": {**properties, **RETRY_FIELDS}}


def offered_parameters(name: str, schema: JsonObject, *, users_own: bool = False) -> JsonObject:
    """The tool's parameters as the model is offered them: a card tool's take `heading`, and
    `quiet` in work the user's own words didn't start (`users_own`), and a tool Auto Review checks
    takes Grok's retry fields, unless it works a screen, whose block raises its card on its own
    (Grok Bot's browser tools take none)."""
    parameters = schema["parameters"]
    if makes_cards(name):
        parameters = _with_card_words(name, parameters, users_own=users_own)
    return _with_retry(parameters) if reviewed(name) and not works_a_screen(name) else parameters


def without_quiet(tools: list[JsonObject]) -> list[JsonObject]:
    """`tools` as a run that isn't Atlas's own work is offered them: with no `quiet` that brings a
    card with no ring (`card_arrival`, which refuses it there), whether a card tool's added one or
    PublishResultCard's and AskUserQuestion's own. Another tool's `quiet` (a routine's progress, a
    brief's) is another field, and stays."""
    return [_without_quiet(tool) for tool in tools]


def _without_quiet(tool: JsonObject) -> JsonObject:
    parameters = cast(JsonObject, tool.get("parameters", {}))
    properties = cast(JsonObject, parameters.get("properties", {}))
    if properties.get("quiet") != QUIET:
        return tool
    kept = {key: value for key, value in properties.items() if key != "quiet"}
    return {**tool, "parameters": {**parameters, "properties": kept}}


def retry_of(name: str, parsed: JsonObject) -> tuple[bool, JsonObject]:
    """Whether a checked tool's call asks for the user's approval after a block, and the
    arguments the tool itself takes, without the retry fields. The block reason it repeats is
    never read: the card shows the reason the reviewer gave."""
    if not reviewed(name):
        return False, parsed
    own = {
        key: value for key, value in parsed.items() if key not in (REQUEST_APPROVAL, BLOCK_REASON)
    }
    return parsed.get(REQUEST_APPROVAL) is True, own


def card_words_of(name: str, parsed: JsonObject) -> tuple[object, object, JsonObject]:
    """A card tool's call as its heading and its quiet reason (each None when it gave none) and
    the arguments the tool itself takes, without them."""
    if not makes_cards(name):
        return None, None, parsed
    own = {key: value for key, value in parsed.items() if key not in action_reviews.CARD_WORDING}
    return parsed.get("heading"), parsed.get("quiet"), own
