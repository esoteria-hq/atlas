"""Which tools act for the rep (send, save, book, change, make or remember something), so a
Compose answer after one says what happened instead of being words for Tab."""

from atlas.tools import registry
from atlas.tools.acts import acts, made_or_sent
from atlas.tools.tool_effects import makes_cards


def test_tools_that_act_are_the_ones_that_send_save_change_or_make_something() -> None:
    for name in (
        "DraftExternalMessage",
        "SendEmail",
        "SaveEmailDraft",
        "SendSlackMessage",
        "SendIMessage",
        "EditCalendarEvent",
        "EditCrmRecord",
        "CreateNotionPage",
        "AppendObsidianNote",
        "MacWriteNotes",
        "WriteDocument",
        "PublishFile",
        "WriteFile",
        "UpdateMemory",
        "UpdateRolodex",
    ):
        assert acts(name, {}), name


def test_looking_things_up_is_not_acting() -> None:
    for name in (
        "SearchEmailThreads",
        "ClickElement",
        "TypeIntoElement",
        "Shell",
        "Screenshot",
        "RunGoogleMethod",
        "WebSearch",
        "ReadMessageFile",
        "SearchRolodex",
        "ReadRolodexFile",
    ):
        assert not acts(name, {}), name


def test_a_rolodex_change_acts_but_a_heading_in_its_log_does_not() -> None:
    for action in ("write", "edit", "undo", "forget"):
        assert acts("UpdateRolodex", {"action": action}), action
    assert not acts("UpdateRolodex", {"action": "log"})


def test_what_keeps_a_promise_acts_and_makes_no_card_of_its_own() -> None:
    # A card's own going says a promise was kept (`api/promise_states`); these do it themselves.
    keeping = registry.tools_where(lambda tool: tool.effects.made_or_sent)
    assert keeping
    assert all(acts(name, {}) for name in keeping)
    assert not [name for name in keeping if makes_cards(name)]
    for own in ("UpdateMemory", "UpdateRolodex", "UpdateRoutine", "WriteFile", "SaveEmailDraft"):
        assert not made_or_sent(own), own
