"""What PublishResultCard and UpdateOpenItems tell the model agrees with their schemas and with
the runs that offer them."""

import re
from typing import cast

from atlas.tools import registry
from atlas.tools.discovery import schema_problem
from atlas.tools.registry import JsonObject

ASK = "AskUserQuestion"


def _tool(toolset: str, name: str) -> dict[str, object]:
    return next(tool for tool in registry.definitions(toolset) if tool["name"] == name)


def _enum(tool: dict[str, object], parameter: str) -> list[str]:
    properties = tool["parameters"]["properties"]  # pyright: ignore[reportUnknownVariableType, reportIndexIssue] - the tool's schema is untyped JSON
    return list(properties[parameter]["enum"])  # pyright: ignore[reportUnknownArgumentType] - the tool's schema is untyped JSON


def _says_rep(description: str) -> bool:
    return re.search(r"\brep\b", description) is not None


def test_proactive_result_explains_every_intent_and_fix_and_asks_only_where_a_run_can() -> None:
    tool = _tool("proactive", "PublishResultCard")
    description = str(tool["description"])
    for value in [*_enum(tool, "intent"), *_enum(tool, "stuck_fix"), *_enum(tool, "category")]:
        assert value in description
    assert ASK in description
    assert ASK in registry.tools_in("proactive") and ASK not in registry.tools_in("routine")
    assert "PublishResultCard" in registry.tools_in("routine")
    assert not _says_rep(description)


def test_open_items_teaches_the_file_its_lines_and_every_closing() -> None:
    tool = _tool("proactive", "UpdateOpenItems")
    description = str(tool["description"])
    for action in ("read", "write", "close", "search_closed", "withdraw_card"):
        assert action in _enum(tool, "action") and action in description
    for line in ("Done when", "Deadline", "Opened", "People", "Whose move", "Tracking"):
        assert f"- {line}:" in description
    assert "Next check" in description and "version" in description
    for why in ("done", "not needed", "dropped", "merged into"):
        assert why in description
    assert not _says_rep(description)


def test_open_items_reads_the_same_everywhere_and_keeps_the_opening_rule() -> None:
    descriptions = {
        str(_tool(toolset, "UpdateOpenItems")["description"])
        for toolset in ("chat", "compose", "wake_up")
    }
    assert len(descriptions) == 1
    description = descriptions.pop()
    assert "anything the user has going on" in description
    assert "Read it before you open an item or make a card" in description
    assert "A person alone is never an item" in description
    assert "Never ask whether to track" in description


def test_proactive_result_explains_every_part_of_the_card_it_writes() -> None:
    tool = _tool("proactive", "PublishResultCard")
    description = str(tool["description"])
    for parameter in tool["parameters"]["properties"]:  # pyright: ignore[reportUnknownVariableType, reportIndexIssue] - the tool's schema is untyped JSON
        assert re.search(rf"(?<![a-z_]){parameter}\b", description), parameter
    assert '"Why"' in description


def test_a_stuck_cards_text_and_stuck_reason_say_different_things() -> None:
    description = str(_tool("routine", "PublishResultCard")["description"])
    assert "never the blocker again" in description
    assert "(what happened in text), say in stuck_reason, one sentence, what you need and why" in (
        description
    )


def test_ask_user_offers_only_choices_atlas_can_carry_out() -> None:
    description = str(_tool("wake_up", "AskUserQuestion")["description"])
    assert "something Atlas can carry out" in description
    assert "the capability line says is unavailable" in description


def test_open_items_keeps_stopped_items_stopped_and_checks_only_with_a_reason() -> None:
    description = str(_tool("wake_up", "UpdateOpenItems")["description"])
    assert "A stopped item stays stopped until the user resumes it" in description
    assert "Only the user resumes paused or stopped tracking" in description
    assert "Next check only with a reason" in description
    assert "With a deadline, set it early enough to warn the user before it" in description


def test_open_items_explains_whose_move_each_value_means() -> None:
    description = str(_tool("proactive", "UpdateOpenItems")["description"])
    assert "user | them | atlas | nobody" in description
    assert "them whenever the ball is in someone else's court" in description
    assert "atlas only for work the user asked Atlas to do" in description


def test_a_card_comes_only_after_the_last_step_questions() -> None:
    description = str(_tool("proactive", "PublishResultCard")["description"])
    for asked in (
        "Does the item already have a card",
        "Was this decision already asked",
        "Was the user already told this",
        "something you could do or make a good guess at",
        "Does it carry nothing useful",
    ):
        assert asked in description
    assert "A missing connection is one card for that app" in description


def test_the_result_cards_schema_asks_for_what_the_card_needs_or_the_card_it_joins() -> None:
    parameters = cast(JsonObject, _tool("proactive", "PublishResultCard")["parameters"])
    card = {"category": "save", "title": "Renewal kept", "text": "Done.", "reason": "Asked."}

    assert schema_problem(parameters, {"text": "Done."}) is not None
    assert schema_problem(parameters, card) is None
    assert schema_problem(parameters, {"join_card": "card-1", "text": "News."}) is None


def test_closing_a_finished_item_is_taught_to_keep_the_card_reporting_it() -> None:
    """Closing as done takes only the cards still waiting on the user
    (docs/adr/2026-11-07-a-done-items-result-card-stays.md)."""
    items = str(_tool("proactive", "UpdateOpenItems")["description"])
    result = str(_tool("proactive", "PublishResultCard")["description"])

    assert "closing as done keeps any that only reports what happened" in items
    assert "one still waiting on the user (a question, a draft to approve) leaves" in items
    assert "an item this work just closed as done takes the card reporting how it ended" in result


def test_closing_an_item_is_taught_to_keep_the_closing_works_own_draft() -> None:
    items = str(_tool("proactive", "UpdateOpenItems")["description"])
    result = str(_tool("proactive", "PublishResultCard")["description"])

    assert "Closing never takes this work's own card or the drafts it made" in items
    assert "Closing never takes this work's own card or the drafts it made" in result


def test_a_met_done_when_closes_the_item_and_what_follows_waits_for_an_ask() -> None:
    items = str(_tool("proactive", "UpdateOpenItems")["description"])

    assert "When news meets an item's Done when" in items
    assert "is the yes that ends the item, not a new ask" in items
    assert "only once a message names that step with a promise or a date" in items
